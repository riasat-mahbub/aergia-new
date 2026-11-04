"""Browser regression coverage for the renderer's serif fallback stack."""

from __future__ import annotations

from math import isclose

import pytest

from app.services.renderer import prepare_render_source, render_source_html
from app.services.renderer._pdf_runtime import _get_browser, close_browser


_GENERIC_SERIF_PREFERENCES = ("Times New Roman", "Courier New")
_DESCRIPTION = (
    "Designed a dependable reporting workflow for a small product team, "
    "turning scattered operational notes into clear weekly summaries. "
    "Worked with engineers and analysts to check source data, explain "
    "unexpected changes, and document decisions in language that people "
    "could use without extra meetings. Improved the review process with "
    "small, measured changes and shared the results with the team."
)


def _sections(style_case: str) -> tuple[list[dict], dict]:
    """Build a small synthetic CV and apply one serif setting path."""

    experience: dict = {
        "id": "experience",
        "type": "experience",
        "title": "Experience",
        "enabled": True,
        "data": [
            {
                "id": "sample-role",
                "position": "Product Analyst",
                "company": "Example Studio",
                "start_date": "2022-01",
                "end_date": "2025-01",
                "description": _DESCRIPTION,
            },
        ],
    }
    manifest_styles: dict = {}

    if style_case == "global body font token":
        manifest_styles["body_font"] = "serif"
    elif style_case == "section body typography token":
        experience["style"] = {"typography": {"body": {"font_family": "serif"}}}
    elif style_case == "legacy section layout stack":
        experience["style"] = {"layout": {"font_family": "Georgia, Crimson, serif"}}
    else:  # pragma: no cover - the parametrization is intentionally closed
        raise AssertionError(f"Unknown serif style case: {style_case}")

    sections = [
        {
            "id": "profile",
            "type": "profile",
            "title": "Profile",
            "enabled": True,
            "data": {
                "name": "Morgan Lee",
                "title": "Product Analyst",
                "email": "morgan@example.test",
                "location": "Halifax, NS",
                "summary": "Builds clear reporting tools for practical decisions.",
            },
        },
        experience,
    ]
    manifest = {
        "manifest_version": 2,
        "name": "Serif consistency regression",
        "zones": [{"id": "main", "styles": {"width": "full"}}],
        "placement": {"profile": "main", "experience": "main"},
        "global_styles": manifest_styles,
    }
    return sections, manifest


@pytest.mark.parametrize(
    "style_case",
    [
        "global body font token",
        "section body typography token",
        "legacy section layout stack",
    ],
)
async def test_serif_text_geometry_ignores_chromium_generic_serif_preference(style_case: str) -> None:
    """The same rendered CV should measure alike under different generic serif defaults."""

    sections, manifest = _sections(style_case)
    html = render_source_html(prepare_render_source(sections, manifest))
    browser = await _get_browser()
    measurements: list[dict] = []

    try:
        for generic_family in _GENERIC_SERIF_PREFERENCES:
            page = await browser.new_page(viewport={"width": 700, "height": 900})
            try:
                cdp = await page.context.new_cdp_session(page)
                await cdp.send(
                    "Page.setFontFamilies",
                    {"fontFamilies": {"serif": generic_family}},
                )
                await page.set_content(html, wait_until="load")
                await page.evaluate("() => document.fonts.ready")
                measurement = await page.evaluate("""() => {
                    const paragraph = document.querySelector(
                        '#experience .f-description > p'
                    );
                    if (!paragraph) return null;
                    const range = document.createRange();
                    range.selectNodeContents(paragraph);
                    const lines = [...range.getClientRects()];
                    return {
                        lineCount: lines.length,
                        lineWidths: lines.map(rect => rect.width),
                        lineTops: lines.map(rect => rect.top),
                        lineHeights: lines.map(rect => rect.height),
                        paragraphHeight: paragraph.getBoundingClientRect().height,
                        fontFamily: getComputedStyle(paragraph).fontFamily,
                    };
                }""")
                assert measurement is not None, "synthetic experience description was not rendered"
                assert "Times New Roman" in measurement["fontFamily"], (
                    f"{style_case} did not retain the named serif fallback in the rendered section: "
                    f"{measurement['fontFamily']}"
                )
                measurements.append({"generic_family": generic_family, **measurement})
            finally:
                await page.close()
    finally:
        await close_browser()

    times_metrics, courier_metrics = measurements
    geometry_matches = (
        times_metrics["lineCount"] == courier_metrics["lineCount"]
        and len(times_metrics["lineWidths"]) == len(courier_metrics["lineWidths"])
        and all(
            isclose(left, right, abs_tol=0.25)
            for left, right in zip(times_metrics["lineWidths"], courier_metrics["lineWidths"])
        )
        and all(
            isclose(left, right, abs_tol=0.25)
            for left, right in zip(times_metrics["lineTops"], courier_metrics["lineTops"])
        )
        and isclose(
            times_metrics["paragraphHeight"],
            courier_metrics["paragraphHeight"],
            abs_tol=0.25,
        )
    )
    assert geometry_matches, (
        f"{style_case} changed rendered serif geometry when Chromium's generic serif "
        f"preference changed: Times New Roman={times_metrics}, Courier New={courier_metrics}"
    )
