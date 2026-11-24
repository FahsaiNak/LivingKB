# Common

Code shared by retrieval, screening and action, so every stage applies the same
configuration, workspace layout, handoff and interpretation rules. None of these
modules calls a model. The KB data and its own maintenance script stay in
[KB/opkc](../../KB/opkc/README.md).

| Module | Role | Used by |
| --- | --- | --- |
| [runtime.py](runtime.py) | Load and validate [config.json](../../config.json) against [the workflow-config schema](../schemas/workflow_config.schema.json); resolve repository-relative paths | All agents and scripts |
| [desk_layout.py](desk_layout.py) | Workspace path rules: paper IDs, inbox, uploads and run folders | All agents and scripts |
| [handoff.py](handoff.py) | Hash-verified paper text and selected source evidence passed from screening to action | Screening, action |
| [interpretation.py](interpretation.py) | Source/cohort interpretation contract and extraction-readiness checks; screening's `ready` applies the same evidence rules action validates against | Screening, action |
| [mappings.py](mappings.py) | Stable identity of a source interpretation; URLs and machine paths are provenance only | Screening, action |
| [pathogens.py](pathogens.py) | Pathogen reference ([KB/opkc/pathogens.json](../../KB/opkc/pathogens.json)): genome, reservoir, vectors, hosts, specimens, subtypes. Context for model prompts and code rules (RNA → qPCR is RT-qPCR; unexpected host → warning); never evidence for a paper's values | Screening, action |
| [vocabulary.py](vocabulary.py) | KB field vocabulary from the schema's `semantic_aliases`: canonical values and the quote term that states a value | Screening, action |
| [tables.py](tables.py) | Source-table readers shared by screening previews and action extraction (R `.rds` data frames) | Screening, action |

Import them from the repository root, which every entry point puts on `sys.path`:

```python
from agents.common import runtime, desk_layout
from agents.common.interpretation import assess
```

## Tests

From the repository root:

```sh
python -m pytest agents/common
```
