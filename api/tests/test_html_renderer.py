"""HTML renderer smoke tests.

Verify the renderer emits a complete HTML5 document with the right CSS
variables, escapes user-provided text, and respects the policy's
``show_title`` flag."""

from __future__ import annotations

import hashlib
import re

from app.document_schema.models import (
    Customizations,
    Document,
    Entry,
    FieldBlock,
    Section,
    SectionPolicy,
    SectionTypography,
    SubsectionStyle,
    TemplateManifest,
    TextStyle,
    TextRun,
    TypographyRole,
    Zone,
    LayoutHints,
)
from app.services.renderer import resolve
from app.services.renderer.html import HTMLDocumentRenderer



def _model():
    manifest = TemplateManifest(
        name="M",
        zones=[Zone(id="main", styles={"width": "full"})],
        placement={"profile": "main"},
        global_styles={"accent_color": "#aabbcc", "body_font": "sans-serif", "heading_font": "sans-serif"},
    )
    doc = Document(sections=[
        Section(
            id="p", type="profile", title="P", enabled=True,
            policy=SectionPolicy(show_title=False),
            entries=[Entry(id="e1", fields=[FieldBlock(key="name", runs=[TextRun(text="Ada<script>")])])],
        )
    ])
    return resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())


MODERN_ID = "generic-modern"


def _manifest(template_id=MODERN_ID):
    from app.db.seed import SEED_TEMPLATES
    seed = next(t for t in SEED_TEMPLATES if t["id"] == template_id)
    return TemplateManifest.model_validate(seed["manifest"])


class _CVStub:
    def __init__(self, sections):
        self.sections = sections


def _cv(sections):
    return _CVStub(sections)


def _resolve(cv, manifest):
    from app.services.renderer.builders import build_document
    doc = build_document(cv, manifest)
    return resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
def test_renders_doctype_and_body():
    html = HTMLDocumentRenderer().render(_model())
    assert "<!DOCTYPE html>" in html
    assert "<body>" in html
    assert "</body>" in html


def test_reference_model_html_output_is_stable():
    """Keep the small reference document stable during renderer refactors."""

    html = HTMLDocumentRenderer().render(_model()).encode("utf-8")
    assert hashlib.sha256(html).hexdigest() == (
        "265f55eddf768f7df2eb83c7df0c78b88eeeee7f32d1d222155cd340be483deb"
    )

def test_renders_preview_page_flow_metadata_without_changing_document_structure():
    html = HTMLDocumentRenderer().render(_model())
    assert '<div class="zone" data-preview-zone="true" data-preview-zone-id="main"' in html
    assert '<section id="p" data-preview-section="true" data-preview-section-id="p"' in html
    assert 'data-preview-break-before="false"' in html
    assert 'data-preview-heading-keeps-with-first="true"' in html
    assert 'data-preview-entry="true" data-preview-entry-id="e1" data-preview-keep-together="true"' in html
    entry_open = re.search(r'<div class="entry"[^>]*>', html)
    assert entry_open is not None
    assert entry_open.group(0).count(" style=") == 1


def test_renders_css_vars_as_root_block():
    model = _model()
    assert "--accent: #aabbcc;" in HTMLDocumentRenderer().render(model)
    assert "--body-font: Inter, system-ui, sans-serif;" in HTMLDocumentRenderer().render(model)


