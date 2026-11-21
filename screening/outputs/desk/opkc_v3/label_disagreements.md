# Label disagreements: opkc_v3

18 of 33 finalized papers have a final label that differs from the OPKC human label (human DIGESTED counts as DE). Generated 2026-11-16 17:51 UTC.

> For each paper, tick one decision box and explain in the comment, ideally with a quote, figure or table.
> "The screening rules need changing" flags a scope or rule question rather than a one-off error.

## Summary

| Human | Agent final | Papers |
|---|---|---|
| `DME` | `NA` | 7 |
| `DE-NEA` | `DE` | 2 |
| `MO` | `NA` | 2 |
| `DAI` | `DE` | 2 |
| `DE` | `NA` | 1 |
| `DE` | `MO` | 1 |
| `DE-NEA` | `NA` | 1 |
| `IDED` | `NA` | 1 |
| `IDED` | `MO` | 1 |

## Contents

- [023 · Guo 2020](#023--guo-2020): human `DE` → agent `NA`
- [028 · Li et al 2025](#028--li-et-al-2025): human `DE` → agent `MO`
- [032 · Cevik et al 2020](#032--cevik-et-al-2020): human `DE-NEA` → agent `NA`
- [035 · He et al 2020](#035--he-et-al-2020): human `DE-NEA` → agent `DE`
- [036 · Killingley et al 2022](#036--killingley-et-al-2022): human `DE-NEA` → agent `DE`
- [105 · Cao et al 2017](#105--cao-et-al-2017): human `MO` → agent `NA`
- [110 · Vineetha Warriyar et al 2020](#110--vineetha-warriyar-et-al-2020): human `MO` → agent `NA`
- [127 · Eales et al 2025](#127--eales-et-al-2025): human `DAI` → agent `DE`
- [130 · Hay Kissler 2022 eLife SC2 kinetics](#130--hay-kissler-2022-elife-sc2-kinetics): human `DAI` → agent `DE`
- [046 · Chong et al 2025](#046--chong-et-al-2025): human `DME` → agent `NA`
- [057 · Bullad et al 2020](#057--bullad-et-al-2020): human `DME` → agent `NA`
- [066 · Fielding et al 2014](#066--fielding-et-al-2014): human `DME` → agent `NA`
- [067 · Donnelly et al 2011](#067--donnelly-et-al-2011): human `DME` → agent `NA`
- [069 · Kirby et al 2022](#069--kirby-et-al-2022): human `DME` → agent `NA`
- [076 · Miller et al 2010](#076--miller-et-al-2010): human `DME` → agent `NA`
- [078 · Riley et al 2003](#078--riley-et-al-2003): human `DME` → agent `NA`
- [086 · Galmiche et al 2023](#086--galmiche-et-al-2023): human `IDED` → agent `NA`
- [089 · Dayananda et al 2022](#089--dayananda-et-al-2022): human `IDED` → agent `MO`

---

## 023 · Guo 2020

*Profiling Early Humoral Response to Diagnose Novel Coronavirus Disease (COVID-19)*

[10.1093/cid/ciaa310](https://doi.org/10.1093/cid/ciaa310) · entry `023.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DE` | data extractable: eligible data publicly accessible |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1: not in domain · Critic agreed: yes · replans: 1

**Why the agent decided this** (deciding facts and their evidence)

- **in domain = no** (reader)
  - "### Expression and Purification of SARS-CoV-2 Nucleocapsid Proteins The full-length nucleocapsid (N) genes of SARS-CoV-2 were amplified from a bronchoalveolar lavage fluid (BALF) specimen of a patient infected with SARS-CoV-2 and cloned into prokaryotic expression vector pET30a (+) (Novagen, San Di…" — *Methods*

**Other facts:** empirical data = model_only; data exist = maybe

**Required fields not established:** `Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DE`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 028 · Li et al 2025

*Relating In Vivo Respiratory Syncytial Virus Infection Kinetics to Host Infectiousness in Different Age Groups*

[10.1093/infdis/jiaf138](https://doi.org/10.1093/infdis/jiaf138) · entry `028.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DE` | data extractable: eligible data publicly accessible |
| Agent (final) | `MO` | modeling only |

**Rule:** R2: modeling only · Critic agreed: yes · replans: 0

**Why the agent decided this** (deciding facts and their evidence)

- **empirical data = model_only** (reader)
  - "To estimate key parameters of viral kinetics, we fitted the data simultaneously using an empirical mathematical model (equation 1 in supplementary materials) that captures the typical viral dynamics of acute respiratory infections via a hierarchical bayesian framework." — *RESULTS*

**Other facts:** in domain = yes; individual longitudinal data = individual_longitudinal; data exist = yes; access = public

**Required fields not established:** `TimeDays`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`MO`)
- [ ] Agree with the human label (`DE`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 032 · Cevik et al 2020

*SARS-CoV-2, SARS-CoV, and MERS-CoV viral load dynamics, duration of viral shedding, and infectiousness: a systematic review and meta-analys…*

[10.1016/s2666-5247(20)30172-5](https://doi.org/10.1016/s2666-5247(20)30172-5) · entry `032.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DE-NEA` | data exist, not easily accessible: contact the authors |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1b: no individual longitudinal kinetics · Critic agreed: yes · replans: 0

**Why the agent decided this** (deciding facts and their evidence)

- **individual longitudinal data = aggregate** (reader)
  - "After reviewing the eligibility criteria, 79 studies (5340 individuals) on SARS-CoV-2,2, 3, 4, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58,…" — *Results*

**Other facts:** in domain = yes; empirical data = reuses_others; data exist = maybe; access = on_request

**Required fields not established:** `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DE-NEA`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 035 · He et al 2020

*Temporal dynamics in viral shedding and transmissibility of COVID-19*

[10.1038/s41591-020-0869-5](https://doi.org/10.1038/s41591-020-0869-5) · entry `035.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DE-NEA` | data exist, not easily accessible: contact the authors |
| Agent (final) | `DE` | data extractable: eligible data publicly accessible |

**Rule:** R4: eligible data publicly accessible; extraction permitted · Critic agreed: yes · replans: 0

**Why the agent decided this** (deciding facts and their evidence)

- **data exist = yes** (locator)
  - `verify_data_access(section=Title, figure=Figure 2, relevance_quote=Figure 2.** | Temporal patterns of viral shedding.** Viral…)` → verified
- **access = public** (locator)
  - `verify_data_access(section=Title, figure=Figure 2, relevance_quote=Figure 2.** | Temporal patterns of viral shedding.** Viral…)` → verified

**Other facts:** in domain = yes; empirical data = new_data; individual longitudinal data = individual_longitudinal

**Data sources found:**
- Figure 2 · Title (digitize figure, visually_verified, public)

### Curator review

- [ ] Agree with the agent (`DE`)
- [ ] Agree with the human label (`DE-NEA`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 036 · Killingley et al 2022

*Safety, tolerability and viral kinetics during SARS-CoV-2 human challenge in young adults*

[10.1038/s41591-022-01780-9](https://doi.org/10.1038/s41591-022-01780-9) · entry `036.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DE-NEA` | data exist, not easily accessible: contact the authors |
| Agent (final) | `DE` | data extractable: eligible data publicly accessible |

**Rule:** R4: eligible data publicly accessible; extraction permitted · Critic agreed: yes · replans: 0

**Why the agent decided this** (deciding facts and their evidence)

- **data exist = yes** (locator)
  - `verify_data_access(section=Results, figure=Figure 2, relevance_quote=Figure 2.** | Viral shedding after a short incubation perio…)` → verified
- **access = public** (locator)
  - `verify_data_access(section=Results, figure=Figure 2, relevance_quote=Figure 2.** | Viral shedding after a short incubation perio…)` → verified

**Other facts:** in domain = yes; empirical data = new_data; individual longitudinal data = individual_longitudinal

**Data sources found:**
- Figure 2 · Results (digitize figure, visually_verified, public)

### Curator review

- [ ] Agree with the agent (`DE`)
- [ ] Agree with the human label (`DE-NEA`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 105 · Cao et al 2017

*The Mechanisms for Within-Host Influenza Virus Control Affect Model-Based Assessment and Prediction of Antiviral Treatment*

[10.3390/v9080197](https://doi.org/10.3390/v9080197) · entry `105.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `MO` | modeling only |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1: not in domain · Critic agreed: yes · replans: 0

**Why the agent decided this** (deciding facts and their evidence)

- **in domain = no** (reader)
  - "Models of within-host influenza viral dynamics have contributed to an improved understanding of viral dynamics and antiviral effects over the past decade." — *Abstract*

**Other facts:** empirical data = model_only; data exist = maybe

**Required fields not established:** `Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`MO`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 110 · Vineetha Warriyar et al 2020

*Individual-Level Modelling of Infectious Disease Data: EpiILM*

[10.32614/rj-2020-020](https://doi.org/10.32614/rj-2020-020) · entry `110.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `MO` | modeling only |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1: not in domain · Critic agreed: yes · replans: 1

**Why the agent decided this** (deciding facts and their evidence)

- **in domain = no** (reader)
  - "The task of modelling infectious disease transmission through a population poses a number of challenges." — *Introduction*

**Other facts:** empirical data = model_only; data exist = maybe

**Required fields not established:** `Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`MO`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 127 · Eales et al 2025

*Viral kinetics of H5N1 infections in dairy cattle*

[10.1101/2025.02.01.636082](https://doi.org/10.1101/2025.02.01.636082) · entry `127.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DAI` | data already included in the knowledge base |
| Agent (final) | `DE` | data extractable: eligible data publicly accessible |

**Rule:** R4: eligible data publicly accessible; extraction permitted · Critic agreed: yes · replans: 0

> This run is in creation mode (no KB index), so DAI is impossible; DE is the closest the agent can give.

**Why the agent decided this** (deciding facts and their evidence)

- **data exist = yes** (locator)
  - `verify_data_access(url=https://raw.githubusercontent.com/Eales96/H5N1_viral_kineti…, file=10_1101_2025_02_01_636082/data/28fdc3b0df348ffd-Facciuolo4c…, id_column=COW_ID)` → verified
  - `verify_data_access(url=https://raw.githubusercontent.com/Eales96/H5N1_viral_kineti…, file=10_1101_2025_02_01_636082/data/28fdc3b0df348ffd-Facciuolo4c…, id_column=COW_ID)` → verified
  - `verify_data_access(url=https://raw.githubusercontent.com/Eales96/H5N1_viral_kineti…, file=10_1101_2025_02_01_636082/data/28fdc3b0df348ffd-Facciuolo4c…, id_column=COW_ID)` → verified
- **access = public** (locator)
  - `verify_data_access(url=https://raw.githubusercontent.com/Eales96/H5N1_viral_kineti…, file=10_1101_2025_02_01_636082/data/28fdc3b0df348ffd-Facciuolo4c…, id_column=COW_ID)` → verified
  - `verify_data_access(url=https://raw.githubusercontent.com/Eales96/H5N1_viral_kineti…, file=10_1101_2025_02_01_636082/data/28fdc3b0df348ffd-Facciuolo4c…, id_column=COW_ID)` → verified
  - `verify_data_access(url=https://raw.githubusercontent.com/Eales96/H5N1_viral_kineti…, file=10_1101_2025_02_01_636082/data/28fdc3b0df348ffd-Facciuolo4c…, id_column=COW_ID)` → verified

**Other facts:** in domain = yes; empirical data = new_data; individual longitudinal data = individual_longitudinal

**Data sources found:**
- file `28fdc3b0df348ffd-Facciuolo4ce.csv` ([source](https://raw.githubusercontent.com/Eales96/H5N1_viral_kinetics/5e33bb79dc7f085bfb388abe0e3738a8f44ba35d/data/Facciuolo4ce.csv)) (read csv, preview checked, public)
- file `28fdc3b0df348ffd-Facciuolo4ce.csv` ([source](https://raw.githubusercontent.com/Eales96/H5N1_viral_kinetics/5e33bb79dc7f085bfb388abe0e3738a8f44ba35d/data/Facciuolo4ce.csv)) (read csv, preview checked, public)
- file `28fdc3b0df348ffd-Facciuolo4ce.csv` ([source](https://raw.githubusercontent.com/Eales96/H5N1_viral_kinetics/5e33bb79dc7f085bfb388abe0e3738a8f44ba35d/data/Facciuolo4ce.csv)) (read csv, preview checked, public)

### Curator review

- [ ] Agree with the agent (`DE`)
- [ ] Agree with the human label (`DAI`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 130 · Hay Kissler 2022 eLife SC2 kinetics

*Quantifying the impact of immune history and variant on SARS-CoV-2 viral kinetics and infection rebound: A retrospective cohort study*

[10.7554/elife.81849](https://doi.org/10.7554/elife.81849) · entry `130.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DAI` | data already included in the knowledge base |
| Agent (final) | `DE` | data extractable: eligible data publicly accessible |

**Rule:** R4: eligible data publicly accessible; extraction permitted · Critic agreed: yes · replans: 0

> This run is in creation mode (no KB index), so DAI is impossible; DE is the closest the agent can give.

**Why the agent decided this** (deciding facts and their evidence)

- **data exist = yes** (locator)
  - `verify_data_access(url=https://github.com/gradlab/SC2-kinetics-immune-history, file=10_7554_elife_81849/data/e8561c2d800b8c51-ct_data_cleaned.c…, id_column=Lineage)` → verified
- **access = public** (locator)
  - `verify_data_access(url=https://github.com/gradlab/SC2-kinetics-immune-history, file=10_7554_elife_81849/data/e8561c2d800b8c51-ct_data_cleaned.c…, id_column=Lineage)` → verified

**Other facts:** in domain = yes; empirical data = new_data; individual longitudinal data = individual_longitudinal

**Data sources found:**
- file `e8561c2d800b8c51-ct_data_cleaned.csv` ([source](https://github.com/gradlab/SC2-kinetics-immune-history)) (read csv, preview checked, public)

### Curator review

- [ ] Agree with the agent (`DE`)
- [ ] Agree with the human label (`DAI`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 046 · Chong et al 2025

*SARS-CoV-2 rebound and post-acute mortality and hospitalization among patients admitted with COVID-19: cohort study*

[10.1038/s41467-025-61737-7](https://doi.org/10.1038/s41467-025-61737-7) · entry `046.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DME` | data may exist: evidence unresolved |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1b: no individual longitudinal kinetics · Critic agreed: yes · replans: 2

> The human label records uncertainty; the agent reached a decision. Check whether its evidence settles it.

**Why the agent decided this** (deciding facts and their evidence)

- **individual longitudinal data = individual_single_timepoint** (reader)
  - "We conducted a population-wide retrospective cohort study using de-identified individual-level data of the hospitalized patients." — *Methods*

**Other facts:** in domain = yes; empirical data = reuses_others; data exist = maybe; access = on_request

**Required fields not established:** `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DME`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 057 · Bullad et al 2020

*Predicting Infectious Severe Acute Respiratory Syndrome Coronavirus 2 From Diagnostic Samples*

[10.1093/cid/ciaa638](https://doi.org/10.1093/cid/ciaa638) · entry `057.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DME` | data may exist: evidence unresolved |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1b: no individual longitudinal kinetics · Critic agreed: yes · replans: 0

> The human label records uncertainty; the agent reached a decision. Check whether its evidence settles it.

**Why the agent decided this** (deciding facts and their evidence)

- **individual longitudinal data = individual_single_timepoint** (reader)
  - "A total of 90 samples were analyzed. Median age of the patients sampled was 45 (IQR, 30–59) years." — *RESULTS*

**Other facts:** in domain = yes; empirical data = new_data; data exist = maybe

**Required fields not established:** `IndivID`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DME`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 066 · Fielding et al 2014

*Systematic review of influenza A(H1N1)pdm09 virus shedding: duration is affected by severity, but not age*

[10.1111/irv.12216](https://doi.org/10.1111/irv.12216) · entry `066.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DME` | data may exist: evidence unresolved |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1: not in domain · Critic agreed: yes · replans: 0

> The human label records uncertainty; the agent reached a decision. Check whether its evidence settles it.

**Why the agent decided this** (deciding facts and their evidence)

- **in domain = no** (reader)
  - "A total of 22 studies were included in the review, with the number of participants in each ranging from 15 to 421. All included studies were observational in nature, with considerable heterogeneity of sp" — *Results*

**Other facts:** empirical data = reuses_others; individual longitudinal data = aggregate; data exist = maybe

**Required fields not established:** `Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `DOI`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DME`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 067 · Donnelly et al 2011

*Serial intervals and the temporal distribution of secondary infections within households of 2009 pandemic influenza A (H1N1): implications…*

[10.1093/cid/ciq028](https://doi.org/10.1093/cid/ciq028) · entry `067.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DME` | data may exist: evidence unresolved |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1b: no individual longitudinal kinetics · Critic agreed: yes · replans: 0

> The human label records uncertainty; the agent reached a decision. Check whether its evidence settles it.

**Why the agent decided this** (deciding facts and their evidence)

- **individual longitudinal data = aggregate** (reader)
  - "Combining data from the 7 studies, there were data on 277 clinically apparent ARI serial intervals, of which 261 were <7 days in length." — *RESULTS*

**Other facts:** in domain = yes; empirical data = reuses_others; data exist = maybe

**Required fields not established:** `Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DME`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 069 · Kirby et al 2022

*Sars-Cov-2 antigen tests predict infectivity based on viral culture: comparison of antigen, PCR viral load, and viral culture testing on a…*

[10.1016/j.cmi.2022.07.010](https://doi.org/10.1016/j.cmi.2022.07.010) · entry `069.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DME` | data may exist: evidence unresolved |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1b: no individual longitudinal kinetics · Critic agreed: yes · replans: 0

> The human label records uncertainty; the agent reached a decision. Check whether its evidence settles it.

**Why the agent decided this** (deciding facts and their evidence)

- **individual longitudinal data = individual_single_timepoint** (reader)
  - "Sample size was determined by available budget and desire to have 95% CIs of <30% when comparing antigen test sensitivity and viral culture results across log10 viral load bins." — *Methods*

**Other facts:** in domain = yes; empirical data = new_data; data exist = maybe

**Required fields not established:** `TimeDays`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DME`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 076 · Miller et al 2010

*Incidence of 2009 pandemic influenza A H1N1 infection in England: a cross-sectional serological study*

[10.1016/s0140-6736(09)62126-7](https://doi.org/10.1016/s0140-6736(09)62126-7) · entry `076.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DME` | data may exist: evidence unresolved |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1b: no individual longitudinal kinetics · Critic agreed: yes · replans: 1

> The human label records uncertainty; the agent reached a decision. Check whether its evidence settles it.

**Why the agent decided this** (deciding facts and their evidence)

- **individual longitudinal data = individual_single_timepoint** (reader)
  - "To establish the baseline prevalence of antibodies to 2009 pandemic H1N1 virus, we used serum samples taken in 2008 from individuals aged less than 1 year to 87 years in eight of the nine regions in England as part of the annual collection for the Health Protection Agency (HPA) seroepidemiology pro…" — *Methods*

**Other facts:** in domain = yes; empirical data = new_data; data exist = maybe

**Required fields not established:** `TimeDays`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DME`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 078 · Riley et al 2003

*Transmission dynamics of the etiological agent of SARS in Hong Kong: impact of public health interventions*

[10.1126/science.1086478](https://doi.org/10.1126/science.1086478) · entry `078.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `DME` | data may exist: evidence unresolved |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1: not in domain · Critic agreed: yes · replans: 0

> The human label records uncertainty; the agent reached a decision. Check whether its evidence settles it.

**Why the agent decided this** (deciding facts and their evidence)

- **in domain = no** (reader)
  - "the cell cortex is a rate-limiting step for force generator function. Given that cortically localized G�i and Pins also dictate spindle positioning in _Drosophila_ ( _10_ ), we propose that modulation of cortical G� signaling to generate defined pulling forces on astral microtubules is a conserved…" — *Title*

**Other facts:** data exist = maybe

**Required fields not established:** `Pathogen`, `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`DME`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 086 · Galmiche et al 2023

*SARS-CoV-2 incubation period across variants of concern, individual factors, and circumstances of infection in France: a case series analys…*

[10.1016/s2666-5247(23)00005-8](https://doi.org/10.1016/s2666-5247(23)00005-8) · entry `086.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `IDED` | curation status the agent cannot produce |
| Agent (final) | `NA` | not applicable / no usable data |

**Rule:** R1: not in domain · Critic agreed: yes · replans: 0

> `IDED` is a curation status, not a label the screening rules can derive.

**Why the agent decided this** (deciding facts and their evidence)

- **in domain = no** (reader)
  - "Briefly, the ComCor study is a nationwide case-control study of adults aged 18 years or older with a SARS-CoV-2 diagnosis (cases) identified via the Caisse Nationale de l'Assurance Maladie (National Health Insurance Fund) database, which stores all diagnoses of SARS-CoV-2 in France, and control par…" — *Methods*

**Other facts:** empirical data = reuses_others; individual longitudinal data = aggregate; data exist = maybe

**Required fields not established:** `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`

### Curator review

- [ ] Agree with the agent (`NA`)
- [ ] Agree with the human label (`IDED`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:** 

---

## 089 · Dayananda et al 2022

*Controlled Human Infection Challenge Studies with RSV*

[10.1007/82_2022_257](https://doi.org/10.1007/82_2022_257) · entry `089.json`

| | Label | Meaning |
|---|---|---|
| Human (OPKC) | `IDED` | curation status the agent cannot produce |
| Agent (final) | `MO` | modeling only |

**Rule:** R2: modeling only · Critic agreed: yes · replans: 2

> `IDED` is a curation status, not a label the screening rules can derive.

**Why the agent decided this** (deciding facts and their evidence)

- **empirical data = model_only** (reader)
  - "Experimental infection with RSV has improved our understanding of RSV pathogenesis in humans and provides a platform for novel vaccine and antiviral proof-of-concept studies." — *Conclusion*

**Other facts:** in domain = yes; data exist = maybe

**Required fields not established:** `TimeDays`, `Biomarker`, `BiomarkerQuantity`, `AssayType`, `Units`, `IndivID`, `IndivSpecies`

### Curator review

- [ ] Agree with the agent (`MO`)
- [ ] Agree with the human label (`IDED`)
- [ ] Other label: `____`
- [ ] The screening rules need changing for papers like this

**Comment / evidence** (why, with a quote, figure or table if possible):

> 

**Reviewer / date:**
