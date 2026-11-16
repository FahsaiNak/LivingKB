# Relating In Vivo Respiratory Syncytial Virus Infection Kinetics to Host Infectiousness in Different Age Groups

## Abstract

Respiratory syncytial virus (RSV) infections are a major public health concern for pediatric populations and older adults. Viral kinetics, the dynamic processes of viral infection within an individual over time, vary across populations. However, RSV transmission in different age groups is incompletely understood from the perspective of individual-level viral kinetics. Using a mathematical model and a hierarchical bayesian framework, we analyzed viral kinetics in 53 individuals from different age groups to estimate infection parameters and linked within-host viral load to transmission probability through a probabilistic model. We found that children had higher peak viral loads and longer shedding periods as compared with other age groups, suggesting a higher transmission probability over the infectious period. We validated our findings by comparing the estimated secondary attack rate across age groups with empirical estimates from household transmission studies. Our work highlights the importance of age-specific considerations in understanding and managing RSV infections.

## Main text

Respiratory syncytial virus (RSV) infections pose a significant public health threat to pediatric populations, older adults, and individuals who are immunocompromised [1]. In 2019, an estimated 100 000 deaths of children aged <5 years were attributed to RSV globally [2]. Understanding transmission risks is of great importance to reducing the burden of RSV infections. Different age groups exhibit varying levels of susceptibility to RSV infection [3–7], which may necessitate age-specific strategies for prevention and control. However, relatively little is known about the clinical parameters affecting viral load of RSV across demographic groups, although this has been shown to affect disease severity and transmission for other pathogens [8, 9]. In this study, we aim to explore the quantitative relationship between RSV viral load and infectiousness across age groups.

Mathematical models that depict viral dynamics have been used to study the relationship between viral load and infectiousness for various pathogens [8, 10–12]. These models have advantages in being able to fit data and estimate important virologic parameters. Previous modeling work utilized RSV viral load data from numerous experimental settings (eg, in vitro and in vivo) to estimate kinetic parameters for RSV infection [13]. However, this work left room for methodological improvement. The study did not quantify the uncertainty in the estimated parameters, which limits the ability to draw reliable conclusions on differences between age groups based solely on point estimates and to examine the implications for viral transmission.

In this work, we first extracted viral kinetic data on RSV infection from 1 human challenge study involving adults and 3 studies of naturally acquired infections among medically attended children and older adults. We then fitted a mathematical model to the longitudinal viral kinetic data simultaneously in a hierarchical bayesian framework to estimate important parameters, including viral shedding period and viral growth rate. This approach effectively used the information from the experimental infections in adults to inform the estimated trajectories for all age groups. Bridging data on viral load data measured by quantitative reverse transcriptase–polymerase chain reaction (qPCR) with data measured by viral culture assays, we further predicted the transmission probability of RSV infections among pediatric, adult, and elderly age groups.

## METHODS

We conducted a review of literature, searching for viral load kinetic data by using keywords such as RSV infection, longitudinal data, viral load, RSV human challenge study, and RSV viral dynamics. We filtered for studies with viral load kinetic data that included >2 data points for each individual. We analyzed 4 sets of longitudinal viral load data from pediatric [14, 15], adult [16], and elderly [17] groups. The in vivo viral load kinetic data were extracted by WebPlotDigitizer (version 5).

For the pediatric group, previously healthy children aged <2 years were prospectively enrolled if they had RSV detected from respiratory secretions within the past 48 hours. Nasal aspirates were obtained quantitatively at enrollment via a standardized technique [18]. A reverse transcriptase–PCR was performed on cultured patient RSV isolates grown in HEp-2 cells.

For the adult group [16], healthy adults aged 21 to 50 years were inoculated with RSV A2. Infection was established by nasal inoculation of virus at 10 4.7 TCID50 (50% tissue culture infective dose). qPCR was performed on all samples.

For the elderly group [17], we analyzed the viral load data of patients aged >65 years who presented with influenza-like symptoms at the hospital. Viral titer measurements were taken on the day that patients presented with symptoms and for several days after. RSV infection was diagnosed with real-time reverse transcriptase–PCR performed on initial nasal swab and sputum specimens.