def test_minimal_defaults_apply_to_body_fields_and_leave_name_hierarchy_intact():
    manifest = _manifest("generic-minimal")
    doc = Document(sections=[
        Section(id="p", type="profile", title="Profile", entries=[Entry(id="p1", fields=[
            FieldBlock(key="name", runs=[TextRun(text="Ada Lovelace")]),
            FieldBlock(key="email", runs=[TextRun(text="ada@example.test")]),
            FieldBlock(key="summary", runs=[TextRun(text="Mathematician and writer.")]),
        ])]),
        Section(id="x", type="experience", title="Experience", entries=[Entry(id="x1", fields=[
            FieldBlock(key="position", group="header", runs=[TextRun(text="Engineer")]),
            FieldBlock(key="date", group="secondary", align="right", runs=[TextRun(text="2020–2026")]),
            FieldBlock(key="description", group="body", runs=[TextRun(text="Built analytical engines.")]),
        ])]),
    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    assert "--body-size: 0.875rem;" in html
    assert "--body-line-height: 1.4;" in html
    assert "--spacing-section: 16px;" in html
    assert "--spacing-entry: 8px;" in html
    assert "--spacing-field: 4px;" in html
    assert "line-height: var(--body-line-height, normal);" in html
    assert "font-size: var(--body-size, 0.75rem);" in html
    assert "font-size:var(--body-size,0.75rem); line-height:1.2" in html
    assert "gap:var(--spacing-entry, var(--spacing-subsection, 0px))" in html
    assert "gap:var(--spacing-field, var(--spacing-subsection, 0px))" in html
    # The template default applies to body-sized fields. Name and section
    # heading keep their established 18 pt and 12 pt CSS sizes.
    assert ".f-name { font-size: 1.5rem; font-weight: 700; }" in html
    assert 'font-size:1rem;font-weight:700' in html
    assert 'data-preview-body-size="true"' not in html


def test_classic_defaults_improve_body_readability_and_keep_compact_sections():
    manifest = _manifest("generic-classic")
    doc = Document(sections=[
        Section(id="p", type="profile", title="Profile", entries=[Entry(id="p1", fields=[
            FieldBlock(key="name", runs=[TextRun(text="Ada Lovelace")]),
            FieldBlock(key="email", runs=[TextRun(text="ada@example.test")]),
            FieldBlock(key="summary", runs=[TextRun(text="Mathematician and writer.")]),
        ])]),
        Section(id="x", type="experience", title="Experience", entries=[Entry(id="x1", fields=[
            FieldBlock(key="position", group="header", runs=[TextRun(text="Engineer")]),
            FieldBlock(key="date", group="secondary", align="right", runs=[TextRun(text="2020 – 2026")]),
            FieldBlock(key="description", group="body", runs=[TextRun(text="Built analytical engines.")]),
        ])]),
    ])
    html = HTMLDocumentRenderer().render(resolve(doc, HTMLDocumentRenderer(), manifest, Customizations()))

    assert "--body-size: 0.875rem;" in html
    assert "--body-line-height: 1.4;" in html
    assert "--spacing-section: 20px;" in html
    assert "--spacing-subsection: 0px;" in html
    assert "--spacing-entry: 8px;" in html
    assert "--spacing-field: 4px;" in html
    assert ".f-name { font-size: 1.5rem; font-weight: 700; }" in html
    assert 'font-size:1rem;font-weight:700' in html


def test_classic_authored_section_styles_and_compact_override_remain_effective():
    manifest = _manifest("generic-classic")
    doc = Document(sections=[Section(
        id="x",
        type="experience",
        title="Experience",
        typography=SectionTypography(body=TypographyRole(font_size="large", line_height="tight")),
        subsection=SubsectionStyle(entry_gap="none", field_gap="roomy"),
        entries=[Entry(id="e", fields=[
            FieldBlock(key="position", group="header", runs=[TextRun(text="Engineer")]),
            FieldBlock(key="company", group="secondary", runs=[TextRun(text="Acme")]),
        ])],
    )])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations(spacing="compact"))
    html = HTMLDocumentRenderer().render(model)
    entries_open = re.search(r'<div class="section-entries"[^>]*>', html)
    entry_open = re.search(r'<div class="entry"[^>]*>', html)

    assert model.css_vars["--spacing-section"] == "20px"
    assert model.css_vars["--spacing-entry"] == "0px"
    assert model.css_vars["--spacing-field"] == "0px"
    assert "--section-body-size:1.125rem" in html
    assert "line-height:1.2" in html
    assert entries_open is not None and "gap:0" in entries_open.group(0)
    assert entry_open is not None and "gap:16px" in entry_open.group(0)


def test_explicit_profile_body_size_preserves_name_hierarchy():
    manifest = _manifest("generic-minimal")
    doc = Document(sections=[Section(
        id="p",
        type="profile",
        title="Profile",
        typography=SectionTypography(body=TypographyRole(font_size="large", line_height="relaxed")),
        entries=[Entry(id="p1", fields=[FieldBlock(key="name", runs=[TextRun(text="Ada Lovelace")])])],
    )])
    html = HTMLDocumentRenderer().render(resolve(doc, HTMLDocumentRenderer(), manifest, Customizations()))
    assert 'data-preview-body-size="true"' in html
    assert "--section-body-size:1.125rem" in html
    assert "line-height:1.7" in html
    assert 'section[data-preview-body-size] .f-name' not in html


def test_explicit_none_spacing_controls_override_minimal_template_gaps():
    manifest = _manifest("generic-minimal")
    doc = Document(sections=[Section(
        id="x",
        type="experience",
        title="Experience",
        subsection=SubsectionStyle(spacing_after="none", entry_gap="none", field_gap="none"),
        entries=[Entry(id="e", fields=[
            FieldBlock(key="position", group="header", runs=[TextRun(text="Engineer")]),
            FieldBlock(key="company", group="secondary", runs=[TextRun(text="Acme")]),
        ])],
    )])
    html = HTMLDocumentRenderer().render(resolve(doc, HTMLDocumentRenderer(), manifest, Customizations()))
    section_open = re.search(r'<section id="x"[^>]*>', html)
    entries_open = re.search(r'<div class="section-entries"[^>]*>', html)
    entry_open = re.search(r'<div class="entry"[^>]*>', html)
    assert section_open is not None and "margin-bottom:0" in section_open.group(0)
    assert entries_open is not None and "gap:0" in entries_open.group(0)
    assert entry_open is not None and "gap:0" in entry_open.group(0)


def test_css_variable_allowlist_rejects_unrecognized_values_and_names():
    manifest = _manifest("generic-minimal")
    model = resolve(Document(sections=[]), HTMLDocumentRenderer(), manifest, Customizations())
    model = model.model_copy(update={
        "css_vars": {
            **model.css_vars,
            "--body-size": "calc(1rem)",
            "--body-line-height": "normal !important",
            "--spacing-entry": "0px; color:red",
            "--unknown": "breakout",
        },
    })
    html = HTMLDocumentRenderer().render(model)
    assert "calc(1rem)" not in html
    assert "normal !important" not in html
    assert "0px; color:red" not in html
    assert "breakout" not in html


def test_escapes_user_provided_text():
    html = HTMLDocumentRenderer().render(_model())
    # <script> from the user-provided text becomes &lt;script&gt;
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_style_values_cannot_break_out_of_style_attribute():
    """A hostile color must be rejected before HTML serialization."""
    import pytest

    with pytest.raises(ValueError):
        TextStyle(color='red" onmouseover="alert(1)')


def test_profile_section_omits_h2_when_show_title_is_false():
    model = _model()
    html = HTMLDocumentRenderer().render(model)
    assert "<h2" not in html


def test_underline_text_style_emits_text_decoration_underline():
    """Per-field underline styling reaches the rendered HTML."""
    manifest = _manifest(MODERN_ID)
    cv = _cv([{
        "id": "s1", "type": "experience", "title": "Work", "enabled": True,
        "style": {"text": {"position": {"underline": True}}},
        "data": [{
            "id": "e1", "position": "Engineer", "company": "Acme",
            "start_date": "2024-01", "end_date": None, "current": True,
        }],
    }])
    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert "text-decoration:underline" in html


def test_strike_text_style_emits_text_decoration_line_through():
    """Per-field strikethrough styling reaches the rendered HTML."""
    manifest = _manifest(MODERN_ID)
    cv = _cv([{
        "id": "s1", "type": "experience", "title": "Work", "enabled": True,
        "style": {"text": {"position": {"strike": True}}},
        "data": [{
            "id": "e1", "position": "Engineer", "company": "Acme",
            "start_date": "2024-01", "end_date": None, "current": True,
        }],
    }])
    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert "text-decoration:line-through" in html


def test_underline_and_strike_combine_into_single_text_decoration():
    """When both flags are set, the CSS uses one declaration with both
    values so the browser applies both instead of letting the second
    override the first."""
    manifest = _manifest(MODERN_ID)
    cv = _cv([{
        "id": "s1", "type": "experience", "title": "Work", "enabled": True,
        "style": {"text": {"position": {"underline": True, "strike": True}}},
        "data": [{
            "id": "e1", "position": "Engineer", "company": "Acme",
            "start_date": "2024-01", "end_date": None, "current": True,
        }],
    }])
    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert "text-decoration:underline line-through" in html
    pos_open = html.find('<div class="f-position"')
    pos_close = html.find("</div>", pos_open)
    pos_span = html[pos_open:pos_close]
    assert pos_span.count("text-decoration:") == 1


def test_section_shows_h2_when_show_title_is_true():
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    doc = Document(sections=[
        Section(
            id="x", type="experience", title="Experience", enabled=True,
            policy=SectionPolicy(show_title=True),
            entries=[Entry(id="e1", fields=[FieldBlock(key="position", runs=[TextRun(text="Dev")])])],
        )
    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert "<h2" in html
    assert "Experience" in html


def test_render_bytes_returns_utf8_bytes():
    html = HTMLDocumentRenderer().render_bytes(_model())
    assert isinstance(html, bytes)
    assert html.startswith(b"<!DOCTYPE html>")


def test_date_style_month_yyyy_renders_in_experience():
    """layout.date_style = {key: "Mon YYYY"} flows through the builder and
    renders as ``Mar 2024`` (not ``2024-03``).
    """
    manifest = _manifest(MODERN_ID)
    cv = _cv([{
        "id": "s1", "type": "experience", "title": "Work", "enabled": True,
        "style": {"layout": {"date_style": {"key": "Mon YYYY", "rangeSep": " – "}}},
        "data": [{
            "id": "e1", "position": "Eng", "company": "Acme",
            "start_date": "2024-03", "end_date": None, "current": True,
        }],
    }])
    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert "Mar 2024" in html
    assert "2024-03" not in html

def test_date_style_yyyy_dash_mm_renders_in_education():
    """An explicit YYYY-MM format stays as YYYY-MM."""
    manifest = _manifest(MODERN_ID)
    cv = _cv([{
        "id": "s1", "type": "education", "title": "Ed", "enabled": True,
        "style": {"layout": {"date_style": {"key": "YYYY-MM", "rangeSep": " – "}}},
        "data": [{
            "id": "e1", "degree": "BSc", "institution": "U",
            "start_date": "2020-09", "end_date": "2024-06",
        }],
    }])
    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert "2020-09 – 2024-06" in html


def test_date_style_defaults_to_month_yyyy():
    """Dates without a section override use the professional Month YYYY format."""
    manifest = _manifest(MODERN_ID)
    cv = _cv([{
        "id": "s1", "type": "experience", "title": "Work", "enabled": True,
        "data": [{
            "id": "e1", "position": "Eng", "company": "Acme",
            "start_date": "2024-03", "end_date": None, "current": True,
        }],
    }])
    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert "March 2024 – Present" in html


def test_date_style_mon_yyyy_renders_in_research_single_date():
    """Single-date sections (research, certifications) honor date_style too."""
    manifest = _manifest(MODERN_ID)
    cv = _cv([{
        "id": "s1", "type": "research", "title": "Papers", "enabled": True,
        "style": {"layout": {"date_style": {"key": "Mon YYYY", "rangeSep": " – "}}},
        "data": [{"id": "p1", "title": "Paper", "publication_date": "2024-03"}],
    }])
    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert "Mar 2024" in html


def test_certification_description_renders_as_rich_text():
    manifest = _manifest(MODERN_ID)
    cv = _cv([{
        "id": "s1", "type": "certifications", "title": "Certifications", "enabled": True,
        "data": [{
            "id": "c1",
            "name": "AWS SAA",
            "description": [{
                "type": "bullet_list",
                "items": [{"text": "Cloud security foundations", "style": {"bold": True}}],
            }],
        }],
    }])
    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert "f-description" in html
    assert "Cloud security foundations" in html
    assert "font-weight:700" in html


def test_all_date_style_presets_render():
    """Every preset renders a non-YYYY-MM form for current roles; the
    The explicit YYYY-MM preset renders literally."""
    from app.services.renderer.builders._utils import DATE_STYLE_OPTIONS
    manifest = _manifest(MODERN_ID)
    for preset in DATE_STYLE_OPTIONS:
        key, _label, _sep = preset
        cv = _cv([{
            "id": "s1", "type": "experience", "title": "Work", "enabled": True,
            "style": {"layout": {"date_style": {"key": key, "rangeSep": " – "}}},
            "data": [{
                "id": "e1", "position": "Eng", "company": "Acme",
                "start_date": "2024-03", "end_date": None, "current": True,
            }],
        }])
        html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
        assert " – Present" in html, f"preset {key} didn't produce a date range"
        if key == "YYYY-MM":
            assert "2024-03 – Present" in html
        else:
            assert "2024-03 – Present" not in html, f"preset {key} fell back to YYYY-MM"


def test_html_renderer_uses_resolved_css_not_manifest_css():
    """The renderer reads from ``RenderModel`` (resolved CSS), not from the
    manifest directly. A manifest with the ``narrow`` token must produce
    CSS containing the resolved percentage value, not the token name.
    """
    manifest = TemplateManifest(
        name="M",
        zones=[Zone(id="main", styles={"width": "narrow", "padding": "comfortable"})],
        placement={"profile": "main"},
        global_styles={"accent_color": "#aabbcc", "body_font": "sans-serif", "heading_font": "sans-serif"},
    )
    doc = Document(sections=[
        Section(id="p", type="profile", title="P", enabled=True,
                entries=[Entry(id="e1", fields=[FieldBlock(key="name", runs=[TextRun(text="Ada")])])])
    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    # The resolved zone width is 30%, not the literal "narrow" token.
    assert "30%" in html
    assert "narrow" not in html
    # The resolved padding is 24px.
    assert "24px" in html
    # The resolved body font stack is the rendered value, not the token.
    assert "Inter, system-ui, sans-serif" in html
    # The accent color resolved through the manifest's hex literal.
    assert "#aabbcc" in html


def test_same_group_fields_render_in_one_row():
    """Fields sharing a group render inside a single .field-row div."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"profile": "main"},
    )
    doc = Document(sections=[
        Section(id="p", type="profile", title="Profile", entries=[Entry(id="e", fields=[
            FieldBlock(key="name", group="main", runs=[TextRun(text="Ada")]),
            FieldBlock(key="email", group="contact", runs=[TextRun(text="a@b.com")]),
            FieldBlock(key="phone", group="contact", runs=[TextRun(text="123")]),
            FieldBlock(key="summary", group="summary", runs=[TextRun(text="Pioneer")]),
        ])]),
    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    rows = re.findall(r'<div class="field-row(?: contact-row)?"[^>]*>((?:<div class="f-[^"]*"[^>]*>.*?</div>)+)</div>', html, re.S)
    assert len(rows) == 3  # main, contact, summary
    contact_row = next(r for r in rows if "a@b.com" in r)
    assert "123" in contact_row
    assert "Ada" not in contact_row  # name is in its own row


def test_social_field_with_link_wraps_icon_and_label_in_anchor():
    """A known social icon plus its URL wraps the icon SVG and the label in
    a single ``<a href>`` so the icon itself becomes a clickable hyperlink
    in the rendered PDF. The icon+label pair intentionally omits the trailing
    ↗ glyph (it would clutter the icon row); without a URL the field falls
    back to a plain ``<span class="f-social">``."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"profile": "main"},
    )
    doc = Document(sections=[
        Section(id="p", type="profile", title="Profile", entries=[Entry(id="e", fields=[
            FieldBlock(
                key="social_links.0",
                group="social",
                icon="x",
                runs=[TextRun(text="X", style=TextStyle(link="https://x.com/me"))],
            ),
        ])]),
    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    assert 'href="https://x.com/me"' in html
    # Icon and label live inside the anchor; the glyph is intentionally absent.
    anchor = re.search(r'<a class=\"f-social-link\" href=\"https://x\.com/me\"[^>]*>(.+?)</a>', html, re.S)
    assert anchor is not None
    body = anchor.group(1)
    assert '<span class="f-icon"' in body
    assert "<svg" in body
    assert "X" in body
    assert '<span aria-hidden="true"> ↗</span>' not in body

def test_social_field_without_link_renders_span_only():
    """When no link is set the field is NOT wrapped in an anchor (avoids a
    dead ``<a href="">``). The plain-text icon+label still renders."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"profile": "main"},
    )
    doc = Document(sections=[
        Section(id="p", type="profile", title="Profile", entries=[Entry(id="e", fields=[
            FieldBlock(key="social_links.0", group="social", icon="x",
                       runs=[TextRun(text="X")]),
        ])]),
    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    assert '<a href=' not in html
    assert '<span class="f-icon"' in html
    assert "<svg" in html
    assert "X" in html


def test_site_field_with_url_renders_anchor():
    """A ``site`` field keeps its clickable destination without an arrow."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"profile": "main"},
    )
    doc = Document(sections=[
        Section(id="p", type="profile", title="Profile", entries=[Entry(id="e", fields=[
            FieldBlock(
                key="site",
                group="contact",
                runs=[TextRun(
                    text="aergia.dev",
                    style=TextStyle(link="https://aergia.dev"),
                )],
            ),
        ])]),
    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    assert '<a href="https://aergia.dev"' in html
    assert 'class="f-site"' in html
    assert '<span aria-hidden="true"> ↗</span>' not in html


def test_social_field_with_unknown_icon_renders_text_only():
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"profile": "main"},
    )
    doc = Document(sections=[
        Section(id="p", type="profile", title="Profile", entries=[Entry(id="e", fields=[
            FieldBlock(key="social_links.0", group="social", icon="nonexistent-icon-key",
                           runs=[TextRun(text="Fedi")]),
        ])]),

    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    assert "<svg" not in html
    assert "Fedi" in html

def test_ungrouped_fields_render_each_in_their_own_row():
    """group=None fields keep the pre-rows stacked look — each field gets
    its own .field-row wrapper, consecutive None fields are NOT merged."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    doc = Document(sections=[
        Section(id="x", type="experience", title="Work", entries=[Entry(id="e", fields=[
            FieldBlock(key="position", runs=[TextRun(text="Dev")]),
            FieldBlock(key="company", runs=[TextRun(text="Co")]),
        ])]),
    ])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    rows = re.findall(r'<div class="field-row"[^>]*>.*?</div>', html, re.S)
    assert len(rows) == 2
    assert "Dev" in rows[0] and "Co" in rows[1]


def test_right_rail_date_gets_margin_left_auto():
    """A field with align=right is pushed to the row's right edge."""
    manifest = TemplateManifest(name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"})
    doc = Document(sections=[Section(id="x", type="experience", title="Work", entries=[Entry(id="e", fields=[
        FieldBlock(key="position", group="header", runs=[TextRun(text="Engineer")]),
        FieldBlock(key="date", group="header", align="right", runs=[TextRun(text="2026")]),
    ])])])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert 'margin-left:auto' in html
    # the rail field sits in the same row as the header field
    row = re.search(r'<div class="field-row"[^>]*>((?:<div class="f-[^"]*"[^>]*>.*?</div>)+)</div>', html, re.S).group(0)
    assert 'Engineer' in row and '2026' in row


def test_centered_section_justifies_rows_center():
    """No rail: row justify-content mirrors the section's text_align."""
    manifest = TemplateManifest(name="M", zones=[Zone(id="main", styles={})], placement={"profile": "main"})
    doc = Document(sections=[Section(id="p", type="profile", title="Profile",
        subsection=SubsectionStyle(text_align="center"),
        entries=[Entry(id="e", fields=[
            FieldBlock(key="name", group="main", runs=[TextRun(text="Ada")]),
        ])])])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert 'justify-content:center' in html


def test_rail_row_ignores_section_text_align():
    """Rail wins: a right rail stays right even if the section is centered."""
    manifest = TemplateManifest(name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"})
    doc = Document(sections=[Section(id="x", type="experience", title="Work",
        subsection=SubsectionStyle(text_align="center"),
        entries=[Entry(id="e", fields=[
            FieldBlock(key="position", group="header", runs=[TextRun(text="Engineer")]),
            FieldBlock(key="date", group="header", align="right", runs=[TextRun(text="2026")]),
        ])])])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert 'margin-left:auto' in html  # rail present
    assert 'justify-content:center' not in html  # not applied to the rail row


def test_default_rows_use_flex_start():
    """No text_align, no rail: flex-start (the previous behavior)."""
    manifest = TemplateManifest(name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"})
    doc = Document(sections=[Section(id="x", type="experience", title="Work", entries=[Entry(id="e", fields=[
        FieldBlock(key="company", group="secondary", runs=[TextRun(text="Co")]),
    ])])])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert 'justify-content:flex-start' in html


def test_project_link_without_subtitle_uses_right_aligned_metadata_row():
    """A project without a date or subtitle still gets a right-aligned link row."""
    manifest = TemplateManifest(name="M", zones=[Zone(id="main", styles={})], placement={"projects": "main"})
    doc = Document(sections=[Section(
        id="pr", type="projects", title="Projects", policy=SectionPolicy(entry_layout="stack"),
        entries=[Entry(id="e", fields=[
        FieldBlock(key="project", group="header", runs=[TextRun(text="Aergia")]),
        FieldBlock(key="link", group="secondary", align="right",
                   runs=[TextRun(text="Repo", style=TextStyle(link="https://aergia.dev"))]),
    ])],
    )])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert "entry-structured" in html
    assert 'class="entry-meta-row entry-project-meta-row"' in html
    assert 'class="entry-link-row"' not in html
    assert 'margin-left:auto;max-width:60%;text-align:right;overflow-wrap:anywhere' in html
    assert 'class="f-link"' in html
    assert 'href="https://aergia.dev"' in html
    assert "grid-template-columns:5fr 1fr" not in html
    assert '<span aria-hidden="true"> ↗</span>' not in html
    assert html.index("Aergia") < html.index("entry-project-meta-row") < html.index("Repo")


def test_field_typography_groups_match_section_grammar():
    """Header titles share the 600-weight rule; venue/issuer join the
    secondary line; link joins the small-meta group — the experience/
    education grammar applied to projects/certifications/research."""
    html = HTMLDocumentRenderer().render(_model())

    # Weight-600 header rule now covers the renamed section titles.
    # ``.f-category`` is also in this rule: the skills category label is a
    # header-style token (it groups tags), so it gets the same emphasis.
    assert ".f-degree, .f-project, .f-certification, .f-paper, .f-category { font-weight: 600;" in html
    # venue/issuer render at the secondary (0.875rem) size; category shares it.
    assert ".f-title, .f-company, .f-institution, .f-category, .f-venue, .f-issuer { font-size: var(--body-size, 0.875rem);" in html
    assert ".f-summary, .f-description { font-size: var(--body-size, 0.75rem);" in html
    # The dead .f-url class is gone (no builder emits key='url').

    assert ".f-url" not in html


def test_chip_keys_render_field_as_inline_pill():
    """LayoutHints.chip_keys = ['tech'] renders the tech field as an
    inline chip pill span, not a block-level div. CSS rule emitted too."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"projects": "main"},
    )
    doc = Document(sections=[Section(id="pr", type="projects", title="Projects", entries=[Entry(id="e", fields=[
        FieldBlock(key="project", group="header", runs=[TextRun(text="Aergia")]),
        FieldBlock(key="tech", group="body", runs=[TextRun(text="Python")]),
    ])])])
    # Inject chip_keys into the resolved layout
    from app.services.renderer.builders import build_section_style
    style, policy = build_section_style("projects", None, manifest)
    doc.sections[0] = doc.sections[0].model_copy(update={
        "layout": (doc.sections[0].layout or __import__("app.document_schema.models", fromlist=["LayoutHints"]).LayoutHints()).model_copy(update={"chip_keys": ["tech"]}),
        "policy": policy,
    })
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert '<span class="f-chip">Python</span>' in html
    assert ".f-chip {" in html


def test_projects_default_tech_stack_renders_as_one_wrapping_chip_group():
    """The project default groups repeated tech fields inside a wrapping row."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"projects": "main"},
    )
    cv = _cv([{
        "id": "p",
        "type": "projects",
        "title": "Projects",
        "enabled": True,
        "data": [{
            "id": "e",
            "name": "Aergia",
            "description": "CV builder",
            "tech_stack": ["Python", "FastAPI", "React"],
        }],
    }])

    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))
    assert html.count('<div class="f-chip-group">') == 1
    assert html.count('<span class="f-chip">') == 3
    assert html.index('class="f-description"') < html.index('<div class="f-chip-group">')
    assert ".f-chip-group {" in html
    assert "background:#eff6ff; padding:2px 8px; border-radius:9999px" in html
    assert ".f-chip-link { display:inline-flex; text-decoration:none;" in html


def test_projects_partial_layout_override_keeps_tech_chip_group():
    """Unrelated project layout settings must preserve the chip default."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"projects": "main"},
    )
    cv = _cv([{
        "id": "p",
        "type": "projects",
        "title": "Projects",
        "enabled": True,
        "style": {"layout": {"break_before": True}},
        "data": [{
            "id": "e",
            "name": "Aergia",
            "tech_stack": ["Python", "FastAPI"],
        }],
    }])

    html = HTMLDocumentRenderer().render(_resolve(cv, manifest))

    assert html.count('<span class="f-chip">') == 2
    assert '<div class="f-chip-group">' in html
    assert 'data-preview-break-before="true"' in html


def test_stack_layout_groups_chip_fields_for_horizontal_wrapping():
    """The chip grouping also works when a project opts into stack layout."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"projects": "main"},
    )
    doc = Document(sections=[Section(
        id="p",
        type="projects",
        title="Projects",
        policy=SectionPolicy(entry_layout="stack"),
        layout=LayoutHints(chip_keys=["tech"]),
        entries=[Entry(id="e", fields=[
            FieldBlock(key="project", group="header", runs=[TextRun(text="Aergia")]),
            FieldBlock(key="tech", group="body", runs=[TextRun(text="Python")]),
            FieldBlock(key="tech", group="body", runs=[TextRun(text="FastAPI")]),
        ])],
    )])

    html = HTMLDocumentRenderer().render(resolve(doc, HTMLDocumentRenderer(), manifest, Customizations()))

    assert html.count('<span class="f-chip">') == 2
    assert '<div class="f-chip-group">' in html


def test_skills_inline_renders_category_and_tags_on_one_line():
    """policy.skill_variant = 'inline' renders each entry as
    'Category: tag, tag, tag' on a single line. Each tag is a separate
    span so per-run :class:`TextStyle` (font-size/color/bold) survives
    the inline layout."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"skills": "main"},
    )
    doc = Document(sections=[Section(id="sk", type="skills", title="Skills", entries=[Entry(id="e", fields=[
        FieldBlock(key="category", group="body", runs=[TextRun(text="Languages")]),
        FieldBlock(key="tag.0", group="body", runs=[TextRun(text="Python")]),
        FieldBlock(key="tag.1", group="body", runs=[TextRun(text="Rust")]),
    ])])])
    doc.sections[0] = doc.sections[0].model_copy(update={
        "policy": SectionPolicy(skill_variant="inline"),
    })
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert 'f-skills-inline' in html
    assert 'Languages' in html
    # Each tag carries its own run span; comma separator is its own span.
    assert '<span class="f-tag">Python</span>' in html
    assert '<span class="f-tag">Rust</span>' in html
    assert '<span class="f-tag-sep">,</span>' in html

def test_heading_divider_emits_border_bottom_and_padding():
    """policy.heading_divider = True adds border-bottom + padding-bottom
    to the heading <h2> style."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    doc = Document(sections=[Section(id="x", type="experience", title="Experience", entries=[Entry(id="e", fields=[
        FieldBlock(key="position", group="header", runs=[TextRun(text="Dev")]),
    ])])])
    doc.sections[0] = doc.sections[0].model_copy(update={
        "policy": SectionPolicy(show_title=True, heading_divider=True),
    })
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert 'border-bottom:1px solid var(--accent,#1f2937)' in html
    assert 'padding-bottom:4px' in html
    # Bottom margin is 0 when the divider is on; the border + padding
    # supply the gap. Without this lock the heading emits ``margin:0 0 2px``
    # on top of the divider's border + padding, pushing the body 7px below
    # the title row instead of the intended ~5px.
    h2_m = re.search(r'<h2[^>]*>', html)
    assert h2_m is not None
    assert 'margin:0 0 0' in h2_m.group(0)
    assert 'margin:0 0 2px' not in h2_m.group(0)


