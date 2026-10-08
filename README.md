# LivingKB

A framework for keeping a curated knowledge base **correct over time**, not just correct on the day it was built. Agents monitor the evidence, evaluate new and changed sources against what the knowledge base already holds, and propose changes. People make the final calls.

> **Status: early.** The architecture and handoff conventions below are agreed design. A prototype of the screening agents exists; the other agents are not implemented yet.

## The problem

Most curation pipelines are one-way and one-shot: a source comes in, becomes structured records, gets published, and is never looked at again. But data that was correct when ingested can become wrong without anyone touching it:

- **Sources are superseded.** A preprint becomes a paper; v1 becomes v2 with revised numbers.
- **Sources are corrected or withdrawn.** Errata and retractions appear, and nothing is watching.
- **Upstream data mutates.** Records derived from live repositories or hosted datasets drift silently.
- **The schema deepens.** New fields apply only to new records, so the corpus becomes stratified by ingestion date.
- **State drifts.** Duplicate and contradictory entries accumulate.

None of these are fixed by better ingestion. They need a maintenance cycle with people in it.

## The workflow

```mermaid
flowchart LR
    M["Monitor"] --> R["Retrieval"]
    R --> S["Screening"]
    S --> A["Action<br/>recruit / revise / retire"]
    A --> H{"Human expert"}
    H -- approved --> P[("Published KB")]
    P --> M
    S -. escalated questions .-> H
    H -. decisions as feedback .-> S
    H -. decisions as feedback .-> A
```

| Agent | Triggered by | Takes | Produces |
| --- | --- | --- | --- |
| **Monitor** | Schedule, citation thresholds, upstream changes, or a person | The KB and its watch list | Candidate sources and change events |
| **Retrieval** | A candidate or change event | Identifiers and links | A processed source: full text plus metadata and provenance |
| **Screening** | A processed source | The source and a read-only index of the KB | A screening record: evidence-backed facts, an admission label, and the source's relation to existing records |
| **Action** | A screening record | The record and the affected KB entries | A proposed change (recruit, revise or retire) with a diff, a reason and evidence |
| **Human expert** | Escalated questions and proposed changes | The question or proposal, with its evidence | A decision, logged as feedback |
| **Release** | Approved changes | The approved diffs | A versioned, citable dataset with a changelog |

The same agents serve four maintenance loops: **Grow** (new sources), **Refresh** (changed sources are re-screened), **Deepen** (old sources are revisited when the schema gains a field), and **Verify** (corpus-wide audits for drift, duplicates and gaps).

## Handoff conventions

Every agent hands off a plain file that matches a published JSON Schema, so no agent depends on another's framework or model. Each side validates before sending.

All outputs share one envelope:

| Field | Purpose |
| --- | --- |
| `schema_version`, `id`, `created_at` | Identity of the item |
| `produced_by` | Agent, prompt and rule versions, models used: what makes two outputs comparable |
| `subject` | The source or KB record the item is about, with a content hash of what was read |
| `payload` | The stage-specific result (facts and label, proposed change, ...) |
| `evidence` | For every claim: an exact quote from the source or the id of a logged tool call |
| `confidence` | A score and the signals behind it |
| `review` | Whether a person must look, the one question to answer, and the decision once given |
| `trace` | The steps taken: the audit trail, not an input for decisions |

Stage-specific contracts (for example the processed-source format and the screening record) are defined per stage and versioned independently.

## Design principles

1. **No evidence, no claim.** Every claim cites an exact quote or a logged tool call, and deterministic checks verify it before anything moves on.
2. **Code owns the workflow; models make narrow decisions.** Routing, verification and labelling rules are deterministic and auditable. Models gather facts and argue about them.
3. **Surface judgment, don't hide it.** Agents do the mechanical work and turn uncertain calls into one specific, reviewable question with its evidence attached.
4. **Changing published data is a higher bar than adding new data.** Every change needs a reason, a diff, a changelog entry and human approval.
5. **People's decisions improve the agents.** Accepted and corrected decisions are kept as feedback, so the same mistake is not made twice.

## Human gates

These cannot be automated:

- Approving a change to already-published data
- Approving a merge or exclusion of duplicate entries
- Approving a retraction or removal
- Approving a release

## Open decisions

- [ ] Assign an owner to each agent
- [ ] Choose the delivery mechanism between agents: a shared folder of files, a table, or a queue
- [ ] Agree the stage-specific contracts and where their schemas live
- [ ] Decide where escalated questions appear and who answers them
- [ ] Define the release cadence and versioning scheme

## Status

| Component | State |
| --- | --- |
| Architecture and handoff conventions | Agreed draft |
| Screening | Runnable LangGraph demo: local models, synthetic papers, tests, shared screening-status index |
| Monitor, Retrieval, Action, Release | Not started |

## Run the screening demo

See [screening/README.md](screening/README.md) for the workflow, schemas, local model setup, and limitations.

```sh
cd screening
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run_demo.py --mode mock --verbose
python -m pytest -q
```

Records are saved under `screening/outputs/`; the shared status index is `screening/outputs/paper_status_index.json`. The demo uses a stage-specific record schema; the common envelope above remains an architecture proposal.

## First use case

LivingKB is being designed against the [Open Pathogen Kinetics Commons](https://openpkcommons.org) (OPKC), a harmonized database of individual-level within-host pathogen kinetics pooled from published studies. OPKC exhibits every failure mode above. The framework is meant to be domain-agnostic: admission criteria, labels and record schemas are configuration, and OPKC is the first instantiation.

## License

MIT. See [LICENSE](LICENSE).