To quantify the relationship between the number of infectious viruses and the measured total viral load with qPCR, we utilized data comparing a qPCR assay with a culture technique to quantitatively assess viral load in adults challenged with RSV [16, 19]. We fitted different models to the data describing the relationship between viral load measurements obtained from qPCR and viral culture.

For detailed mathematical models and statistical inference/formulations, see the supplementary materials.

## RESULTS

### Dynamics of RSV Infection Captured by a Mathematical Model

To estimate key parameters of viral kinetics, we fitted the data simultaneously using an empirical mathematical model (equation 1 in supplementary materials) that captures the typical viral dynamics of acute respiratory infections via a hierarchical bayesian framework. Using the median estimates of the model parameters, we showed that our model could successfully replicate the viral kinetics observed in the 3 age groups, capturing the growth phase, the peak, and the decline phase of the viral kinetics (black curves in Figure 1 and Supplementary Figures 1–3). We also randomly simulated 1000 viral load trajectories based on the joint posterior distribution of the estimated parameters (gray curves in Figure 1), all of which closely matched the trend of the data. The infection time was unknown for the pediatric and elderly individuals and had to be estimated through informative prior distributions. We estimated the time of symptom onset relative to time of infection (ie, the incubation period) and found that the incubation periods were not notably different between the pediatric and elderly groups, with means of 3.54 days (95% prediction interval [95% PI],.94–6.60) and 3.50 days (95% PI, 1–6.32), respectively (Supplementary Figure 4).

### Viral Kinetics Vary Among Age Groups

We observed that the pediatric group exhibited a significantly higher peak viral load (P < .01, Wilcoxon rank sum test), with a median 5.84 log10(PFUe/mL) (plaque-forming equivalent units per milliliter; 95% credible interval [95% CrI], 5.12–6.80) as compared with the adult group (median, 4.14; 95% CrI, 3.37–5.01) and the elderly group (median, 2.96; 95% CrI, 2.63–3.35; Figure 2A). We also compared the posterior distribution of the variance of peak viral load and found that the variance was largest for the pediatric group (median, 1.25 log10 viral copies; Supplementary Figure 5A). Furthermore, we found no difference in the time to peak viral load between the adult and elderly groups (P > .05, Wilcoxon rank sum test; Figure 2B), with the median estimated to be approximately 5 days. In contrast, we observed that the pediatric group had an early peak time when compared with the other age groups, at a median 3.09 days (95% CrI, 1.55–5.18). Similarly, we observed comparable growth rates of viral load between the adult and elderly groups, with medians of 3.21 (95% CrI, 2.59–4.03) and 3.15 (95% CrI, 1.15–6.27) log10(PFUe/mL) per day, respectively, while the growth rate was slightly higher in the pediatric group (median, 2.82; 95% CrI, .86–6.63; Figure 2C). The adult group also had the fastest rate of viral clearance at a median 2.71 log10-(PFUe/mL) per day (95% CrI, 2.09–3.63), whereas the pediatric and elderly groups had a slower rate of viral clearance, with medians of 1.01 (95% CrI, .83–1.26) and 0.87 (95% CrI, .67–1.18; Figure 2D). We did not observe significant heterogeneity within each age group or a significant difference in variance among age groups for these parameters (Supplementary Figure 5B–D).

We hypothesized that the significant differences in peak viral load among the groups could depend on the initial viral load (ie, viral load at infection time, t = 0). According to the posterior samples, the pediatric group had the highest initial values when compared with the other groups, while no difference was observed between the elderly and adult groups (Supplementary Figure 6). We further examined and calculated the initial viral load based on estimated individual-level heterogeneity and found that among individuals who were infected, the pediatric group had a higher initial viral load than the other age groups (Supplementary Figure 7).

### Comparison of Viral Shedding Periods Measured by qPCR and Cell Culture Methods

To explore how within-host dynamics relate to viral transmission at the population level, we first quantified the relationship between the number of infectious viruses and the measured total viral load using qPCR. We found that saturation models (Figure 3A and 3B) best described the relationship as compared with linear or power law models (Supplementary Figure 8), showing that the level of infectious viruses measured by a culture technique increases sublinearly with increases in total viral load measured by qPCR. Notice that the range of qPCR values differs among the studies because the detection limits are different.

