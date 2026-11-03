"""AST builder for the ``projects`` section.

Fields per entry: ``project``, ``link`` (the URL), ``date``, optional ``subtitle``,
``description``, ``tech`` (one per tech-stack item).
"""

from __future__ import annotations
from app.document_schema.models import Entry, FieldBlock, LayoutHints, Section, SectionInstance, TextStyle, TextRun
from ._utils import compact_url_label, format_date_range, normalize_url_scheme, rich_text_to_field_block


def build_projects(instance: SectionInstance, resolved_layout: LayoutHints | None = None) -> Section:
    rows = instance.data if isinstance(instance.data, list) else []

    entries: list[Entry] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        entry_id = str(row.get("id") or f"{instance.id}_entry")
        fields: list[FieldBlock] = []

        if row.get("name"):
            fields.append(FieldBlock(key="project", group="header", runs=[TextRun(text=str(row["name"]))]))

        # Chromium silently drops <a href> annotations without a scheme;
        # normalize so legacy/loose data still exports clickable links.
        # Keep the URL before the date in source order; the renderer places
        # the date with the title and the URL in the metadata row below.
        url = normalize_url_scheme(row.get("url"))
        link_text = str(row.get("link_text") or "").strip() or compact_url_label(url)
        if url:
            fields.append(FieldBlock(
                key="link", group="header", align="right",
                runs=[TextRun(text=link_text, style=TextStyle(link=url))],
            ))
        date_style = resolved_layout.date_style if resolved_layout else None
        date = format_date_range(
            str(row.get("start_date") or ""),
            row.get("end_date"),
            False,
            date_style,
        )
        if date:
            fields.append(FieldBlock(key="date", group="secondary", align="right", runs=[TextRun(text=date)]))
        subtitle = str(row.get("subtitle") or "").strip()
        if subtitle:
            fields.append(FieldBlock(key="subtitle", group="secondary", runs=[TextRun(text=subtitle)]))
        desc_block = rich_text_to_field_block("description", row.get("description"))
        if desc_block:
            fields.append(desc_block)

        tech = row.get("tech_stack") or []
        for t in tech:
            if not t:
                continue
            fields.append(FieldBlock(key="tech", group="body", runs=[TextRun(text=str(t))]))

        if fields:
            entries.append(Entry(id=entry_id, fields=fields))

    return Section(
        id=instance.id,
        type="projects",
        title=instance.title or "Projects",
        enabled=instance.enabled,
        entries=entries,
    )
