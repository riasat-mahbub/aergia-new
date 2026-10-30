# Graduate-program extraction regression

`job.txt` is the public Bell 2027 Technology Services graduate posting supplied
in the reported application. It contains no candidate information. The source
has real newline characters, matching the persisted job text and offsets.

`model-spans.json` captures the pinned cached GLiNER model's 32 raw spans,
including model identity, revision and inference path. Capture ran offline;
normal tests replay the spans without loading a model or accessing a network.
Both rules-only and captured-span cases assert the same requirement semantics.

The historical result extracted 12 rows, scored zero qualification rows and
withheld job fit at 66.7% evidence coverage. Regressions cover compound
qualification headings, exclusion of program benefits, preservation of EDA,
predictive models, ETL/data models/scale, shared degree/diploma alternatives,
parenthetical examples followed by an alternative, visualization evidence,
and uncertainty without fabricated CV evidence. Synthetic CV snippets contain
no identity, contacts or private career history.