Given the relationship between the total viral load measured by qPCR and the level of infectious viruses, we then predicted the expected viral shedding period for each age group using the 2 measurements. If we set the limit of detection to 101 PFUe/mL of viral load measured by qPCR, then the pediatric group had the longest expected shedding period at a median 14.7 days when compared with the adult group (median, 5.3 days) and the elderly group (median, 7.8 days; Figure 3C). The duration of expected RSV shedding decreased when the viral load was measured by viral culture with the limit of detection of 101 plaque-forming units/mL. The limit of detection was set based on Falsey et al [16]. We observed that the median estimates of the duration were 12.1, 3.7, and 4.1 days for the 3 age groups, respectively.

### Modeling Transmission Potential of RSV Infection Across Age Groups

Following the characterization of the relationship between infectious virus and total viral load, we next modeled the probability of establishing an infection in a recipient (see Supplementary Figure 9 for an illustrative diagram). Similar to the probabilistic model described by Ke et al [8], our assumption was that the number of infectious virions shed by an infector at time t during the shedding period is v(t). On average, the number of infectious viruses reaching a recipient during a contact at time t is a random variable Xv that is Poisson distributed with mean v(t) such that Xv(t)∼Poisson(v(t)). We further assumed that each viral particle shed by an individual who is infected has a probability pv to establish infection in a recipient during a household contact. Taken together, the distribution of Xv viruses that reach and establish an infection in a recipient at time t follows a Poisson distribution with mean and variance λv(t)=pvv(t)=pvξVmV(t)n/V(t)n+VCn, where the parameter ξ is a unit conversion parameter that accounts for the number of infectious particles derived from the measured viral concentration (ie, plaque-forming units/mL). We assumed that ξ varies among age groups to reflect the differences in lung capacity, which could affect the production and spread of respiratory droplets.

We computed the probability of a single infectious virus establishing infection (pv) based on empirical estimates of the secondary attack rate (SAR) from RSV household transmission studies [20–22]. The probability of a contact in a household becoming infected during the viral shedding period Pinf can be expressed as Pinf=1−∏t 1−pvXv(t) (supplementary materials). Taking into account the cumulative viral load during the viral shedding period (equation 2 in supplementary materials), we calculated pv based on the SAR for pediatric individuals (Table 1). We calibrated ξ to account for the difference in respiratory droplets spread between the pediatric group and other groups, based on the SAR for the adult group from Cohen et al [20]. By comparing the predicted SAR with the empirical estimates, we found that the predicted SAR in the adult group was comparable to the empirical estimates from Munywoki [21] but was underestimated when compared with the SARs from Hall et al [22]. This discrepancy may be due to the small sample size.

We then simulated 12 500 viral load trajectories using posterior samples and predicted the probability of transmission during infection across age groups, given the median estimates of infection probabilities from Cohen et al [20] (Figure 4A). The probability of 1 or more viruses successfully transmitting from an infector and establishing an infection in a recipient during a contact at time t is given by p(t)=1−exp⁡−λv(t). We found that the pediatric group exhibited the highest predicted transmission probabilities throughout the infections as compared with the other 2 groups. When compared with the elderly group, the adult group had a higher predicted probability of transmission during infections. This was due to the higher viral load in the adult group. In addition, we predicted that the highest transmission would occur during the time of symptom onset in the pediatric group (shaded areas in Figure 4A). Note that the results showed the expected difference in probability of infection that would be expected from different viral loads by age groups. We observed qualitatively similar results given the median estimates of infection probability from Munywoki and Hall et al [21, 22] (Supplementary Figure 10). We also showed that the rate of presymptomatic transmission (equation 3 in supplementary materials) was low in the pediatric and elderly groups (Figure 4B). The median value of the predicted fractions of presymptomatic transmission was 2.47% (95% PI, 0%–81.9%) in the pediatric group and 7.26% (95% PI, 0%–47.5%) in the elderly group. Since the time of symptom onset was not available for the adult group, we estimated the proportion of presymptomatic transmission for this group using a fixed value for the observed incubation period of 3.1 days [23]. The resulting median estimate for the proportion of presymptomatic transmission in the adult group was 0 (95% PI, 0%–9.81%).

## DISCUSSION