def test_section_typography_and_spacing_use_independent_css_values():
    manifest = TemplateManifest(name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"})
    doc = Document(sections=[Section(
        id="x",
        type="experience",
        title="Experience",
        policy=SectionPolicy(show_title=True, heading_divider=True),
        subsection=SubsectionStyle(spacing_after="spacious", entry_gap="comfortable", field_gap="tight"),
        typography=SectionTypography(
            heading=TypographyRole(font_size="xl"),
            body=TypographyRole(font_size="large", line_height="relaxed", color="#123456"),
        ),
        entries=[Entry(id="e", fields=[
            FieldBlock(key="position", group="header", runs=[TextRun(text="Dev")]),
            FieldBlock(key="company", group="secondary", runs=[TextRun(text="Acme")]),
        ]),
    ])])
    html = HTMLDocumentRenderer().render(resolve(doc, HTMLDocumentRenderer(), manifest, Customizations()))
    assert "margin-bottom:40px" in html
    assert "gap:24px" in html
    assert "gap:4px" in html
    assert "font-size:1.25rem" in html
    assert "--section-body-size:1.125rem" in html
    assert "--section-body-color:#123456" in html
    assert "margin-bottom:40px;margin-bottom:var(--spacing-section" not in html


def test_two_column_field_spacing_does_not_move_right_rail():
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"projects": "main"},
    )
    doc = Document(sections=[Section(
        id="p",
        type="projects",
        title="Projects",
        policy=SectionPolicy(entry_layout="two-column"),
        subsection=SubsectionStyle(field_gap="comfortable"),
        entries=[Entry(id="e", fields=[
            FieldBlock(key="project", group="header", runs=[TextRun(text="Project")]),
            FieldBlock(key="date", group="header", align="right", runs=[TextRun(text="2026")]),
            FieldBlock(key="description", group="body", runs=[TextRun(text="Summary")]),
            FieldBlock(key="link", group="secondary", align="right", runs=[TextRun(text="Open")]),
        ])],
    )])
    html = HTMLDocumentRenderer().render(resolve(doc, HTMLDocumentRenderer(), manifest, Customizations()))
    entry_m = re.search(r'<div class="entry entry-structured"[^>]*>', html)
    metadata_row = re.search(r'<div class="entry-meta-row entry-project-meta-row"[^>]*>', html)
    assert entry_m is not None and metadata_row is not None
    assert "gap:24px" in entry_m.group(0)
    assert 'class="f-link" style="margin-left:auto;' in html
    assert html.index("Project") < html.index("2026") < html.index("Open") < html.index("Summary")
    assert 'class="entry-link-row"' not in html


