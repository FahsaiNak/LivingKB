# Retrieval stage: material for the Milestone 2 write-up

Raw material for the motivating-example and solution sections: facts checked against the live
APIs on 2026-10-11, with the identifiers needed to reproduce them. Not finished prose.

## Motivating example: what goes wrong with "search, download the PDF, convert"

A naive retrieval script for OPKC: run a keyword search, take each hit's open-access PDF, convert
it to text, and hand it to screening. Real OPKC papers show five ways this breaks.

### 1. The same study under two DOIs, with no recorded link

- Preprint: 10.1101/2020.03.09.20032896, medRxiv, "First 12 patients with coronavirus disease 2019
  (COVID-19) in the United States" (Kujawski et al.). OPKC lists this preprint (label DE).
- Journal version: 10.1038/s41591-020-0877-5, Nature Medicine, "Clinical and virologic
  characteristics of the first 12 patients with coronavirus disease 2019 (COVID-19) in the
  United States".
- No source records the link: Crossref `relation` is empty, medRxiv's `published` field is "NA",
  and Europe PMC has no version link. Europe PMC lists one consortium author on the journal
  record and 174 authors on the preprint, so even an author-overlap check fails at first.
- Consequence for a naive pipeline: the journal version comes in as a "new" paper, and the KB
  keeps citing a preprint that has a peer-reviewed version (a Refresh-loop case).

### 2. The "open-access PDF" of a journal paper is really its preprint

- Journal paper: 10.1126/scitranslmed.abo5019 (Waickman et al., dengue human infection model;
  OPKC: DIGESTED).
- OpenAlex's best open-access PDF for that DOI is the bioRxiv preprint 10.1101/2022.02.10.479935.
- The text differs from the journal version: 0 of the journal abstract's sentences appear in that
  PDF verbatim.
- Consequence: screening would quote and label a different version than the one recorded in the
  KB, with no visible error.

### 3. PDF conversion breaks verbatim text, and the screener depends on it

- The screener accepts a fact only if its quote appears verbatim in paper.md (screening/core/paper.py).
- The same bioRxiv PDF, converted with pymupdf4llm, starts with line-number list items:
  `- 1 **Evolution of inflammation and immunity in a dengue virus 1 human infection model**`,
  `- 2`, `- 3` ... Every sentence is interrupted by numbers, so quotes cannot match.
- Other observed damage: running headers on every page ("bioRxiv preprint doi: ... The copyright
  holder ..."), hyphenated line breaks, lost section headings (Nature Medicine PDF: only Methods and
  back matter were detected as sections).
- XML vs PDF on the same OPKC papers: see RESULTS.md (conversion experiment).

### 4. Look-alike papers that are not versions

- Eales et al. 2025, bioRxiv 10.1101/2025.02.01.636082, "Viral kinetics of H5N1 infections in
  dairy cattle". OPKC labels it DAI: it pools data from three Nature papers
  (10.1038/s41586-024-07849-4, -08166-6, -08063-y).
- Same pathogen, same host, overlapping topic: a title/author heuristic could "link" it to them,
  but they are different studies. A wrong link would make the KB drop or merge data incorrectly.

### 5. Sources fail and lists drift

- Europe PMC returned HTTP 500 for the full-text XML of PMC12755114 (the Nature Medicine paper
  above); NCBI's copy of the same XML worked.
- OPKC's own hand-maintained list has 142 rows but 133 unique DOIs (Liu 2020, Kujawski 2020 and
  Kissler 2021 appear twice), the kind of drift the Verify loop targets.

## Solution: pseudocode

```
RetrievalAgent(goal, domain):            # the model chooses the next tool call each turn
    overview  <- kb_overview()                      # what the KB covers (pathogens, hosts, recent)
    loop until budget spent or no promising candidates:
        pick a strategy:
            search_literature(query)                 # model writes and refines queries
            citation_neighbors(kb_paper, direction)  # forward/backward chasing from KB papers
        for each candidate c (each comes with c.known from code):
            if c.known:               skip(c, already_known)
            elif clearly out of scope: skip(c, out_of_scope, reason)   # model, recall-leaning
            elif c.is_preprint:
                v <- find_other_versions(c)          # code: title similarity, shared authors
                if model judges v.journal is the same study:
                    link(c, v.journal, evidence)
                    if v.journal.known: skip(c, version_of_known); continue
                    c <- v.journal
            r <- retrieve_paper(c)                   # code: deterministic, see below
            if not r.delivered and r has another route: retry(c, other route)   # model
    return report(delivered, skipped+reasons, version links, curator questions)

retrieve_paper(doi):                     # code only; the model cannot bypass it
    refuse if doi is known or the delivery budget is used up
    for route in [PMC XML (Europe PMC, then NCBI), preprint XML, open PDF]:
        md   <- convert(route)                       # JATS -> markdown, or PDF -> cleaned markdown
        bad  <- contract_rules(md)                   # '# Title', '## Sections', availability, captions, URLs
        fid  <- share of abstract sentences found word for word in md
        bad += version_check(route)                  # e.g. "this PDF is the preprint 10.1101/..."
        if no errors: write paper.md + meta.json (+ papers.json index); return delivered
    return attempts with their issues               # the model decides what to do next
```

What is model judgment and what is code: see the table in README.md. Every model decision ends
up in the run report (skip reasons, link evidence, curator questions) and every tool call in
trace.json, so the run can be audited.
