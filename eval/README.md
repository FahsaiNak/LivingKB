# Evaluation

Scripts that score a workflow run against an answer key. They only read the run.

| Script | What it does |
| --- | --- |
| [scripts/compare_opkc.py](scripts/compare_opkc.py) | Compare a run's action proposals with OPKC's curated rows (`output/combined_cleaned_data_published.csv` from a clone of [OPKC](https://github.com/OpenPKCommons/OPKC)): rows and individuals, constant fields (normalized through the KB vocabulary), and BiomarkerQuantity agreement on (IndivID, TimeDays) |

```sh
python eval/scripts/compare_opkc.py desk/runs/<run_name> [--opkc /path/to/OPKC/output/combined_cleaned_data_published.csv]
```

Reports go to `eval/runs/<run_name>/opkc_comparison.md` and `.json`.

Tests (from the repository root): `python -m pytest eval/scripts/tests`
