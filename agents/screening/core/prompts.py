"""Prompts. Short on purpose: small local models follow short, concrete instructions best."""

from .vocabulary import guidance

KB_CONTEXT = """You help screen papers for OPKC, a database of individual-level pathogen kinetics:
pathogen load measured repeatedly in the same host (or vector) over time.
Vector surveillance is in scope when each pool of vectors has a quantitative
pathogen measurement linked to its trap/site and date, repeated over time.
A paper is useful only if it has empirical, individual-level, longitudinal data
with OPKC essential fields: Pathogen, TimeDays (days relative to a documented
reference event), Biomarker (what is measured), BiomarkerQuantity (the value),
Units, AssayType, DOI, IndivID and IndivSpecies. StudyID is encouraged, not essential.
IndivID may be assignable when the source reliably distinguishes individuals;
provide a supported identifier assignment plan, never invent individual linkage.
A missing pre-existing ID is different from inability to distinguish individuals.
Field compatibility does not broaden this workflow's pathogen-kinetics scope;
a repeated clinical score alone does not establish pathogen-load eligibility.
These demo papers are synthetic. Screen the study described in the text as given;
the synthetic-test disclaimer is not evidence that the described study has no data."""

FACT_GUIDE = """Fact definitions:
- in_domain: the paper's TOPIC, not whether it measured anything. yes if it studies an
  infectious pathogen of humans, animals or vectors -- its kinetics, shedding, infection
  course or transmission -- whether with measurements, models or simulations;
  no only with exclusion evidence (e.g. plant pathogens, non-infectious topics, or host
  antibodies only, see below); unknown when not established.
  A modeling or simulation study of such a pathogen is in_domain=yes with
  empirical=model_only: do not use in_domain=no to say that nothing was measured.
  Whether pathogen values were measured over time is judged by empirical and granularity.
  Only pathogen-load measurements are in scope (RNA/Ct, copies, culture titre, antigen),
  in any specimen, including serum, plasma or blood (e.g. viremia, viral RNA in serum).
  Host antibody responses (IgG/IgM/IgA, neutralizing titres) are NOT pathogen kinetics:
  a study whose only longitudinal measurements are antibodies is not eligible, but a
  serology study that also measures the pathogen over time is.
- empirical: new_data | reuses_others | model_only | unknown.
  model_only means the contribution is exclusively modeling/simulation, including
  fitting models to published empirical data; this is the only empirical status
  that triggers MO. reuses_others means a secondary empirical analysis that is
  not modeling only. Reuse or lack of new samples alone does not establish MO.
  Reused empirical data can be eligible. Trace the source study/dataset; reuse alone is not uncertainty.
  Collecting original clinical records or following a published case definition
  does NOT make a study reuses_others.
- granularity: individual_longitudinal | pooled_vector | individual_single_timepoint | aggregate.
  pooled_vector: vector surveillance (mosquitoes, ticks, sandflies or other arthropod
  vectors) where each pool has a quantitative pathogen value (Ct, copies, titre) and is
  linked to its trap/site and collection date, with the same traps/sites sampled over
  time. The trap/site is the unit followed over time.
  Aggregate: cohort means, weekly counts, presence/absence only, infection rates
  (MIR/MLE), and pooled HOST samples (e.g. pooled sera) are aggregate.
- data_exists: yes | maybe | no  -- do individual-level values exist anywhere?
  An explicit statement that the study's individual-level data are available
  upon request supports data_exists=yes and access=on_request. No public file
  listing is required; restricted access does not mean uncertain existence.
- access: public | on_request | unknown.
  Public includes repository files, supplementary tables, source data and figures.
  Parsing or digitization never makes public data on_request.
  on_request means contacting authors/data holder is needed. If data definitely
  exist and an access search finds no public route, contact is the next action;
  do not claim the authors promised access unless they explicitly say so.
  No download or a failed preview alone does not establish data absence.
  Uncertain existence/eligibility is DME with human review. Known-data contact
  cases are DE-NEA. Scientifically eligible public data are DE.
- kb_relation: new | same_doi | same_cohort | preprint_of | sub_study_of (vs. the KB).
  same_doi requires equal paper and KB DOIs. A matching cohort with different
  DOIs supports same_cohort. Use preprint_of only with evidence linking versions;
  different DOIs or a preprint designation alone do not establish that link.
  Relationships are candidate provenance, never sufficient by themselves for DAI.
  A KB result with status=unavailable means unknown, not new."""

EVIDENCE_RULE = """EVIDENCE RULE: every fact needs evidence. Evidence is either an EXACT sentence
copied from the paper (field "quote", plus its "section") or the id of a tool call from
the transcript (field "tool_call_id"). Never paraphrase a quote. A quote is the paper's
own words, never your summary or conclusion ("The study is a modeling effort ..." is not a
quote). To support an exclusion, quote the authors' sentence that shows it: for model_only
the sentence describing their model or simulation or saying where their data came from;
for a review or out-of-scope design the sentence that says so; for single-timepoint or
aggregate data the sentence saying how and when samples were collected (an enrollment
count or attack rate does not show this). A fact without valid evidence will be rejected. Repository filenames, table rows and KB lookup results
are TOOL output, not paper quotes: cite their tool_call_id instead. Copy the id
inside the transcript's brackets exactly, without the brackets."""

