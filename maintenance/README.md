# How to run maintenance agent

(change to maintainenance directory)  
### Install requirements:
* (latest testing) 
`python -m pip install -r requirements-dev.txt`

### Testing
* `python -m pytest -q`                       (*runs syntax and screening compatability testing everything*)
* `python -m pytest -q tests/test_real_kb.py` (*the real-KB data layer only*)
* `python -m pytest -q -k real` (*all real-KB tests*)
---
* `python run_demo.py` --check (*preflight: files, mapping, screener output*)
* `python run_demo.py --mode mock` (*scripted model, whole flow, no model run*)
* `python run_demo.py --mode ollama --paper p1 --interactive` (*the real model - **takes a long time and very strenuous so haven't fully tested yet***)