"""Forward-compatible contract checks across core snapshots and the portable Node helper."""

from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

from app.hybrid_fit.core import assess_report, snapshot_context


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SKILL_HELPER = REPOSITORY_ROOT / "fit-review-skill" / "skills" / "aergia-fit" / "scripts" / "session.mjs"


_NODE_BRIDGE = r"""
import { readFileSync } from "node:fs";
const { buildReportTemplate, validateReport } = await import(process.env.AERGIA_FIT_HELPER);

const input = JSON.parse(readFileSync(process.argv[2], "utf8"));
const context = input.context;
const report = buildReportTemplate(context, input.previousReport ?? null);

function leaves(node) {
  if (node?.kind === "leaf") return [node.id];
  const result = [];
  if (node?.subject) result.push(...leaves(node.subject));
  for (const key of ["children", "examples"]) {
    if (Array.isArray(node?.[key])) {
      for (const child of node[key]) result.push(...leaves(child));
    }
  }
  return result;
}

if (process.argv[3] === "fill") {
  report.inventory_complete = true;
  report.reviewed_requirement_ids = [...new Set([
    ...report.requirements.map((item) => item.id),
    ...(context.delta?.affected_requirement_ids ?? []),
  ])].sort();
  const citation = context.fields?.[0]?.location;
  report.assessments = report.requirements.flatMap((requirement) => leaves(requirement.expression)).map((leaf_id) => ({
    leaf_id,
    status: "supported",
    reason: "A frozen CV passage provides a reviewable example.",
    citations: citation ? [{ ...citation }] : [],
  }));
}

const payload = validateReport(report, context.context_hash);
process.stdout.write(JSON.stringify(payload));
"""


def _cv(sections: list[dict]) -> dict:
    return {"sections": sections}


def _node_report(tmp_path: Path, context: dict, previous_report: dict | None = None, *, fill: bool) -> dict:
    input_path = tmp_path / f"context-{len(list(tmp_path.iterdir()))}.json"
    input_path.write_text(
        json.dumps({"context": context, "previousReport": previous_report}, ensure_ascii=False),
        encoding="utf-8",
    )
    bridge_path = tmp_path / "helper-bridge.mjs"
    bridge_path.write_text(_NODE_BRIDGE, encoding="utf-8")
    import os

    environment = os.environ.copy()
    environment["AERGIA_FIT_HELPER"] = SKILL_HELPER.as_uri()
    result = subprocess.run(
        ["node", str(bridge_path), str(input_path), "fill" if fill else "template"],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
        env=environment,
    )
    return json.loads(result.stdout)


def test_real_helper_preserves_reconciled_requirements_and_remaps_refresh_citations(tmp_path):
    job_description = "Candidates must have at least 5 years of Python development experience and build reliable APIs."
    profile = {
        "id": "profile",
        "type": "profile",
        "title": "Profile",
        "enabled": True,
        "data": {"name": "Example Candidate", "title": "Software Engineer"},
    }
    experience = {
        "id": "work",
        "type": "experience",
        "title": "Experience",
        "enabled": True,
        "data": [
            {"id": "job-1", "position": "Engineer", "description": "Built Python APIs and reliable services."}
        ],
    }
    as_of = date(2026, 11, 6)
    first_context = snapshot_context(
        job_description,
        _cv([profile, experience]),
        preliminary=None,
        as_of=as_of,
    )
    first_report = _node_report(tmp_path, first_context, fill=True)

    assert first_report["reviewed_requirement_ids"]
    assert first_report["requirements"] == first_context["template"]["requirements"]
    for submitted, frozen in zip(first_report["requirements"], first_context["template"]["requirements"], strict=True):
        assert submitted["importance_confidence"] == frozen["importance_confidence"]
        assert submitted["importance_evidence"] == frozen["importance_evidence"]

    first_result = assess_report(first_context, first_report)
    assert first_result["inventory_complete"] is True
    assert first_result["score_available"] is True
    assert first_result["canonical_report"]["requirements"] == first_report["requirements"]

    refreshed_context = snapshot_context(
        job_description,
        _cv([experience, profile]),
        preliminary=None,
        previous={"context": first_context, "report": first_result["report"]},
        as_of=as_of,
    )
    assert refreshed_context["delta"]["kind"] == "paths_remapped"
    assert refreshed_context["delta"]["reordered_fields"]
    refreshed_report = _node_report(
        tmp_path,
        refreshed_context,
        previous_report=first_result["report"],
        fill=False,
    )
    assert refreshed_report["inventory_complete"] is True
    assert refreshed_report["requirements"] == first_report["requirements"]

    old_paths = {
        citation["field_path"]
        for assessment in first_report["assessments"]
        for citation in assessment["citations"]
    }
    refreshed_paths = {
        citation["field_path"]
        for assessment in refreshed_report["assessments"]
        for citation in assessment["citations"]
    }
    assert old_paths
    assert refreshed_paths
    assert old_paths != refreshed_paths

    refreshed_result = assess_report(refreshed_context, refreshed_report)
    assert refreshed_result["inventory_complete"] is True
    assert refreshed_result["score_available"] is True
    assert refreshed_result["canonical_report"]["context_hash"] == refreshed_context["context_hash"]