In this study, we modeled RSV within-host viral kinetics across age groups and applied a hierarchical bayesian framework to estimate key virologic parameters (peak viral load, growth rate, and clearance rate). We found distinct viral dynamics, with pediatric individuals showing higher initial and peak viral loads than adults and the elderly. The results were supported by a previous cohort study [24] and others [25–27]. In contrast, elderly persons had the lowest peak viral loads during infection but also exhibited the slowest viral clearance rates, suggesting a reduced ability to mount an effective immune response to RSV [28–30]. Using the viral load data, we also estimated the incubation period in the pediatric and elderly groups and found no difference between them, with medians of 3.95 and 3.41 days, respectively. This differs from studies estimating the incubation period of RSV at 4.4 days (95% CI, 3.9–4.9) [31] and reporting a range of 2 to 8 days depending on age [32]. The variations could be attributed to different estimation methods.

While qPCR provides a measure of the total viral load [33], including infectious and noninfectious particles, viral culture quantifies the infectious viral particles [34]. Characterization of the relationship between the measurements is crucial for understanding the progression of viral production and viral transmission. We found that the number of infectious virions followed a sublinear increase with total viral load of RSV infection. A similar finding was reported in recent SARS-CoV-2 studies [8, 12]. In our study, the relationship between infectious virus and total viral load was based on human challenge studies in adult volunteers and may be different for other age groups. Future clinical studies should measure total and infectious viral loads across various age groups.

Quantifying the infectious period and the duration of viral shedding is important for future models to understand RSV transmission. A strength of our study is the ability to estimate and compare the duration of RSV shedding by using 2 measurements of viral load: qPCR and viral culture. Our presented durations of RSV shedding are comparable to a recently published estimate of 11.3 days for the pediatric group (age <1 year), 5.5 days for the adult group (age, 13–64 years), and 7.2 days for the elderly group (age >65 years) [20]. We also found that the estimates of RSV shedding were longer with qPCR than with viral culture, although the pediatric group had the longest shedding duration irrespective of methods of measurement.

Estimating the SAR is important for understanding RSV transmissibility and informing effective public health interventions. Previous household transmission studies have shown that the SAR differs by age of the index case [20–22], indicating that the risk of RSV transmission varies across age groups. Our study demonstrated that viral load data could provide additional insights for understanding differences in RSV transmission. We computed the SARs based on the longitudinal viral load data through rigorous mathematical and statistical formulations, and our results are comparable with empirical estimates. This validates our assumption that age-specific viral kinetics contribute to the difference in transmission risks across age groups. Observed SARs might be biased because they attribute all “secondary” cases among household members to the first symptomatic individual (ie, the index case) and do not account for the additional risk of infection from external sources or other household members who are infected. Keeping a record of viral kinetic data could help differentiate between infections caused by the index case and those resulting from external sources or other household members, providing a better estimation of SARs.

Our model predicted that pediatric individuals would show the highest transmission potential during their infection due to expected higher viral load, while adults and elderly persons would have a lower transmission probability. This implies that children play a significant role in the spread of RSV, as suggested by other epidemiologic studies [20, 35, 36]. Here, the probability of transmission reflects only the infectiousness of an individual based on the predicted viral load and does not account for the frequency or susceptibility of contacts. By assuming that children can have more frequent contacts than those in other age groups, the transmission probability may be even higher for the pediatric group [37, 38].

Recognizing and addressing presymptomatic transmission is crucial for effective disease control and prevention efforts [39]. We predicted that the rate of presymptomatic transmission was low in children and elderly persons. With SARS-CoV-2 infections, presymptomatic transmission accounted for a considerable portion of COVID-19 spread [40], yet we estimated here that RSV transmission is primarily driven by those in the pediatric age group who are symptomatic. We hypothesize that this is a result of RSV being more likely to cause lower respiratory tract infection in children [41] and that those who are infected tend to have more severe symptoms while transmitting the virus.

