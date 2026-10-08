# LivingKB

A framework for keeping a curated knowledge base **correct over time**, not just correct on the day it was built.

> **Status: early.** This repository currently contains design work only — no implementation yet. The roadmap below is a plan, not a feature list.

## The problem

Most curation pipelines are one-way and one-shot: a source comes in, becomes structured records, gets published, and is never looked at again. "Done" is a terminal state.

But data that was correct when ingested can become wrong without anyone touching it:

- **Upstream sources mutate.** Records derived from live repositories, APIs, or hosted datasets drift silently.
- **Sources are superseded.** A preprint becomes a published paper; a draft becomes a standard; v1 becomes v2 with revised numbers.
- **Sources are corrected or withdrawn.** Errata and retractions are issued, and nothing is watching for them.
- **The schema deepens.** New fields apply only to new records, so the corpus becomes stratified by ingestion date and a null stops meaning anything specific.
- **State drifts.** Duplicate and contradictory entries accumulate when curation state lives in hand-edited files.

None of these are fixed by better ingestion. They need a maintenance cycle.

## The approach

LivingKB reframes a single ingestion pipeline as **four loops** running against a published dataset:

| Loop | Does what | Effect on the dataset |
|---|---|---|
| **Grow** | Ingests new sources | Adds records |
| **Refresh** | Watches ingested sources for change | Corrects records |
| **Deepen** | Revisits old sources when the schema gains a field | Adds columns |
| **Verify** | Audits the whole corpus for drift, duplication, and gaps | Flags records |

Plus a **Release** step that cuts a pinned, citable version — so downstream users can say *which* version of the data they used, and get it back.

Two principles govern the design:

1. **Agents do the mechanical work and surface judgment as explicit, reviewable decisions.** Curation is usually a judgment problem wearing a data-transformation costume. The goal is to concentrate expert attention on the calls that need it, not to hide them.
2. **Changing published data is a higher bar than adding new data.** Someone may already have used the old values. Every change needs a reason, a diff, and a changelog entry.

A living knowledge base is therefore a *commitment to ongoing human review*, not a way to avoid it. What automation buys is that each review arrives pre-assembled — a specific diff, with evidence, with a recommendation.

## Roadmap

**Foundations** — required before any maintenance agent is useful:

- [ ] **Provenance records** — source URL, retrieval timestamp, content hash, and upstream ref per raw file. Without a content hash there is no way to detect that a source changed.
- [ ] **Versioned schema with migrations** — so a schema change doesn't silently invalidate every prior ingest.
- [ ] **Versioned, citable releases** — version number, changelog, frozen artifact, and ideally a minted DOI per release.
- [ ] **A real state store** — one row per source that accumulates history, with human-readable tracking files rendered from it rather than hand-edited.

**Agents** — ordered roughly by when they pay off:

- [ ] **Steward** (Verify) — scheduled corpus-wide health report: staleness, coverage, missingness, validation sweep, queue health. Fully autonomous; it only reports.
- [ ] **Watcher** (Refresh) — re-fetches sources, compares hashes, checks for errata, retractions, and preprint→published transitions. Detects alone; never republishes alone.
- [ ] **Intake** — runs the same checks on outside contributions and opens a reviewed PR. The main lever for scaling with community rather than team effort.
- [ ] **Backfill** (Deepen) — identifies which already-ingested sources have data for a newly added field, and queues them for re-opening.
- [ ] **Linkage** (Verify) — detects when two sources describe the same underlying entity or cohort, so it isn't counted twice. Proposes only.
- [ ] **Follow-up** — tracks outstanding data requests and drafts reminders. Drafts only; a human sends every message.
- [ ] **Release** — assembles the version, changelog, data dictionary, and correction notices.

**Human gates** — points that cannot be automated:

- Approving a change to already-published data
- Approving a merge or exclusion of duplicate entities
- Approving a retraction or removal
- Approving a release

## First use case

LivingKB is being designed against the [Open Pathogen Kinetics Commons](https://openpkcommons.org) (OPKC), a harmonized database of individual-level within-host pathogen kinetics pooled from published studies. OPKC exercises every decay mode above — sources read from live GitHub repositories, preprints awaiting publication, a standing backlog of deferred fields, and duplicate entries in its tracking file.

The framework is intended to be domain-agnostic; OPKC is the driving case, not the only target.

## License

MIT — see [LICENSE](LICENSE).
