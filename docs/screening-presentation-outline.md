# Evidence-Driven Screening for the Open Pathogen Kinetics Commons

## Empirical methodology and emerging results

**Format:** Eight slides, approximately 10 minutes.
**Progress snapshot:** November 6, 2026.
**Research question:** Can an evidence-driven agentic workflow identify usable pathogen-kinetics data while reducing the work required from human curators?

The presentation distinguishes completed screening experiments from implementation changes that still require empirical evaluation. The latest integrated-recovery implementation has passed workflow tests but has not yet been evaluated in a new OPKC screening run.

---

## Slide 1 — Problem and research questions

**Time:** 1 minute

### Main points

- Relevant data may be distributed across the article, supplementary tables, repository files and figures.
- Finding a downloadable dataset does not establish that it contains eligible individual longitudinal measurements.
- Curators need a traceable reason for inclusion, exclusion or further review.

### Research questions

1. How reliably can the workflow identify eligible, accessible data?
2. Which stages produce verification failures or unresolved decisions?
3. Does targeted evidence recovery improve correctly resolved decisions without increasing false acceptance or excessive computational cost?

### Suggested visual

A paper connected to a supplement, repository table and figure, followed by an inclusion/exclusion/review decision.

### Speaking notes

“Screening a paper requires more than recognizing its topic. We must locate the data and verify what those data actually represent. This project investigates whether an agentic workflow can make those judgments with traceable evidence and identify when human judgment is still needed.”

---

## Slide 2 — Empirical methodology: corpus

**Time:** 1 minute

### Main points

| Corpus | Purpose |
|---|---|
| 134 OPKC papers | Development benchmark containing inclusion, exclusion and uncertain reference statuses |
| 29 OPKC DE/DIGESTED papers | Focused investigation of missed eligible-data cases |
| 25 prepared papers in that subset | Papers available for the completed screening experiments |
| 4 full-text gaps | Preparation limitations tracked separately |

- Keep reference labels outside agent inputs.
- Retain the existing DIGESTED-to-DE mapping for historical comparison.
- Distinguish historical OPKC status from correctness under the current access policy.
- Treat the existing corpus as development data because it has already informed workflow changes.

### Suggested visual

A corpus funnel: **134 benchmark papers → 29 selected positive-reference papers → 25 prepared papers**. Show the four full-text gaps as a separate branch.

### Speaking notes

“The broader benchmark contains 134 papers. The focused experiments examine 29 papers that OPKC identifies as DE or DIGESTED. Twenty-five have prepared artifacts, while four still require full text. Because these papers have already informed development, I will not describe them as an untouched test set.”

---

## Slide 3 — Empirical methodology: agentic workflow

**Time:** 1 minute 30 seconds

### Main points

**Prepare paper → Plan → Gather evidence → Inspect sources → Verify → Critic review → Finalize or recover**

| Component | Responsibility |
|---|---|
| Reader | Establish scientific eligibility and required information |
| Data Locator | Find supplements, repositories, files and access routes |
| KB Librarian | Assess duplication when an existing KB is supplied |
| Critic | Challenge insufficient evidence for deciding facts |
| Deterministic verifier | Check evidence references and apply decision rules |

The recent recovery integration follows:

**Specific gap → targeted owner/tool action → verification → fresh Critic review**

- Recovery shares the existing two-replan budget.
- Creation mode skips KB duplicate checking and cannot produce DAI.
- Agents establish facts; rules derive the decision.

### Suggested visual

A simplified workflow diagram with one recovery arrow. Avoid displaying every implementation node.

### Speaking notes

“The roles divide the evidence-gathering work. The Reader examines eligibility, the Locator finds and inspects candidate data, and the Critic challenges insufficient support. A deterministic verifier checks the evidence and derives the decision. Recovery is part of this existing loop, rather than another agent repeating the same work.”

---

## Slide 4 — Empirical methodology: experimental procedure and evaluation

**Time:** 1 minute 30 seconds

### Procedure

1. Freeze paper artifacts, configuration and code version.
2. Run screening without reference labels or fabricated curator answers.
3. Save decisions, source evidence, tool traces, failures and computational costs.
4. Compare outcomes with OPKC references after screening.
5. Independently adjudicate important disagreements against the actual sources.

### Evaluation dimensions

| Dimension | Measurements |
|---|---|
| Decision quality | DE precision/recall, incorrect exclusions and unresolved decisions |
| Evidence quality | Correct source, worksheet, columns, units and individual/time linkage |
| Workflow reliability | Preparation coverage and screening failures |
| Automation and cost | Correct finalized decisions, pending work, model calls, tokens and runtime |

- Report schema validity, scientific correctness and reference-label agreement separately.
- Keep unresolved decisions and preparation failures visible in the denominators.
- Planned comparison: baseline versus integrated recovery on identical prepared artifacts, with fixed models and budgets.

### Speaking notes

“A record can be valid JSON and still contain a scientifically incorrect interpretation. Evaluation therefore examines both decisions and the evidence supporting them. The next controlled comparison will use identical prepared artifacts to isolate the contribution of integrated recovery.”

---

## Slide 5 — Current results: reliable execution, incomplete decisions

**Time:** 1 minute 30 seconds

### Completed results

| Outcome | Papers |
|---|---:|
| DE | 2 |
| DE-NEA | 1 |
| NA | 7 |
| Pending decision | 15 |
| Awaiting full text | 4 |
| **Selected cohort** | **29** |

