# Evaluation

Scripts that read a finished workflow run and score it. They only read the run, and write their
reports to `eval/runs/`. The answer key is what OPKC published (a clone of
[OPKC](https://github.com/OpenPKCommons/OPKC)): the curators' labels in `literature/main_lit_list.md`,
the data sources named in `code/ingest_studies/studies/*.py`, and the curated rows in
`output/combined_cleaned_data_published.csv`.

| Script | What it does |
| --- | --- |
| [scripts/score_screening.py](scripts/score_screening.py) | Screening labels against the OPKC curators' labels (strict and coarse agreement, confusion table), and each data pointer the agent verified against the curator's data source |
| [scripts/attribute_failures.py](scripts/attribute_failures.py) | Traces each label that disagrees with the curators to the step that caused it (acquisition, tool_error, retrieval, handoff, truncated, reasoning, grounding, decision, ...) |
| [scripts/trajectory_audit.py](scripts/trajectory_audit.py) | How the screening agents used tools in their ReAct loops: errors, repeats, repeats answered from working memory, blocked repeats, why each loop stopped, whether each call was cited as evidence. Needs no answer key |
| [scripts/compare_opkc.py](scripts/compare_opkc.py) | The action stage's proposed rows against OPKC's curated rows: rows and individuals, constant fields (normalized through the KB vocabulary), and BiomarkerQuantity agreement on (IndivID, TimeDays) |

```sh
python -B eval/scripts/score_screening.py desk/runs/<run_name>/opkc_* [--opkc /path/to/OPKC]
python -B eval/scripts/attribute_failures.py desk/runs/<run_name> [--opkc /path/to/OPKC]
python -B eval/scripts/trajectory_audit.py desk/runs/<run_name>
python eval/scripts/compare_opkc.py desk/runs/<run_name> [--opkc /path/to/OPKC/output/combined_cleaned_data_published.csv]
```

Reports go to `eval/runs/<run name>_screening/` (screening scripts) and `eval/runs/<run name>/`
(`compare_opkc.py`).

Tests (from the repository root): `python -m pytest eval/scripts/tests`