There are limitations to our study. First, the study setting was different in the adult group vs the other 2 groups, as the adult group involved a human challenge study. In the experimental challenge study, individuals may be inoculated with higher doses than those experienced in natural infections, thereby influencing overall viral kinetics. The higher inoculum used in challenge studies likely accelerates early viral growth as compared with natural infections, potentially introducing bias in the estimation of the incubation period tincub and other related parameters. Most of the data from the viral growth phase come from human challenge studies, which could lead to an overestimation of the viral growth rate in other age groups. Note that the heterogeneity in viral load dynamics was lower in the adult age group as compared with the other 2 age groups, likely due to the additional available data and the controlled infectious dose. While sensitivity analyses were conducted to assess the robustness of our findings, future studies incorporating natural infection data from different age groups could enhance these estimates. For example, viral load data from natural infections in adults could be obtained from prospectively enrolled households with daily sampling once a household member tests positive. Also note that we could not account for the lack of standardization of qPCRs among studies and the absolute qPCR values may not be comparable across age groups. Nevertheless, the viral load data for pediatric individuals, although obtained from 2 studies, was determined by the same plaque assay method [18]. In addition, the virologic data were collected from pediatric and elderly patients who presented at hospitals and were likely to have more severe illnesses. Therefore, this could affect parameter estimates, considering the correlation between viral load and clinical symptoms [19].

Overall, our study defines RSV viral load dynamics using qPCR and viral culture, underscoring their role in understanding infections across age groups. We argue that viral kinetic data provide insights into disease progression in natural settings, with potential to improve understanding of the spread of RSV and to test the effectiveness of clinical interventions such as antiviral therapeutics. Our work establishes a mathematical framework to better understand the transmission potential of RSV infections among age groups by utilizing individual-level viral load kinetic data. This approach enhances our comprehension of RSV transmission dynamics and improves the accuracy of epidemiologic models. In the future, our work could be used to inform a multiscale mathematical model that combines within-host virologic data and population-level incidence information, incorporating transmission heterogeneity at the group level, to predict RSV transmission and to inform and evaluate public health interventions.

## Supplementary Material

**Supplementary material.** Supplement (file: NIHMS2187771-supplement-Supplement.pdf)

Supplementary materials are available at The Journal of Infectious Diseases online (http://jid.oxfordjournals.org/). Supplementary materials consist of data provided by the author that are published to benefit the reader. The posted materials are not copyedited. The contents of all supplementary data are the sole responsibility of the authors. Questions or messages regarding errors should be addressed to the author.

## Acknowledgements

This work was supported by a grant from the National Institutes of Health (R01AI137093).

**Figure 1.** Model fits to viral kinetic data of respiratory syncytial virus infections in different age groups. Data are presented as solid circles and median predictions of viral load as solid lines. Dashed lines indicate the median estimates of the time of symptom onset relative to time of infection for the pediatric and elderly groups. Note that the median predictions of viral load are calculated by estimated parameters for each individual. Gray curves are 1000 simulated viral load trajectories based on the joint posterior distribution. Four individuals from each age group were selected for presentation; results for all individuals are provided in Supplementary Figures 1 –3 . *Data for the adult group are from a challenge study; time of symptom onset was not reported.

**Figure 2.** Posterior distributions of key model parameters. A total of 12 500 samples are drawn from the population-level posterior distributions in the 3 age groups: A , peak viral load (log10 PFUe/mL); B , time to peak viral load (days); C , growth rate of viral load (log10 PFUe/mL/d); D , decline rate of viral load (log10 PFUe/mL/d). *Data for the adult group are from a challenge study. PFUe, plaque-forming equivalent units.

**Figure 3.** Characterization of the relationship between viral concentration measured by qPCR and viral culture. The best fit to the data by a saturation model in the form of qCulture A , V m = 6.59 l o g 10 ⁡ ( PFU / m L ) , n = 3.91 , V C = 5.39 l o g 10 ⁡ ( PFUe / m L ) [19 ]; B , V m = 6.78 l o g 10 − ⁡ TCID50/mL), n = 3 , V C = 3.64 l o g 10 ⁡ ( PFUe / m L ) [16 ]. Black circles are data points. Mean predictions are given by solid curves, and shaded areas indicate 95% CI. C , A total of 12 500 samples are drawn from the population-level posterior distribution to calculate viral shedding period in days by age group, defined as the duration when viral load measured by qPCR or viral culture is >10 PFUe/mL or PFU/mL. *Data for the adult group are from a challenge study. PFU, plaque-forming equivalent units; PFUe, plaque-forming equivalent units; qPCR, quantitative reverse transcriptase–polymerase chain reaction; TCID50, 50% tissue culture infective dose.

