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