def test_structured_research_keeps_title_date_metadata_link_and_body_ordered():
    """Research metadata precedes the full-width link and its description."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"research": "main"},
    )
    doc = Document(sections=[Section(id="r", type="research", title="Research", policy=SectionPolicy(entry_layout="two-column"), entries=[Entry(id="e", fields=[
        FieldBlock(key="paper", group="header", runs=[TextRun(text="Title")]),
        FieldBlock(key="date", group="header", align="right", runs=[TextRun(text="2026")]),
        FieldBlock(key="venue", group="secondary", runs=[TextRun(text="NeurIPS")]),
        FieldBlock(key="link", group="secondary", align="right",
                   runs=[TextRun(text="PDF", style=TextStyle(link="https://x"))]),
        FieldBlock(key="description", group="body", runs=[TextRun(text="Summary.")]),
    ])])])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert "entry-structured" in html
    assert "grid-template-columns:5fr 1fr" not in html
    assert html.index("Title") < html.index("2026") < html.index("NeurIPS")
    assert html.index("NeurIPS") < html.index("PDF") < html.index("Summary.")
    link_row = re.search(r'<div class="entry-link-row"[^>]*>(.+?)</div>', html, re.S)
    assert link_row is not None
    assert "f-link" in link_row.group(1)
    assert "width:100%" in link_row.group(0)


def test_structured_research_without_venue_keeps_link_before_description():
    """Missing venue leaves a full-width link row before the body."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"research": "main"},
    )
    doc = Document(sections=[Section(id="r", type="research", title="Research", policy=SectionPolicy(entry_layout="two-column"), entries=[Entry(id="e", fields=[
        FieldBlock(key="paper", group="header", runs=[TextRun(text="Title")]),
        FieldBlock(key="date", group="header", align="right", runs=[TextRun(text="2026")]),
        FieldBlock(key="link", group="secondary", align="right",
                   runs=[TextRun(text="PDF", style=TextStyle(link="https://x"))]),
        FieldBlock(key="description", group="body", runs=[TextRun(text="Summary.")]),
    ])])])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert "entry-structured" in html
    assert "entry-meta-row" not in html
    assert html.index("Title") < html.index("2026") < html.index("PDF") < html.index("Summary.")