### Interpretation

- The 25 records combine two preserved pilot records with a separate remaining-23 run.
- The remaining-23 run completed with zero screening failures.
- The table reports model outcomes, not curator-adjudicated accuracy.
- These experiments preceded the latest integrated-recovery evaluation.

**Main finding:** Successful execution does not guarantee a supported scientific decision.

### Suggested visual

A stacked bar of all 29 selected papers, with pending decisions and full-text gaps visibly separate from assigned labels.

### Speaking notes

“The workflow now completes the prepared-paper screening jobs reliably. However, many decisions remain unresolved. This is an important distinction between operational reliability and scientific decision quality. The seven NA outcomes also require careful adjudication because these papers came from the OPKC positive-reference subset.”

---

## Slide 6 — Unexpected findings and informative cases

**Time:** 1 minute 30 seconds

### Observation 1: Removing the KB dependency did not eliminate uncertainty

Creation mode deliberately skips duplicate checking, yet field-verification and scientific-evidence gaps remain.

### Observation 2: Structural validity can be misleading

A table can appear to contain an identifier, time and measurement while actually representing study names, clinical scores, calibration data or modeled values.

### Observation 3: Successful pilots did not generalize automatically

Hakki and Savela reached DE in the two-paper pilot. The remaining-23 run produced no additional DE decisions. These are informative engineering cases, not statistically established outliers or a controlled comparison.

### Sources of unresolved decisions

- Required-field evidence gaps.
- Unsupported deciding facts.
- Caption-only figure verification.
- Reader/Critic disagreement.

**Lesson:** Source-level evidence matters more than the presence of a downloadable file.

### Suggested visual

Contrast a correctly linked individual time-series table with a table whose apparent identifier is actually a study name.

### Speaking notes

“One unexpected result was that making KB checks optional did not remove most uncertainty. A second lesson was that a structurally plausible table can contain the wrong type of measurement or linkage. The successful pilots show that the workflow can establish usable evidence, but they do not establish general performance across papers.”

---

## Slide 7 — Current progress and emerging results

**Time:** 1 minute

| Implemented and tested | Still awaiting empirical evaluation |
|---|---|
| Evidence-ID selection with original source references attached | Improvement in OPKC decision accuracy |
| Separate technical-recovery and human-review routing | Actual reduction in curator workload |
| Recovery integrated with existing evidence owners | Benefit and cost of recovery on real papers |
| Shared budgets and stopping without new tool content | Remaining figure-inspection cases |

### Emerging routing result

A routing-only replay identifies **10 of the 15 pending papers as recovery candidates**, with **5 retaining human-review routing**.

This classifies unfinished work. It does not mean ten papers were resolved, and it is not a new screening run.

### Optional demonstration

Use 30–45 seconds of this slide to show a saved trace:

**Named gap → targeted tool action → retrieved evidence → verifier result → fresh Critic review**

Label a synthetic demonstration explicitly. Avoid waiting for live model inference during the presentation.

### Speaking notes

“The implementation can now distinguish a technical verification gap from a case routed for human judgment. Recovery also uses the existing Critic/verifier loop. These mechanisms have passed workflow tests, but their effect on real-paper screening decisions remains to be measured.”

---

## Slide 8 — What we learned and next experiments

**Time:** 1 minute

### Lessons learned

- Separate scientific eligibility, field compatibility, data access and KB coverage.
- Preserve unsupported decisions as explicitly pending.
- Evaluate recovery by correctly resolved cases, rather than extra attempts or fewer review flags.

### Incoming results

1. Paired baseline-versus-recovery outcomes on the same prepared papers.
2. Evidence-level adjudication of apparent disagreements.
3. A confusion matrix and unresolved-case breakdown across the broader corpus.
4. Recovery success and additional computational cost.
5. Evaluation on new, unseen papers, grouped by study/cohort to limit leakage.

### Closing sentence

“The workflow now makes its evidence gaps explicit and can attempt targeted repairs. The next experiment will determine whether those repairs improve scientific decisions.”

---

## Presenter checklist

- Keep the total talk to approximately 10 minutes.
- Explain DE, DE-NEA and pending decisions before showing the results table.
- State that the 25 records combine two runs.
- Do not present the 29-paper positive-reference subset as the full 134-paper benchmark.
- Do not call pending decisions DME in the results slide; legacy/internal DME values are not finalized scientific decisions.
- Do not equate model-finalized decisions with curator-adjudicated correctness.
- Do not present the routing replay or synthetic recovery tests as measured accuracy improvements.
- If using a demo, prepare a saved trace or recording and state whether it is synthetic or from a real paper.

## Supporting material

- [Current screening-agent workflow](/Users/fana6609/Cowork/agentic-workflow/LivingKB-langchain/docs/screening-agent-workflow.md)
- [Integrated-recovery validation](/Users/fana6609/Cowork/agentic-workflow/LivingKB-langchain/docs/validation/2026-11-06-integrated-recovery.md)
- [Creation-mode pilot validation](/Users/fana6609/Cowork/agentic-workflow/LivingKB-langchain/docs/validation/2026-11-05-creation-provenance-fix.md)
- [Recovery-routing analysis](/Users/fana6609/Cowork/agentic-workflow/LivingKB-langchain/docs/validation/2026-11-05-verification-recovery.md)
