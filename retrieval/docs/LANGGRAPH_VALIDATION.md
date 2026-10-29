# LangGraph retrieval validation

Historical literature/model validation. For the current data-first workflow and 83-test suite,
see [OPKC_DATA_ACQUISITION.md](OPKC_DATA_ACQUISITION.md).

Validated on 2026-10-29. Branch: `feature/retrieval-langgraph`; baseline deterministic code:
`retrieval_agent` commit `9ec049b`. Python 3.13.9; dependency versions in `requirements.lock`.
The Pydantic AI package was removed from the test environment before final verification.

## Offline verification

`cd retrieval && ../.venv/bin/python -m pytest -q`: **55 passed**.

Coverage includes explicit graph nodes/transitions, serial tool batches, known-paper refusal,
survey/delivery/model budgets, malformed tool/report recovery, phantom deliveries, unavailable
repositories, all scientific abstracts and graphical captions, publisher availability metadata,
PMC supplement paths, metadata/hash/path compatibility, and the actual frozen screening loader
from `screening_agent` commit `cf071e4`.

Dataset tests cover paper-linked discovery, immutable GitHub URLs, Zenodo DOI/related/latest
links, original-byte downloads, landing-page rejection, file/count/byte limits, unsafe URLs and
redirects, exact hashes, semantic table comparisons, and reference members inside ZIPs without
extraction or execution. OPKC tests separate held-out targets/labels from agent inputs.

## Real-paper and source verification

- A three-paper conversion smoke test delivered Ke2022, Kissler2023 and Russell2024. All three
  inbox records were loaded through the screening reference loader with content hashes retained.
  This small check does not estimate coverage across all 133 papers.
- Jones2021 (`10.1126/science.abi5273`, PMC9267347) converts with **1.0 abstract fidelity** after
  fixing omission of its second scientific abstract and graphical-abstract caption.
- The paper's reference 97 links Zenodo DOI `10.5281/zenodo.4774226`. Its original v0.1 archive
  contains code/HTML, not OPKC's raw files. Following the deposit's recorded latest-version link
  leads to record `4945655`, whose metadata links GitHub tag `20210614`, pinned to commit
  `c351fcebbcca8a4171751698aa6f2113ab5e43c4`.
- Deterministic acquisition through these source links downloaded `min-3-timeseries.json` and
  `Culture_probability_data_wild_type.csv`. Both SHA-256 values match OPKC's original files
  exactly. This verifies the tools/source chain; it is not a model-driven discovery score.
- The frozen acquisition manifest marks Jones as verified. Alahakoon remains provisional pending
  paper-to-repository provenance verification, and is excluded from validated aggregate rates.

## Model-driven checks and limitations

A live Qwen3 4B run delivered Jones's paper and produced a report, but did not inspect the data
repository. A subsequent blinded acquisition benchmark with the repository-inspection gate
found the source link, attempted to download the landing page, and exhausted report recovery:
**0/2 reference files downloaded**. The failure and partial paper delivery are retained in the
run's results/trace/usage; they are not counted as successful dataset acquisition.

A Qwen3 8B benchmark run completed in 25.74 seconds (7 model calls), found the Zenodo record and
saved its original archive. It still downloaded **0/2 reference raw files**: the archive predates
publication of the data. Its prose overstated empirical-data acquisition, prompting a deterministic
code/archive warning and a code-owned final acquisition summary. That safeguard has regression
coverage; the model benchmark above predates the warning and is not evidence that the model can
follow the later release automatically.

Model choice matters. Offline scripted models prove workflow behavior, not scientific relevance
or retrieval accuracy. Dataset download success also does not establish individual-level kinetics
eligibility. No full 133-paper conversion benchmark, repeated model comparison, or complete
rediscovery/version benchmark has been claimed for this branch.