def test_stack_layout_is_default_for_experience():
    """The stack entry layout (the existing rail pattern) is preserved
    for sections whose SECTION_POLICIES default is 'stack' — experience,
    education, profile, skills, languages, extras."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    # experience with no explicit policy — falls through to SECTION_POLICIES
    doc = Document(sections=[Section(id="x", type="experience", title="Experience", entries=[Entry(id="e", fields=[
        FieldBlock(key="position", group="header", runs=[TextRun(text="Dev")]),
        FieldBlock(key="company", group="header", runs=[TextRun(text="Co")]),
        FieldBlock(key="date", group="secondary", align="right", runs=[TextRun(text="2026")]),
        FieldBlock(key="description", group="body", runs=[TextRun(text="Did things.")]),
    ])])])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    # Experience retains the normal stack path.
    assert "entry-structured" not in html
    # Stack uses display:flex;flex-direction:column
    entry_m = re.search(r'<div class="entry"[^>]*>', html)
    assert entry_m is not None
    assert "display:flex" in entry_m.group(0)
    assert "flex-direction:column" in entry_m.group(0)


# ---------------------------------------------------------------------------
# Rich text block rendering tests
# ---------------------------------------------------------------------------


def _render_field_html(field: FieldBlock) -> str:
    """Render a single FieldBlock through the full pipeline and return the HTML."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    doc = Document(sections=[Section(
        id="x", type="experience", title="Experience",
        entries=[Entry(id="e", fields=[field])],
    )])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    return HTMLDocumentRenderer().render(model)