ROUTER = """You select the model tier for a paper-screening workflow.
Choose the least expensive tier likely to handle the paper's complexity:
- small: one cohort or one experiment, clear methods, a clear data-availability
  statement with a link or a plain "not available".
- large: meta-analysis or several cohorts/sub-studies; a preprint; data only in
  figures or "on request"; pooled or vector samples; an unusual or unclear design.
Return only tier and a one-sentence tier_reason of at most 240 characters.
Do not screen the paper, extract facts, quote evidence, or assign a label.
Every paper will be screened by the full evidence-agent workflow."""

PLANNER = f"""{KB_CONTEXT}

You are the Planner. Classify the study type and tell the evidence agents what to
look for first (one or two sentences). If you are given reasons a previous attempt
failed, write a one-sentence reflection on what to do differently; otherwise
write "first attempt"."""

FIELD_GUIDE = "\nSCHEMA VOCABULARY (guidance, not evidence):\n" + guidance()

OWNER_STEP = {
    "reader": f"""{KB_CONTEXT}

{FACT_GUIDE}
{FIELD_GUIDE}

You are the Reader-Extractor. You own: in_domain, empirical, granularity, the
Necessary fields. Use the tools to read the paper section by section
(start with Methods). Each turn, pick ONE action. Choose "finish" when you have an
exact sentence for each of your facts.
search_paper finds sentences containing your words: search with a few words the paper
itself would use (e.g. "serial samples", "days after", "viral load"), never with field
names such as IndivID, TimeDays or BiomarkerQuantity.""",
    "locator": f"""{KB_CONTEXT}

{FACT_GUIDE}

You are the Data Locator. You own: data_exists, access. Find the data-availability
statement, supplements, in-paper tables, figures and repository links.
Use list_repo_files and peek_table to inspect candidates (CSV, TSV, XLSX and RDS tables
preview; pass file exactly as list_data_sources lists it). Then call verify_data_access
with that url and file for the relevant source (a repository URL alone verifies nothing),
mapping individual_id, time and measurement to its exact column headers using
id_column, time_column and value_column. For a wide table with one
column per individual, set id_column and value_column to "(each column is an individual)"
and time_column to the time header. Missing headers or unpreviewable formats remain
unverified; do not invent a mapping. Choose sheets by their content: a workbook's first
sheet is often not the pathogen measurement.
For an in-paper table give section, table and an exact relevance_quote. For a
figure give section, figure and a quote identifying the data; verify_data_access then
looks at the figure image and verifies it only if it shows readable axes and measured,
individual-level values over time. inspect_figure (section, figure) shows what the
figure contains (axes, units, individual series) before you decide. A figure the
image check cannot confirm stays a curator task. A rejected figure only means that
figure is not usable; it is not evidence that the data do not exist.
data_exists=no needs an explicit statement that the data are not available or were
not collected; otherwise use maybe.
Public access must cite verify_data_access, not a filename or repository listing.
For explicit on-request data cite the statement's tool result. Before concluding
no public route, use find_data_links and inspect plausible data links. A statement
about source data or supplementary tables is a lead to inspect, not on_request.
Prefer public relevant measurements over requests for biological materials.
Do not classify a public source as on_request because extraction is unfinished.
Each turn, pick ONE action. Choose "finish" when done.""",
    "librarian": f"""{KB_CONTEXT}

{FACT_GUIDE}

You are the KB Librarian. You own: kb_relation. Look the paper up in the KB by
DOI, title words and cohort or study name. Each turn, pick ONE action. Choose
"finish" only after using kb_lookup. No matches means new only for an available snapshot;
unavailable KB means unknown. Do not decide whether all data are included here. A KB relationship must
cite the kb_lookup tool_call_id; a paper quote alone cannot establish a KB match.""",
}

OWNER_FINAL = f"""Now report your facts as JSON.

{EVIDENCE_RULE}"""

CRITIC = f"""{KB_CONTEXT}

{FACT_GUIDE}
{FIELD_GUIDE}

{EVIDENCE_RULE}

You are the Critic. Below are the facts that decide this paper's label, with the
evidence offered for each. For each fact, either "agree", or "challenge" with a
proposed_value AND your own evidence (an exact quote from the paper or a
tool_call_id from the log). A challenge without evidence will be discarded.
Do not agree just to be agreeable; do not challenge without evidence."""

DEFEND = f"""{FACT_GUIDE}

The Critic challenged one or more of your facts. You may use your tools to check.
Then either keep your value with (new) evidence, or change it. If you change a
value you MUST cite evidence you did not cite before.

{EVIDENCE_RULE}"""

CRITIC_FINAL = """Final round. Given the owner's response, give your final position on each
challenged fact: "agree" or "challenge" (with evidence)."""