**Figure 4.** Probability of transmission and predicted presymptomatic fractions in different age groups. A , A total of 12 500 population-level samples are drawn from the posterior distribution to calculate the probability of transmission as time series by age group, given the median estimates of infection probability from past studies [20 –22 ]. Dashed lines indicate the median trajectory, and shaded areas indicate estimated incubation period in the pediatric and elderly groups. B , The percentage of presymptomatic transmissions across age groups based on the 12 500 population-level posterior samples. *Data for the adult group are from a challenge study.

**Table 1.** Estimates of Infection Probability and Secondary Attack Rates From Index Cases Belonging to Different Age Groups

| Household RSV Transmission Study | Reference SARs for Pediatric Group, No. | pv [95% PI] (×10−2)a | SAR for Adult Group, % | SAR for Elderly Group, % |  |  |
|---|---|---|---|---|---|---|
| Prediction, Median [95% PI] | Reference [95% CI]b | Prediction: Median [95% PI] | Reference [95% CI] |  |  |  |
| Cohen [20] | 31/225 | 0.83 [0.55–1.64] | Not estimated | 6.7 [4.0–10.9] | Not estimated | 0 |
| Munywoki [21] | 51/114 | 3.27 [2.16–6.41] | 24.2 [8.28–41.4] | 16.7 [10.8–24.8] | 2.53 [0–8.44] | NA |
| Hall [22] | 7/26 | 1.3 [.9–2.5] | 13.6 [2.83–28.8] | 33 [16.3–56.2] | 1.56 [0–4.56] | NA |

SARs for pediatric individuals (1–4 years old) were used to compute the infection probability for each study. The parameter ξ was calibrated by median estimates of pv and SARs for the adult group from Cohen et al [20 ] (median, 4.57; 95% PI, 2.03–23.36). Based on the median estimates of ξ , SARs were computed for the adult group (15–49 years old) in Munywoki’s work [21 ] and for those aged 17 to 45 years in the Hall et al study [22 ]. SARs for the elderly group (>65 years old) were not available. Abbreviations: NA, not available; PI, prediction interval; RSV, respiratory syncytial virus; SAR, secondary attack rate. a Estimated by the SAR for pediatric individuals. b 95% CI estimated by EPITOOLS.

## Data availability.

We used R version 4.0.2 for all statistical analyses and visualization. Data and code used in this study are publicly available on Github: https://github.com/keli5734/RSV_Viral_Dynamics_Study.

## References

1. Tin Tin HtarM, YerramallaMS, MoïsiJC, SwerdlowDL. The burden of respiratory syncytial virus in adults: a systematic review and meta-analysis. Epidemiol Infect 2020; 148:e48.32052719 10.1017/S0950268820000400PMC7078512

2. LiY, WangX, BlauDM, Global, regional, and national disease burden estimates of acute lower respiratory infections due to respiratory syncytial virus in children younger than 5 years in 2019: a systematic analysis. Lancet 2022; 399:2047–64.35598608 10.1016/S0140-6736(22)00478-0PMC7613574

3. GoldsteinE, NguyenHH, LiuP, On the relative role of different age groups during epidemics associated with respiratory syncytial virus. J Infect Dis 2018; 217:238–44.29112722 10.1093/infdis/jix575PMC5853559

4. Suleiman-MartosN, Caballero-VázquezA, Gómez-UrquizaJL, Albendín-GarcíaL, Romero-BéjarJL, Cañadas-De la FuenteGA. Prevalence and risk factors of respiratory syncytial virus in children under 5 years of age in the WHO European region: a systematic review and meta-analysis. J Pers Med 2021; 11:416.34063453 10.3390/jpm11050416PMC8155861

5. CongB, DigheroI, ZhangT, ChungA, NairH, LiY. Understanding the age spectrum of respiratory syncytial virus associated hospitalisation and mortality burden based on statistical modelling methods: a systematic analysis. BMC Med 2023; 21:224.37365569 10.1186/s12916-023-02932-5PMC10294405

6. UenoF, TamakiR, SaitoM, Age-specific incidence rates and risk factors for respiratory syncytial virus–associated lower respiratory tract illness in cohort children under 5 years old in the Philippines. Influenza Other Respi Viruses 2019; 13:339–53.10.1111/irv.12639PMC658618130891896