def test_rich_text_paragraph_renders_p_tag():
    field = FieldBlock(
        key="description", group="body", runs=[], rich_text=True,
        blocks=[{"type": "paragraph", "items": [{"text": "Hello "}, {"text": "world", "style": {"bold": True}}]}],
    )
    html = _render_field_html(field)
    assert "<p>" in html
    assert "</p>" in html
    assert "Hello " in html
    assert "world" in html


def test_rich_text_bullet_list_renders_ul_li():
    field = FieldBlock(
        key="description", group="body", runs=[], rich_text=True,
        blocks=[{"type": "bullet_list", "items": [{"text": "Item 1"}, {"text": "Item 2"}]}],
    )
    html = _render_field_html(field)
    assert "<ul><li>Item 1</li><li>Item 2</li></ul>" in html


def test_rich_text_numbered_list_renders_ol_li():
    field = FieldBlock(
        key="description", group="body", runs=[], rich_text=True,
        blocks=[{"type": "numbered_list", "items": [{"text": "First"}, {"text": "Second"}]}],
    )
    html = _render_field_html(field)
    assert "<ol><li>First</li><li>Second</li></ol>" in html


def test_rich_text_mixed_blocks_renders_sequentially():
    field = FieldBlock(
        key="description", group="body", runs=[], rich_text=True,
        blocks=[
            {"type": "paragraph", "items": [{"text": "Summary text"}]},
            {"type": "bullet_list", "items": [{"text": "Bullet item"}]},
        ],
    )
    html = _render_field_html(field)
    assert "<p>Summary text</p>" in html
    assert "<ul><li>Bullet item</li></ul>" in html


