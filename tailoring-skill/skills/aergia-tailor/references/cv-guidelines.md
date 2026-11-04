# CV structure and presentation

Optional reference for content structure, readable formatting, and export
checks. Use it when those decisions are relevant. The main skill sets the
candidate's content-fitting priorities and compact starting layout. For
this user's tailored CVs, the selected PDF must be one page unless the user
explicitly asks for more. This scoped rule does not set a page default for other users;
apply user preferences and employer instructions within the one-page
constraint.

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
  compress distinct contributions. For projects, identify useful contributions
  from the full dossier before selecting bullets or a paragraph. Use native
  bullets for multiple useful contributions; reserve a paragraph for one
  useful supported point. Do not use a compressed overview to justify dropping
  distinct useful work. Fit useful details and relevant projects in a compact,
  readable one-page layout before increasing spacing. Try fuller useful
  material before cutting it speculatively to guarantee a short first draft.
  Revisit omitted evidence before spending remaining room on a more generous
  layout. Bullets are a
  normal, professional CV format. A request for a compact CV does not by itself
  express a preference for paragraph formatting; handle length using the main skill's
  page-balancing sequence.
- For this user's CVs, give every included project a short, factual,
  job-relevant subtitle in the supported `subtitle` field. Use established
  project facts, not a technology list by default; avoid new claims and
  duplication with the description. Place the subtitle left and project link
  right in the row below the title and date.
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

- For this user's CVs, start with supplied contact details and professional
  links. Retain website, LinkedIn and GitHub when they fit readably on one
  line in the actual PDF, even if a link has limited relevance to the role.
  If the row wraps, remove the least relevant optional links first and
  preview again. Keep the name and prioritize email and phone. Follow
  explicit user requests to add or omit a supplied contact.
- Apply location independently of contact-row width. For this user's
  Halifax-based profile, show Halifax, NS when the job explicitly lists
  Halifax, Nova Scotia and the profile confirms the candidate lives there.
  Otherwise omit location unless explicitly requested. When it is requested
  and the job explicitly lists a different location, show the real city/region
  with “Open to relocation”. Remote or unspecified locations do not establish
  a mismatch. Do not substitute the job's location or add a street address by
  default. City and region are sufficient when location is used.
- Select visibility using existing profile data fields: set optional `email`
  or `phone` to `""` to omit them, `site_url` to `""` to omit its site pair,
  and `social_links` to `[]` or the exact supplied selected links. An omitted
  key keeps its profile default, so specify intended visibility explicitly.
  Do not invent fields or contact values. Keep selected contacts on one
  readable row when possible. Compact labels and available width can help;
  remove optional links by relevance only when the PDF row wraps. Keep any
  contact-only styling readable, and allow a clean wrap for essential contacts
  instead of unreadable text.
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
  in top-level `customizations`. When supported by the session, this example
  encodes a compact starting layout for fitting content, not a fixed readability
  threshold. Inspect the PDF and adjust for actual readability; larger type
  and wider gaps use space left after useful evidence fits:

  ```json
  {
    "style": {
      "subsection": { "field_gap": "tight", "entry_gap": "snug" },
      "typography": { "body": { "font_size": "small", "line_height": "tight" } }
    }
  }
  ```

- Use selective emphasis for the name, titles, and organizations through
  supported field styles and rich-text runs. Avoid bolding whole paragraphs or
  emphasizing so much that hierarchy disappears.
- Check contrast and comfortable reading size for all text, including dates
  and links. An acceptable average can hide a tiny field; avoid `xs` for
  sustained reading. Keep the contact-row text styles consistent. A modest
  supported body-font adjustment can help retain useful content;
  inspect readability rather than reserving space for a larger default font.
  A section-wide profile body override may also affect the summary and leave the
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
- Use supported spacing and concise wording to fit useful evidence before
  cutting substantive content. Readability is the limit: keep distinct bullets,
  recognizable entry boundaries and comfortable body text. Extra whitespace
  comes after content fitting; if increasing gaps causes page two, undo those
  gaps rather than deleting useful evidence to preserve them.

## Inspecting the export

- Inspect the actual PDF rather than inferring its appearance from candidate
  JSON or editor settings. Check page breaks, reading order, contact and link
  visibility, date association, text size, wrapping, clipping, and whitespace.
  Review the contact row at normal reading size; prefer a readable single line
  when supported styling allows it, and keep a clean wrapped row when it does
  not.
- Follow the main skill's one-page requirement for this user's CVs after every
  spacing or content change, unless the user explicitly asks for more pages.
  Never select an overflow version just to enlarge type or spacing or add
  extra evidence. Use A4 or Letter when supported and appropriate. Aergia
  exports PDF; do not claim another file type or describe PDF as universally
  preferred by every ATS. Follow an explicit employer format requirement
  where possible and disclose an incompatibility.
- In a completion note, report only export details verified from the actual
  artifact, such as its page count. If the editor view and exported PDF differ,
  describe the unresolved discrepancy accurately.
- Preserve meaningful punctuation, accents, and skill names such as C++.
  Repair observed missing or corrupt glyphs rather than stripping special
  characters because of a generic checklist.