7. ColosiaAD, YangJ, HillsonE, The epidemiology of medically attended respiratory syncytial virus in older adults in the United States: a systematic review. PLoS One 2017; 12:e0182321.28797053 10.1371/journal.pone.0182321PMC5552193

8. KeR, ZitzmannC, HoDD, RibeiroRM, PerelsonAS. In vivo kinetics of SARS-CoV-2 infection and its relationship with a person’s infectiousness. Proc Natl Acad Sci U S A 2021; 118:e2111477118.34857628 10.1073/pnas.2111477118PMC8670484

9. BlaserN, WettsteinC, EstillJ, Impact of viral load and the duration of primary infection on HIV transmission: systematic review and meta-analysis. AIDS 2014; 28:1021–9.24691205 10.1097/QAD.0000000000000135PMC4058443

10. MarcA, KeriouiM, BlanquartF, Quantifying the relationship between SARS-CoV-2 viral load and infectiousness. Elife 2021; 10:e69302.34569939 10.7554/eLife.69302PMC8476126

11. OtomaruH, SornilloJBT, KamigakiT, Risk of transmission and viral shedding from the time of infection for respiratory syncytial virus in households. Am J Epidemiol 2021; 190:2536–43.34216204 10.1093/aje/kwab181PMC8634588

12. KeR, MartinezPP, SmithRL, Daily longitudinal sampling of SARS-CoV-2 infection reveals substantial heterogeneity in infectiousness. Nat Microbiol 2022; 7:640–52.35484231 10.1038/s41564-022-01105-zPMC9084242

13. González-ParraG, DobrovolnyHM. A quantitative assessment of dynamical differences of RSV infections in vitro and in vivo. Virology 2018; 523:129–39.30144786 10.1016/j.virol.2018.07.027

14. El SaleebyCM, BushAJ, HarrisonLM, AitkenJA, DevincenzoJP. Respiratory syncytial virus load, viral dynamics, and disease severity in previously healthy naturally infected children. J Infect Dis 2011; 204:996–1002.21881113 10.1093/infdis/jir494PMC3203391

15. BrintME, HughesJM, ShahA, Prolonged viral replication and longitudinal viral dynamic differences among respiratory syncytial virus infected infants. Pediatr Res 2017; 82:872–80.28723886 10.1038/pr.2017.173PMC6039969

16. FalseyAR, FormicaMA, TreanorJJ, WalshEE. Comparison of quantitative reverse transcription–PCR to viral culture for assessment of respiratory syncytial virus shedding. J Clin Microbiol 2003; 41:4160–5.12958241 10.1128/JCM.41.9.4160-4165.2003PMC193781

17. WalshEE, PetersonDR, KalkanogluAE, Lee FE-H, FalseyAR. Viral shedding and immune responses to respiratory syncytial virus infection in older adults. J Infect Dis 2013; 207:1424–32.23382572 10.1093/infdis/jit038PMC3610422

18. DevincenzoJP. Natural infection of infants with respiratory syncytial virus subgroups A and B: a study of frequency, disease severity, and viral load. Pediatr Res 2004; 56:914–7.15470202 10.1203/01.PDR.0000145255.86117.6A

19. DeVincenzoJP, WilkinsonT, VaishnawA, Viral load drives disease in humans experimentally infected with respiratory syncytial virus. Am J Respir Crit Care Med 2010; 182:1305–14.20622030 10.1164/rccm.201002-0221OCPMC3001267

20. CohenC, KleynhansJ, MoyesJ, Incidence and transmission of respiratory syncytial virus in urban and rural South Africa, 2017–2018. Nat Commun 2024; 15:116.38167333 10.1038/s41467-023-44275-yPMC10761814

21. MunywokiPK. Transmission of respiratory syncytial virus in households: who acquires infection from whom. PhD thesis. Kilifi: Open University, 2013.

22. HallCB, GeimanJM, BiggarR, KotokDI, HoganPM, DouglasGRJr. Respiratory syncytial virus infections within families. N Engl J Med 1976; 294:414–9.173995 10.1056/NEJM197602192940803

23. HabibiMS, ChiuC. Controlled human infection with RSV: the opportunities of experimental challenge. Vaccine 2017; 35:489–95.27889256 10.1016/j.vaccine.2016.08.086

