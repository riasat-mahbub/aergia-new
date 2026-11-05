# Scanner interpretation and application-list repair

The application list previously discarded scanner metadata while the frontend
treated list rows as full applications. A detail fetch could make a score appear;
the next list refresh removed it again. List responses now carry a compact
semantic summary and the same freshness calculation as detail responses. Full
scanner evidence remains on the detail endpoint. Job-fit search operators also
compare user percentages with the scanner's 0–1 scores correctly.

A completed scan with insufficient evaluable requirements is distinct from an
application never scanned. Badges and analysis views explain whether requirement
classification or matching prevented a score. The 70% evaluability gate and the
score formula are unchanged; scanner uncertainty is not candidate absence.

## Interpretation changes

- Recognize ordinary posting headings, including Job Requirements, Job
  Responsibilities, Job Benefits, Job Duties in Brief, and In this role, you will.
- Keep blank paragraphs separate and avoid splitting sentences at Jr. or Sr.
- Preserve full expectation scope instead of clipping a character window that
  could drop the support qualifier from support documentation.
- Treat asset-management duties as required; contextual phrases such as
  "is an asset" still indicate preferences.
- Evaluate generic degree labels using their typed degree constraints. Credential
  labels such as "Undergraduate degree or equivalent" do not become study fields.
  High-school credentials rank below college diplomas.
- Recognize common communication descriptors and demonstrated teamwork without
  letting a weaker literal alias suppress stronger activity evidence.
- Keep research documentation partial for support-documentation requirements;
  direct support documentation can satisfy the requirement. Future and negated
  activities remain unsupported with their evidence provenance retained.
- Do not count all software tenure toward unspecified "similar role" years.
- Recognize the concrete action verbs used in the affected CV and permit a
  compact printed URL to omit its target's trailing slash. Actual PDF link
  destinations remain unchanged.

Extractor v14, matcher v6, quality v3, and PDF analysis v4 invalidate old derived
reports. There are no database migrations or changes to CV content, profile
facts, Library history, document rendering, or tailoring capability behavior.

## Verification

Regressions cover typed and untyped credential extraction, degree level and
field conflicts, positive and future/negated activity, transferable versus direct
documentation, compact versus generic/wrong-profile link labels, list/detail
score equality, insufficient-versus-never-scanned states, stale summaries, and
percentage filtering including zero scores.

Full backend suite: 1,128 passed and one skipped. Focused scanner tests: 99
passed. Frontend scanner tests, type checking, lint,
architecture fixtures/checks, generated-schema check, tailoring helper tests,
and the release smoke gate passed. The existing RichTextToolbar hook-dependency
lint warning remains unrelated to this change.

The final isolated addition of the unhyphenated coauthor action verb was checked
with 46 presentation, support-regression and independent-analysis tests passing.

Real-model/PDF dry runs on the saved support and software applications recovered
previously unclassified requirements. Bond became scorable. Other postings still
contain opaque responsibilities that the local deterministic matcher cannot
assess reliably; their headline score remains withheld when coverage is below
the unchanged threshold. Those clauses remain visible as unevaluable.

## Saved-result refresh

The existing backfill command refreshed all 56 eligible applications with zero
failures. Two applications could not be scanned because no usable CV was linked.
The refreshed set has 36 numeric scores and 20 deliberately withheld scores.

A read-only check compared every actual list DTO with its detail response:
56 current reports, two never-scanned applications, and identical summaries and
freshness states throughout. Before/after hashes confirmed unchanged application
inputs, all 166 CVs, 21 Library entries, 98 frozen tailoring-session records, and
profile data. Only derived scanner reports and their update metadata changed.

A private reversible snapshot of the original scanner fields was retained in
`/tmp/aergia-scanner-rollout/`. No credentials or tailoring capabilities were
copied into the snapshot or repository. A final isolated coauthor-verb check
required no additional saved-report changes.
