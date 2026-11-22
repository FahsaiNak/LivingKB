# How to run maintenance agent

(change to maintainenance directory)  
### Install requirements:
* (latest testing) 
`python -m pip install -r requirements-dev.txt`

---
### Empty-KB run and how to reset it
Start from a knowledge base with the OPKC columns and **no rows**, feed in the real screened papers, and let the
agent build the KB up. The screening folder is never written to, so you can run it again and again.

**Run it**
```sh
# 1. see what would run (no model, writes nothing)
python run_demo_empty.py --check

# 2. whole flow, scripted model, no API key; auto-approves every change whose checks pass
python run_demo_empty.py --mode mock --approve auto

# 3. run again against the KB the first run built (second run = the full agent)
python run_demo_empty.py --mode mock --approve auto --continue
```
Everything lands in `data/demo_empty/`: the KB at `kb/opkc.csv`, the audit log at `audit.jsonl`, a per-run summary
under `runs/`, and KB backups under `backups/`. Leave off `--approve auto` to be asked about each paper; swap
`--mode mock` for `--provider openai|anthropic|ollama` to use a real model (see "Running with a real model" below).

**Reset it**
```sh
# start over from an empty KB; the current KB is MOVED to data/demo_empty/archive/<timestamp>/, never deleted
python run_demo_empty.py --fresh --mode mock --approve auto

# or wipe the whole demo (KB, audit log, runs, backups) and start clean
rm -rf data/demo_empty
```
`--fresh` keeps the audit log (the reset is recorded as a `kb_reset_archived_to` entry) and archives the old KB, so the
history is intact. Deleting `data/demo_empty/` throws that history away. Either way the screening folder is untouched.

---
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

---
### Demo: build a KB from empty, from the real screened papers (with a full audit trail)
`run_demo_empty.py` starts from an empty OPKC KB, intakes the READY papers in
`../screening/outputs/desk/opkc_v3`, lets the agent propose, and **a person approves or rejects each change**.
Approved changes are written to the demo KB at `data/demo_empty/kb/opkc.csv`. The screening folder is never written
to (no status write-back), so every paper stays READY and the same folder can be run again.

* `python run_demo_empty.py --check` (*what would run; writes nothing*)
* `python run_demo_empty.py --mode mock --approve auto` (*whole flow, scripted model, no key; auto = a recorded POLICY, not a person*)
* `python run_demo_empty.py --provider openai` (*run 1, real model: you are asked about each paper*)
* `python run_demo_empty.py --provider openai --continue` (*run 2: the same papers against the KB run 1 built; uses the full agent with all KB tools*)
* `python run_demo_empty.py --scenario --approve auto` (*scripted story, run 1: recruit 3 new papers into the empty KB*)
* `python run_demo_empty.py --scenario --approve auto --continue` (*run 2: one paper already in the KB -> no_action/no duplicate, plus one new paper -> recruit*)
* `python run_demo_empty.py --fresh ...` (*start over; the old KB is moved to `data/demo_empty/archive/`, never deleted*)
* `python run_demo_empty.py --verify-audit` (*re-computes the audit hash chain*)

**Running with a real model.** Drop `--mode mock` and name a provider; the agent then reads the schema and screening output, calls the KB tools, and writes the proposal itself (you still approve each paper unless you pass `--approve auto`). A key or a reachable Ollama is checked before anything runs, so a missing key is a one-line message, not a traceback.
* `OPENAI_API_KEY=sk-... python run_demo_empty.py --provider openai --paper 10.1126/science.abi5273` (*one paper, hosted model*)
* `ANTHROPIC_API_KEY=sk-ant-... python run_demo_empty.py --provider anthropic` (*all READY papers*)
* `ollama serve &` then `ollama pull qwen3:4b` then `python run_demo_empty.py --provider ollama` (*local, no key, no cost*)
`--continue` gives the model the same second run (existing + new papers) as the scripted scenario. `--scenario` is scripted only (it needs fixed paper choices), so it ignores the provider and runs the mock model.

**Audit trail** (`data/demo_empty/audit.jsonl`, one JSON object per line, hash-chained so an edited, removed or reordered
line is detected): run start (command, user, git commit, model, KB and schema hashes, the papers), per paper the intake
(record file hash), every graph step and routing decision, every model prompt and response, every tool call and result,
the proposal and the check results, the planned rows, the human decision (who, what, why), every KB write (rows added,
file hashes before and after, backup path) and the end of the run (including that the screening folder is unchanged).
A failed log write stops the run. The graph's checkpoint database and the log's own file I/O are not recorded.

**Where rows come from.** `database.apply_proposal` still refuses recruits (a proposal holds one value per column, not rows).
`agent/recruit.py` builds rows from the screener-verified data table through the screener's column mapping (id, time,
measurement), with study-level values (pathogen, species, units, assay) from the approved proposal. It refuses, and leaves to
a curator, a paper with several data series, a paper with only figure digitizations, an id column named like a pathogen
attribute, a data file that changed since screening, or a paper already in the KB.
**The files in `opkc_v3/data/` are Git-LFS pointers until you run `git lfs pull`.** Until then rows come from the
11 or so preview rows the screener stored, marked `PARTIAL DATA` in the plan, the decision and the KB-write record.
`--no-preview` refuses those. `--data-root` points at the data if it lives elsewhere.

Files: `agent/audit.py`, `agent/recruit.py`, `run_demo_empty.py`, `tests/test_demo_empty.py`.