def test_rich_text_bold_inline_renders_span():
    field = FieldBlock(
        key="description", group="body", runs=[], rich_text=True,
        blocks=[{"type": "paragraph", "items": [{"text": "normal "}, {"text": "bold", "style": {"bold": True}}]}],
    )
    html = _render_field_html(field)
    assert "font-weight:700" in html
    assert "bold" in html


def test_rich_text_list_link_and_font_size_survive_html_rendering():
    field = FieldBlock(
        key="description", group="body", runs=[], rich_text=True,
        blocks=[{
            "type": "bullet_list",
            "items": [{"text": "Read more", "style": {"bold": True, "font_size": "large", "link": "https://example.com"}}],
        }],
    )
    html = _render_field_html(field)
    assert '<ul><li><a href="https://example.com"' in html
    assert "font-weight:700" in html
    assert "font-size:1.125rem" in html
    assert "Read more" in html


def test_legacy_string_description_renders_unchanged():
    """Legacy string descriptions still render as before."""
    field = FieldBlock(key="description", group="body", runs=[TextRun(text="Legacy text")])
    html = _render_field_html(field)
    assert "Legacy text" in html
    assert "f-description" in html


# ---------------------------------------------------------------------------
# Per-entry page break behavior
# ---------------------------------------------------------------------------


