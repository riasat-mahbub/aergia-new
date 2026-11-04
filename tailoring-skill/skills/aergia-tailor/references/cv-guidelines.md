# CV structure and presentation

Optional reference for content structure, readable formatting, and export
checks. Use it when those decisions are relevant. The main skill sets the
candidate's priorities, page-balancing sequence, and spacing baseline; this
guide adds no separate compression or page-length target. Follow the user's
preferences and any employer application instructions.

## Structure and content

- Use recognizable headings such as Work Experience, Education, Skills, and
  Projects. Distinguish personal or academic projects only when the evidence
  supports that label. An early-career CV can emphasize education and projects
  without inventing employment to fill a section.
- Keep the profile to a short, job-specific paragraph, normally one or two
  sentences. Put education, languages, and chronology in their own sections
  unless they directly strengthen that introduction. A target title can
  appear in the profile when it describes the candidate's qualifications or
  explicit role intent; preserve historical job titles.
- Make separate work contributions easy to scan with clear bullets. A concise
  paragraph can suit one connected point, but do not default to paragraphs to
  compress distinct contributions. For projects, use bullets when there are
  multiple contributions; a paragraph can work when the project makes one
  useful point. Bullets are a normal, professional CV format. A request for a
  compact CV does not by itself express a preference for paragraph formatting;
  handle length using the main skill's page-balancing sequence.
- For a supported rich-text `description` value, represent bullets as native
  blocks. Each item produces one bullet; do not imitate bullets with a literal
  glyph or Markdown marker in paragraph text:

  ```json
  [
    {
      "type": "bullet_list",
      "items": [
        { "text": "Supported contribution." },
        { "text": "Improved a second supported outcome." }
      ]
    }
  ]
  ```

  The server fills missing block and item IDs and returns them in the canonical
  candidate. Let it normalize those IDs.
- Keep comparable entries consistent. The source CV supplies evidence, not a
  binding layout or style preference. If the existing format no longer serves
  the tailored document, reconsider it coherently across the relevant section
  instead of changing isolated entries just to preserve the source's dominant
  style.
- Keep dates consistent and visibly attached to the right role or degree. Use
  month and year only when the evidence has that precision. Do not invent
  metrics or target a count of outcomes; concise qualitative results are useful
  when supported.

## Contacts and printed scanability

- Preserve supplied contact details and relevant professional links. City and
  region usually provide enough location detail; do not add a street address
  to satisfy a checklist. Follow the main skill's Halifax-only location rule.
  Aergia restores server-owned identity fields during preview. Mention
  material missing information in review notes rather than inventing it or
  editing source records.
- Keep useful links visible on the printed CV. For LinkedIn and GitHub, prefer
  direct addresses such as `linkedin.com/in/handle` and `github.com/handle`;
  for projects, show the domain and identifying path. Preserve user labels and
  the actual supplied destination, including meaningful paths and query
  information. Use a shorter address only when it is supplied as an existing
  URL. Do not claim to have checked link contents unless you read them.
- Help a reader find the role or project, organization, dates, and distinct
  contributions quickly. Keep essential information in document text rather
  than relying on icons or images. Use actual PDF and scanner findings as
  evidence; a scanner gap describes visibility in that document and does not
  establish that the candidate lacks the ability or that every ATS will behave
  the same way.

## Typography and supported layout

- Choose a simple suitable template and use only styles, tokens, and controls
  exposed by the session. Keep heading and body fonts consistent across
  sections, normally using one or two families. Inspect section overrides as
  well as inherited defaults; do not invent font tokens or assume a named font
  is installed.
- Put section-local spacing and body line height in `sections[n].style`, not
  in top-level `customizations`. This example encodes the baseline set by the
  main skill; it adds no separate default:

  ```json
  {
    "style": {
      "subsection": { "field_gap": "snug", "entry_gap": "balanced" },
      "typography": { "body": { "line_height": "normal" } }
    }
  }
  ```

- Use selective emphasis for the name, titles, and organizations through
  supported field styles and rich-text runs. Avoid bolding whole paragraphs or
  emphasizing so much that hierarchy disappears.
- Check contrast and comfortable reading size for all text, including dates
  and links. An acceptable average can hide a tiny field; avoid `xs` for
  sustained reading. Keep the contact-row text styles consistent. A
  section-wide profile body override may also affect the summary and leave the
  contact row wrapping, so inspect the rendered result and preserve the
  name/title hierarchy.
- Prefer left alignment for prose. Profile alignment is controlled through
  `style.subsection.text_align` and applies to the section, not just the
  summary. Centered identity and contact details can remain clear; avoid
  justification by default.
- Keep entries consistent and reading order clear. Do not place essential
  information in images or interleave unrelated text. Decorative icons are
  not automatically a parsing failure; use the actual PDF and scanner
  evidence.
- Aim for comfortable page-edge whitespace. Margins of 0.5–1 inch are a useful
  starting preference when configurable, not a universal ATS threshold.
  Consult capabilities before changing margins or paper size. If page setup is
  template-owned, keep supported settings and do not claim unavailable
  adjustments.

## Inspecting the export

- Inspect the actual PDF rather than inferring its appearance from candidate
  JSON or editor settings. Check page breaks, reading order, contact and link
  visibility, date association, text size, wrapping, clipping, and whitespace.
  Review the contact row at normal reading size; prefer a readable single line
  when supported styling allows it, and keep a clean wrapped row when it does
  not.
- Follow the user's page preference and the main skill's content and spacing
  decisions. Use A4 or Letter when supported and appropriate. Aergia exports
  PDF; do not claim another file type or describe PDF as universally preferred
  by every ATS. Follow an explicit employer format requirement where possible
  and disclose an incompatibility.
- In a completion note, report only export details verified from the actual
  artifact, such as its page count. If the editor view and exported PDF differ,
  describe the unresolved discrepancy accurately.
- Preserve meaningful punctuation, accents, and skill names such as C++.
  Repair observed missing or corrupt glyphs rather than stripping special
  characters because of a generic checklist.
