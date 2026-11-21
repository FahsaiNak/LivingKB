# How to run maintenance agent

(change to maintainenance directory)  
### Install requirements:
* (latest testing) 
`python -m pip install -r requirements-dev.txt`

### Testing
* `python -m pytest -q`                       (*runs syntax and screening compatability testing everything*)
* `python -m pytest -q tests/test_real_kb.py` (*the real-KB data layer only*)
* `python -m pytest -q -k real` (*all real-KB tests*)
* `python -m pytest -q tests/test_real_opkc_v3.py` (*the whole agent on the real screener's opkc_v3 desk output, scripted model*)

* `python -m pytest -q tests/test_empty_kb.py` (*the empty-KB test mode, scripted model*)
The opkc_v3 tests read `../screening/outputs/desk/opkc_v3` (override with
`OPKC_V3_DIR`) and the real KB/schema; they run on private copies and skip
when any of those are missing.
---
* `python run_demo.py` --check (*preflight: files, mapping, screener output*)
* `python run_demo.py --mode mock` (*scripted model, whole flow, no model run*)
* `python run_demo.py --mode ollama --paper p1 --interactive` (*the real model - **takes a long time and very strenuous so haven't fully tested yet***)

### Run the demo against the real opkc_v3 screener output
Instead of the screener's built-in mock demo, point `--screening-dir` at an existing
screener output folder. The opkc_v3 desk run is keyed by DOI (real DE papers); `--paper`
takes a DOI key or `all`. The folder is copied first, so the real output is never modified.
* `python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --check` (*list READY papers*)
* `python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --mode mock` (*scripted recruit on every READY paper*)
* `python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --mode mock --paper 10.7554/elife.81849` (*one paper*)
* `python run_demo.py --screening-dir ../screening/outputs/desk/opkc_v3 --mode full --provider openai --interactive` (*the real model*)

---
### Empty-KB test mode (schema + screening output only)
The agent recommends an action against a KB that has the OPKC columns and **zero rows**. Its only inputs are
`schemas/opkc_schema.json` and the screening output: no KB search, no corpus lookup, and no full paper (the text
it sees is rebuilt from the quotes the screener cited). Nothing is applied, the screener folder is not written to,
and the real `data/kb/opkc.csv` is only read for its column header.

* `python run_empty_kb.py --screening-dir DIR --check` (*list READY papers, no model*)
* `python run_empty_kb.py --screening-dir DIR --mode mock` (*scripted model: wiring check only, not a recommendation*)
* `python run_empty_kb.py --screening-dir DIR --provider openai` (*the real model on every READY paper; `--paper DOI` for one*)

Output goes to `data/empty_kb_runs/<timestamp>/` (`report.md`, `report.json`, the empty `kb/opkc.csv`). For each paper the
report shows the recommended action next to the action the schema allows: a `recruit` needs every essential field to be
`present`/`derivable`/`assignable` in the record's `necessary_fields`; otherwise only `schema_gap` or `no_action` fit.
`revise` and `retire` can never pass on an empty KB. A `DAI` label is flagged, because the KB it points at has no rows.

Files: `agent/empty_kb.py` (empty KB, coverage check, prompts), `maintain_graph_empty_kb.py` (the graph, three tools),
`run_empty_kb.py` (CLI), `tests/test_empty_kb.py`.