def _experience_section(entries, *, layout=None):
    """Build a simple experience section with the given entries and layout."""
    return Section(
        id="x", type="experience", title="Experience",
        layout=layout,
        entries=entries,
    )


def _experience_doc(section):
    return Document(sections=[section])


def test_keep_together_emits_break_inside_avoid_on_every_entry_default_on():
    """With ``keep_together=True`` (the schema default), each ``<div class=\"entry\">``
    carries ``break-inside:avoid``. The section wrapper carries no such declaration.
    Page-flow unit is the entry, not the section."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    section = _experience_section([
        Entry(id="e1", fields=[FieldBlock(key="position", group="header", runs=[TextRun(text="Dev")])]),
        Entry(id="e2", fields=[FieldBlock(key="position", group="header", runs=[TextRun(text="Eng")])]),
    ])
    doc = _experience_doc(section)
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    section_m = re.search(r'<section [^>]*style="([^"]*)"', html)
    assert section_m is not None
    assert "break-inside" not in section_m.group(1)

    entry_tags = re.findall(r'<div class="entry"[^>]*>', html)
    assert len(entry_tags) >= 2
    for tag in entry_tags:
        assert "break-inside:avoid" in tag, f"entry missing break-inside:avoid: {tag}"


def test_keep_together_false_emits_no_break_inside_on_entries():
    """When the user opts the section out of keep-together, no entry wrapper
    carries ``break-inside:avoid``. The flag is honored per entry."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    section = _experience_section(
        [
            Entry(id="e1", fields=[FieldBlock(key="position", group="header", runs=[TextRun(text="Dev")])]),
            Entry(id="e2", fields=[FieldBlock(key="position", group="header", runs=[TextRun(text="Eng")])]),
        ],
        layout=LayoutHints(keep_together=False),
    )
    doc = _experience_doc(section)
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    section_m = re.search(r'<section [^>]*style="([^"]*)"', html)
    assert section_m is not None
    assert "break-inside" not in section_m.group(1)
    assert "break-inside:avoid" not in html


def test_keep_together_applies_to_two_column_entries():
    """Two-column entries (policy.entry_layout='two-column', projects / research /
    certifications) also get ``break-inside:avoid`` on their structured entry wrapper."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"projects": "main"},
    )
    doc = Document(sections=[Section(
        id="p", type="projects", title="Projects",
        policy=SectionPolicy(entry_layout="two-column"),
        entries=[Entry(id="p1", fields=[
            FieldBlock(key="project", group="header", runs=[TextRun(text="Aergia")]),
            FieldBlock(key="link", group="secondary", align="right", runs=[TextRun(text="link")]),
            FieldBlock(key="description", group="body", runs=[TextRun(text="Built it.")]),
        ])],
    )])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    two_col_m = re.search(r'<div class="entry entry-structured"[^>]*>', html)
    assert two_col_m is not None
    assert "break-inside:avoid" in two_col_m.group(0)


def test_keep_together_applies_to_skills_entries():
    """Each skills category is its own entry; per-category ``break-inside:avoid``
    is what keeps tall categories from dragging the whole skills section to the
    next page."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"skills": "main"},
    )
    doc = Document(sections=[Section(
        id="s", type="skills", title="Skills",
        entries=[
            Entry(id="c1", fields=[
                FieldBlock(key="category", runs=[TextRun(text="Languages")]),
                FieldBlock(key="tag.0", runs=[TextRun(text="Python")]),
                FieldBlock(key="tag.1", runs=[TextRun(text="Rust")]),
            ]),
            Entry(id="c2", fields=[
                FieldBlock(key="category", runs=[TextRun(text="Tools")]),
                FieldBlock(key="tag.0", runs=[TextRun(text="vim")]),
            ]),
        ],
    )])
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)

    skill_entries = re.findall(r'<div class="entry f-skills-inline"[^>]*>', html)
    assert len(skill_entries) == 2
    for tag in skill_entries:
        assert "break-inside:avoid" in tag, f"skills entry missing break-inside:avoid: {tag}"


def test_section_wrapper_carries_no_break_inside_when_keep_together_off():
    """Regression guard for the pre-feature behavior: the section wrapper never
    carries ``break-inside`` at all, regardless of the flag. The flag's effect
    lives entirely on entry wrappers."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    for keep in (True, False):
        section = _experience_section(
            [Entry(id="e1", fields=[FieldBlock(key="position", group="header", runs=[TextRun(text="Dev")])])],
            layout=LayoutHints(keep_together=keep, break_before=True),
        )
        doc = _experience_doc(section)
        model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
        html = HTMLDocumentRenderer().render(model)
        section_m = re.search(r'<section [^>]*style="([^"]*)"', html)
        assert section_m is not None
        assert "break-inside" not in section_m.group(1)


def test_best_effort_keep_entry_together_comment_present():
    """The renderer emits a ``<!-- best-effort: keep_entry_together -->`` comment
    so debugging the live preview shows that the per-entry rule is best-effort."""
    manifest = TemplateManifest(
        name="M", zones=[Zone(id="main", styles={})], placement={"experience": "main"},
    )
    section = _experience_section([
        Entry(id="e1", fields=[FieldBlock(key="position", group="header", runs=[TextRun(text="Dev")])]),
    ])
    doc = _experience_doc(section)
    model = resolve(doc, HTMLDocumentRenderer(), manifest, Customizations())
    html = HTMLDocumentRenderer().render(model)
    assert "<!-- best-effort: keep_entry_together -->" in html