24. MunywokiPK, KoechDC, AgotiCN, Influence of age, severity of infection, and co-infection on the duration of respiratory syncytial virus (RSV) shedding. Epidemiol Infect 2015; 143:804–12.24901443 10.1017/S0950268814001393PMC4411640

25. AndersonNW, BinnickerMJ, HarrisDM, Morbidity and mortality among patients with respiratory syncytial virus infection: a 2-year retrospective review. Diagn Microbiol Infect Dis 2016; 85:367–71.27179369 10.1016/j.diagmicrobio.2016.02.025

26. BorchersAT, ChangC, GershwinME, GershwinLJ. Respiratory syncytial virus—a comprehensive review. Clin Rev Allergy Immunol 2013; 45:331–79.23575961 10.1007/s12016-013-8368-9PMC7090643

27. UusitupaE, WarisM, HeikkinenT. Association of viral load with disease severity in outpatient children with respiratory syncytial virus infection. J Infect Dis 2020; 222: 298–304.32067050 10.1093/infdis/jiaa076

28. de BreeGJ, HeidemaJ, van LeeuwenEMM, Respiratory syncytial virus—specific CD8+ memory T cell responses in elderly persons. J Infect Dis 2005; 191:1710–8.15838799 10.1086/429695

29. LooneyRJ, FalseyAR, WalshE, CampbellD. Effect of aging on cytokine production in response to respiratory syncytial virus infection. J Infect Dis 2002; 185:682–5.11865426 10.1086/339008

30. CherukuriA, PattonK, GasserRAJr, Adults 65 years old and older have reduced numbers of functional memory T cells to respiratory syncytial virus fusion protein. Clin Vaccine Immunol 2013; 20:239–47.23239796 10.1128/CVI.00580-12PMC3571266

31. LesslerJ, ReichNG, BrookmeyerR, PerlTM, NelsonKE, CummingsDAT. Incubation periods of acute respiratory viral infections: a systematic review. Lancet Infect Dis 2009; 9:291–300.19393959 10.1016/S1473-3099(09)70069-6PMC4327893

32. JainH, SchweitzerJW, JusticeNA. Respiratory syncytial virus infection in children. Treasure Island (FL): StatPearls Publishing, 2023.

33. White RAIII, QuakeSR, CurrK. Digital PCR provides absolute quantitation of viral load for an occult RNA virus. J Virol Methods 2012; 179:45–50.21983150 10.1016/j.jviromet.2011.09.017

34. HierholzerJC, KillingtonRA. 2-Virus isolation and quantitation. In: MahyBWJ, KangroHO, eds. Virology methods manual. London: Academic Press, 1996:25–46.

35. HoganAB, GlassK, MooreHC, AnderssenRS. Exploring the dynamics of respiratory syncytial virus (RSV) transmission in children. Theor Popul Biol 2016; 110:78–85.27155294 10.1016/j.tpb.2016.04.003

36. OtomaruH, KamigakiT, TamakiR, Transmission of respiratory syncytial virus among children under 5 years in households of rural communities, the Philippines. Open Forum Infect Dis 2019; 6:ofz045.30882012 10.1093/ofid/ofz045PMC6411217

37. PremK, CookAR, JitM. Projecting social contact matrices in 152 countries using contact surveys and demographic data. PLoS Comput Biol 2017; 13:e1005697.28898249 10.1371/journal.pcbi.1005697PMC5609774

38. HorbyP, PhamQT, HensN, Social contact patterns in Vietnam and implications for the control of infectious diseases. PLoS One 2011; 6:e16965.21347264 10.1371/journal.pone.0016965PMC3038933

39. FraserC, RileyS, AndersonRM, FergusonNM. Factors that make an infectious disease outbreak controllable. Proc Natl Acad Sci U S A 2004; 101:6146–51.15071187 10.1073/pnas.0307506101PMC395937

40. TindaleLC, StockdaleJE, CoombeM, Evidence for transmission of COVID-19 prior to symptom onset. Elife 2020; 9:e57149.32568070 10.7554/eLife.57149PMC7386904

41. MazurNI, Martinón-TorresF, BaraldiE, Lower respiratory tract infection caused by respiratory syncytial virus: current management and new therapeutics. Lancet Respir Med 2015; 3:888–900.26411809 10.1016/S2213-2600(15)00255-6
