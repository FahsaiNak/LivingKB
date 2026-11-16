# Influenza A virus infection kinetics: quantitative data and models

### Influenza A virus infection kinetics: quantitative data and models

Amber M. Smith and Alan S. Perelson∗

Influenza A virus is an important respiratory pathogen that poses a considerable threat to public health each year during seasonal epidemics and even more so when a pandemic strain emerges. Understanding the mechanisms involved in controlling an influenza infection within a host is important and could result in new and effective treatment strategies. Kinetic models of influenza viral growth and decay can summarize data and evaluate the biological parameters governing interactions between the virus and the host. Here we discuss recent viral kinetic models for influenza. We show how these models have been used to provide insight into influenza pathogenesis and treatment, and we highlight the challenges of viral kinetic analysis, including accurate model formulation, estimation of important parameters, and the collection of detailed data sets that measure multiple variables simultaneously.  2010 John Wiley & Sons, Inc. _WIREs Syst Biol Med_ 2011 3 429–445 DOI: 10.1002/wsbm.129

## INTRODUCTION

InfluenzadisseminationA virusof theinfectionvirus inis thecharacterizedairways andby by rapid viral replication followed by complex interactions with the immune system.1,2 The mechanisms driving the virulence of pathogenic influenza strains and their interaction with the immune system are poorly understood.1,2 Identification of virus characteristics and host components crucial to virus control are important aspects that have been addressed using both theory and experiments.

Kinetic models (Box 1) describing viral infections are valuable tools that can be used to analyze experimental results and explain biological phenomena.3 The use of such quantitative models can improve the state of knowledge about influenza by making predictions about the dynamic differences in strains4,5 and the importance of immune responses.6–10 They can also be utilized to test hypotheses about antiviral mechanisms,11–14 i.e., whether antivirals prevent virus replication or infection of cells. The successfulness of these models, however, is dependent on the availability of experimental

> ∗Correspondence to: asp@lanl.gov

> Theoretical Biology and Biophysics, Los Alamos National Laboratory, Los Alamos, NM, USA DOI: 10.1002/wsbm.129

data that can be compared with model predictions. For these purposes it would be ideal if the influenza data is frequently measured, is obtained using sensitive assays, has simultaneous measurements of both virus and immune components and is representative of a natural infection.

Currently, viral titers are the most frequently used type of data in modeling influenza dynamics. Typically, virus is measured in plaque forming units (PFU) or 50% tissue culture infectious dose (TCID50), which represent infectious virus only, whereas total virus is reflected by measuring viral RNA levels. Such data has been obtained from experimental infections in the laboratory using cell culture and animals models. Although viral titers alone are not a complete representation of influenza pathogenesis, they are easily attainable and are fairly consistent over experimental systems. A recent focus on the host response to infection has resulted in an increase in model complexity and the use of immunological measurements in addition to viral titers.8,9 These data, although not always frequently measured, are most often obtained from laboratory experiments using mice because sampling in larger hosts is challenging.

Here, we review the current state of modeling influenza viral kinetics, the data currently available to parameterize these models, and discuss the future of using mathematical models in coordination with

**429**

### BOX 1

### DEFINITIONS

**Viral Kinetics:** The rate of change of virus as a function of the time postinfection.

**Kinetic Model:** A mathematical model, typically a set ordinary differential equations, that describes the viral kinetics.

**R0:** The basic reproductive ratio. Defined as the number of infected cells that are produced by a single infected cell at the initiation of infection.

quantitative data. We focus on the model formulations, the techniques involved in analyzing such models, and the fundamental questions pertaining to influenza infection dynamics.

### MODELING INFLUENZA KINETICS

In humans, influenza A virus usually causes an acute and self-limiting infection. As a short-lived infection with an incubation period of ∼2 days, an infectious period of 4–7 days and, in the vast majority of cases, confinement to the respiratory tract,1 studying influenza infections with mathematical models has been difficult because the dynamics are rapid and complex. It is unclear what mechanisms are responsible for controlling viral growth resulting in the viral titer reaching a peak (3–4 days postinfection) and then declining leading to eventual infection resolution (usually within 10 days).

Remarkably, modeling studies of _in vivo_ infections have successfully shown that it is possible to exclude innate and adaptive immune system responses and still effectively describe the viral titer dynamics.5,11,13 Similarly, models have successfully described _in vitro_ viral titer dynamics while excluding the effect of innate immune responses.4,12,15 In these models, depletion of susceptible target cells (e.g., epithelial cells) can result in the decline of virus. There is evidence _in vitro_ suggesting that, with a multiplicity of infection of 0.025, up to 80% of cells become infected within 24 h15 with few viable cells remaining after 3–4 days.15,16 However, _in vivo_ , complete destruction of the entire respiratory is not evident.10 This supports the idea that immune regulation may play a large role in controlling viral growth.7,9,10 Nevertheless, models involving only target cell limitation agree well with much of the available viral titer data.5,11–13,15 Thus, it is currently unclear if more model complexity is necessary to fully

explain the course of viral load changes during an experimental influenza infection.

The mathematical approaches to modeling influenza infections within a host most often use systems of ordinary differential equations4–13,15,17–19 but agent-based, cellular automaton, and partial differential equation models have also been implemented.14,20,21 Significant effort has been invested in the development and parameterization of these models. Models constructed with mild complexity and the ability to accurately estimate parameters have proven useful, particularly when analytical solutions that facilitate interpretation of the time scales and rates of viral growth and decay can be derived.22 For this reason, simple models that can be readily analyzed are used, although more complex models that may have more than 10 equations and more than 50 parameters have been developed to provide a comprehensive description.6,8,9,17 For these complex models, analysis has been limited to simulation6,8,17 and only in one case parameter estimation has been done.9

Regardless of complexity, influenza model formulations thus far have attempted to increase the knowledge of the viral life cycle,23 the differences in pathogenicity of influenza strains,5 and the mechanisms and efficacy of antiviral treatment.11–14 They have highlighted aspects of influenza biology, such as viral growth rates and loss of infectivity, and have resulted in estimates of the death rate of infected cells, the half-life of infectious viral particles, and the basic reproductive number, _R_ 0, characterizing the spread of virus during early infection.5,9–13,15

### VIRUS CONTROL BY TARGET CELL LIMITATION

In a classic viral dynamic model, first derived to study HIV (summarized in Refs 3,24 and 25), cells that are susceptible to infection (i.e., target cells, _T_ ) become infected upon interaction with infectious viral particles, _V_ , according to the law of mass action at rate _βTV_ , where _β_ is the infection rate constant. Target cells have a constant supply rate, _s_ , and natural death rate, _d_ . Virus is produced at rate _p_ per infected cell, _I_ , and is cleared at rate _c_ per virion, which corresponds to a half-life _t_ 1 _/_ 2 = ln(2) _/c_ . An infected cell has an average lifespan of 1 _/δ_ , where _δ_ is the death rate of infected cells, and thus produces an average of _N_ = _p/δ_ virions during its lifetime. Figure 1a shows a schematic diagram of these dynamics and the associated equations are given in Box 2.

For influenza virus, the classic model has been modified to provide a more accurate representation of the infection dynamics. First, because influenza

**430**

(a)Source Death Virus clearanceClassicratemodelVirusVTargetcellsTVirus productionrateInfectedcellsInfection rate IInfected celldeath rate(b) Virus clearance  Acuterate infectionTargetcells c Virus modelVTpVirus productionrateb Infectedcells in Productively-eclipse infectedInfection phase I1 k cellsrate I2Eclipse phaserate d Infected celldeath rate<!-- End of picture text -->

**FIGURE 1** | Schematic diagram of the viral dynamics models. (a) Classic model of viral dynamics. Target cells (T) are supplied at constant rate s and die at rate d per day. These cells become infected at rate _β_ V per day. Free virions are produced from infected cells (I) at a rate p and are removed at a rate c. Infected cells are lost at a rate _δ_ . (b) Acute virus infection model modified from the classic model. Target cell regeneration and death are not included. Infected cells were split into two classes, I1 and I2, where virus production initially undergoes an eclipse phase (k).

dynamics are rapid (lasting approximately 7–10 days), including regeneration and natural death of these target cells, which have longer time scales, has little effect on the dynamics7,11 and are typically excluded ( _s_ = 0, _d_ = 0).

Second, the eclipse phase, i.e., the time it takes for viral production to begin after initially becoming infected, is missing from the classic model, although it was added in later HIV models.26,27 The eclipse phase can be incorporated into models by including a second class of infected cells ( _I_ 1) that are in the eclipse phase and cannot yet produce virus. In one class of models, there is a transition of cells in the eclipse

phase ( _I_ 1) to a productive state ( _I_ 2) at rate _k_ . This model, shown schematically in Figure 1b and given by the equations in Box 2, simplifies matters and assumes that no cell death occurs before the initiation of virus production. In other classes of influenza models, the time spent in the eclipse phase is described by either a fixed or distributed delay,12,15,18 as has been done in HIV modeling.26,27

In general, including the eclipse phase does not change the model behavior and may not be statistically justifiable because the number of parameters is increased, but parameter estimates made by fitting the model to data enter more biologically realistic ranges11,12 and growth kinetics are more accurate22 when taking into account these dynamics.

Third, the virus lost from entry into cells is typically excluded in viral kinetic models because this is usually a negligible amount of virus compared with the amount lost by other processes such as phagocytosis and mucociliary clearance. However, in cell culture, this is not the case.12,15 Furthermore, particularly in influenza infection, it is typical to measure only infectious virus. Therefore, loss of viral infectivity can be modeled as clearance of infectious virus. Parameters estimated using viral titers from infection of Madin Darby canine kidney (MDCK) cells _in vitro_ suggested that the loss of viral infectivity ( _c_ = 0 _._ 1 h−1 ) is much smaller than the loss of virus from cell entry ( _βT_ 0 = 5 _._ 0 h−1 ).12 Thus, in this system where only infectious virus was modeled, an extra term (− _γ TV_ ) was added to the virus equation in Box 2, such that d _V/_ d _t_ = _pI_ − _cV_ − _γ TV_ , because the viral entry dynamics could not be neglected.12 Here, _γ_ is the adsorption rate of virus, which we expect to be greater than the infection rate ( _β_ ) because it may take more than one infectious viral particle to infect a single cell. Even though model fits were better, _γ_ was less than _β_ when estimated by data fitting.12 The issue of why _γ_ was less than _β_ has yet to be fully resolved, but one possible explanation proposed by Beauchemin et al.12 was that the number of infectious virions counted by the plaque assay, _V_ , was an underestimate of the true number, _V_ real. They showed that changing variables from _V_ to _V_ real = _ζ V_ , with _ζ <_ 1, and rewriting the model equations could resolve the paradox. Other solutions, although nonmechanistic, are to enforce _βT_ 0 _< c_ and exclude the _γ TV_ term,5 fix the value of _γ /β_15 or constrain it to be ≥1.

Characterizing influenza infection kinetics using data fitting and models to estimate parameters is a useful technique, but obtaining an accurate model in which all parameters are identifiable is challenging. The target cell limited model (Box 2) has four

**431**

### BOX 2

### MODELING TARGET CELL LIMITATION

A classic model of viral dynamics, which includes target cells ( _T_ ), infected cells ( _I_ ), and virus ( _V_ ) (parameters defined in the text), is described by the equations:

Assuming that target cells ( _T_ ) are limited and become depleted during an acute influenza infection ( _s_ = _d_ = 0) and including the eclipse phase dynamics (splitting infected cells into two classes, _I_ 1 and _I_ 2), the viral kinetics are described by the following equations (parameters defined in the text).11 These equations have been used to estimate parameters by fitting the equations to viral titers from experimental influenza infections.5,11–13

10 1010 810 8 d T10 6 d t = − βTVNumerical(2) using parametersolution ofvaluesEq. 10 4 10 6 d I 1and viral titer data (boxes) 10 2 10 4 d t =  βTV − kI 1from a human infected d I 2with influenza. 11 10 0 10 2 d t =  kI 1 − δI 2 (2)10 −210 0 d V0 1 2 3 4 5 6 7 8d t =  pI  − cVTime (days)Target cells-1Viral titer, (TCID)mL50<!-- End of picture text -->

Initially, _T_ is relatively constant as virus enters an exponential growth phase that is described by _V_ ( _t_ ) = _α_ 1e_λt_ , where _λ_ is a complex combination of parameters.22 As the viral growth slows and peaks, target cells are rapidly depleted causing viral decay and eventual infection resolution. Around the peak, _V_ ( _t_ ) = _α_ 2e−_δt_ + _α_ 3e−_ct_ + _α_ 4e−_kt_ , followed by a phase of decay according to the law e−_δt_ .22 The rates of virus rise and fall ( _λ_ and _δ_ , respectively) can also be calculated by fitting lines to the phases of viral growth and decay.5,14,22

10 8 10 810 6 10 610 4 10 410 2 10 2t1 t210 0 10 00 1 2 3 4 5 6 7 80 1 2 3 4 5 6 7 8Time (days)Time (days)-1Viral titer, (TCID)mL50  -1Viral titer, (TCID)mL50<!-- End of picture text -->

Comparison of the fit (circles) to viral titer data (boxes) from a human infected with influenza11 and the approximate solution to Eq. (2).22 The viral growth phase (red) lasts for _t_ 1 days and the viral decay phase (blue) begins at _t_ 2 days.22 (Reprinted with permission from Ref 22. Copyright 2010 Springer Science + Business Media).

Log-linear fits22 to viral titer data (boxes) from a human infected with influenza.11 Titers during days 1–3 were considered part of the initial viral growth phase, and titers during days 4–7 as part of the viral decay phase.22 (Reprinted with permission from Ref 22. Copyright 2010 Springer Science + Business Media).

**432**

equations and seven parameters ( _β_ , _p_ , _c_ , _δ_ , _k_ , the initial viral inoculum, _V_ 0, and the initial target cell density, _T_ 0) for which nonlinear least squares or the maximum likelihood analog are the most frequently used methods to establish parameter values. However, not all parameters are identifiable5,10,28 and it has been necessary to fix some parameters (e.g., the eclipse phase parameter, _k_ ) or restrict the ratios of parameters (e.g., _βT_ 0 _< c_ ) to ensure they take on biologically relevant values. Additionally, it has been shown that the initial target cell density, _T_ 0, and the rate of virus production, _p_ , appear in the model solution only as a product, _pT_ 0, and, hence, only one of these parameters can be estimated.9,28 Most often, _T_ 0 is fixed and _p_ is estimated.5,10–13

Another difficulty in estimating the parameters characterizing an influenza infection is the variety of experimental systems and virus strains used in various studies. For example, the data used to parameterize models has come from humans infected with influenza virus strains A/Hong Kong/123/77 (H1N1)11,29 or A/Texas/91 (H1N1),13,30 Welsh ponies infected with influenza A/equine/Kildare/89 (H3N8) virus,10,31 BALB/cJ mice infected with influenza A/Puerto Rico/8/34 (H1N1) virus5,7,32 or a variant expressing the 1918 PB1-F2 protein,5 C57BL/6 mice infected with influenza A/Hong Kong/X31 (H3N2) virus,9 and MDCK cells infected _in vitro_ with influenza A/Albany/1/98 (H3N2) virus,12 influenza A/Puerto Rico/8/34 (H1N1),4 influenza A/Wisconsin/67/2005 (H3N2),4 or equine influenza virus strain A/equine/Newmarket/1/93 (H3N8).15 The existing data suggest that parameter estimates drawn from certain systems are strain and cell-type specific and cannot be generalized to all influenza infections (Table 1).

The estimates of the infected cell lifespan are an example of this, where estimated values have varied depending on the type of data used and the strain of influenza. Cells in the productively infected state were estimated to have a lifespan of 5 h in an experimental human infection,11 13 h in cell culture,12 and 16 h for one influenza strain and 27 h for another in mice.5 Furthermore, in addition to possibly inducing cell death at different rates, influenza viruses (e.g., H1N1 vs H3N2) may differ in their rates of infection. The rate of virus production may also be different depending on the virus strain but also dependent on the cell type (e.g., MDCK cells vs A549 cells).

To aid in the identification of model parameters, analysis of the model equations has been useful (Box 2). Approximate solutions of Eq. (2) in Box 2 have elucidated the contributions of parameters to the initial viral growth rate and the decay rate of viral

titers in the recovery phase.22 Early in the infection, many of the parameters influence the dynamics, but viral decay is described by the infected cell death rate ( _δ_ ) when it is much smaller than the rates of viral clearance ( _c_ ) and eclipse phase transition ( _k_ ),22 as it is thought to be _in vivo_ . _In vitro_ , however, the immune response is absent and, hence, _c_ may be much less than _δ_ . This implies that, in such circumstances, viral decay is determined by the rate of viral clearance. From this, a value for _δ_ (or _c_ , _in vitro_ ) can be easily found by fitting a line to the decay of log viral titers in the recovery phase (typically beginning on 3 days postinoculation), which reduces the number of parameter that need to be fitted. _In vivo_ , quantitative measurements of the number of infected cells or the number of dead cells as a result of virus infection are difficult to obtain, and thus direct measurements of _δ_ have not been obtained. However, some data does exist,4,10,32 and a few models have incorporated this type of data.4,7,10

Furthermore, studying influenza dynamics _in vitro_ has strengthened the understanding of viral production and clearance rates in the absence of an immune response. For example, the loss of infectious virus due to an infectivity loss was examined by incubating virus in cell culture media in the absence of cells and then evaluating the amount of infectious virus, measured by plaque assay, at various times. The amount of infectious virus decayed with time, yielding an estimated viral infectivity half-life of 6.6 h for influenza A/Albany/1/98 (H3N2) virus.12 The clearance rate of infectious virus within a host can be expected to have an even shorter half-life, on average, because virus can be lost by cell entry and by immune-mediated mechanisms. For instance, in a murine model, the infectious virus half-life of influenza A/Puerto Rico/8/34 (H1N1) was 0.6 h,5 which is substantially shorter than 6.6 h.

Understanding the differences in pathogenicity of virus strains is an important aspect of influenza biology. Modeling influenza kinetics using the target cell limited model (Box 2) played an integral role in teasing apart the differences and potential mechanisms of a virulent influenza strain compared to a less pathogenic one.5 In this case, an analysis of two influenza viruses that differed only in the PB1-F2 protein that they express was performed. In one virus, the PB1-F2 was from the 1918 pandemic strain A/Brevig Mission/1/1918 (H1N1), whereas the other was the natural PB1-F2 of influenza A/Puerto Rico/8/34 (H1N1). The PB1-F2 protein is thought to increase inflammation and contribute to viral virulence,33–36 and the variant carrying the 1918 PB1-F2 was expected to be more virulent.33,35 Fitting the model showed a significant difference in the

**433**

|T0Cells|4_._0×108∗4_._0×108∗|Cells|3_._5×1011∗Cells|7_._0×109∗1_._0×107∗|1_._0×107∗|Cells|5_._8×105|Cells mL−1|6_._7×106∗|2–3×105∗|2–3×105∗|2–3×105∗|1_._2×106∗|r infected cell (_p_),|
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
|k (_τ_)Day−1|4.0—|Day−1|2.0∗Day−1|4.0∗4.0∗|4.0∗|Day−1|—|Day−1(h)|4.0|(8.5)|(7.0)|(6.0)|(12.0)|viral release rate pe|
|_δ_Day−1|5.21.3|Day−1|2.0∗Day−1|2.0∗0.9|1.5|Day−1|0.6|Day−1|1.9|13.4|0.7|0.7|6.2|nfected cells (_δ_),|
|cDay−1|5.23.0|Day−1|5.2∗Day−1|10.0∗28.4|9.2|Day−1|4.2|Day−1|2.5∗|0.3|13.2|2.6|0.2|of productively ii  are given.|
|pTCID50cell−1day−1|4_._6×10−21_._1×10−5|RNA mL−1cell−1day−1|1_._4×10−5TCID50cell−1day−1|1.025.1|72.8|EID50cell−1day−1|100∗|Day−1|1_._9×100|1_._7×101|5_._7×103|3_._8×102|1_._2×104|nstant (_β_), death rate _k_or_τ_ for fixed delays)|
|_β_TCID50−1mLday−1|3_._2×10−56_._3×10−2|RNA−1mLday−1|1_._4×10−4TCID50−1mLday−1|1_._9×10−72_._8×10−6|9_._1×10−7|EID50−1mLday−1|2_._4×10−6|mL day−1|5_._5×10−5|3_._1×10−4|2_._4×10−6|9_._1×10−6|3_._4×10−2|r (_V_0), infection rate cocells to produce virus (lls mL−1.|
|V0TCID50mL−1|7_._5×10−21_._0×10−5|RNA mL−1|0.32TCID50mL−1|4_._0×1042_._0×100|2_._6×10−1|EID50mL−1|1473|mL−1|0∗†|N/A|N/A|N/A|2_._6×107∗|of the initial viral titesition rate for infectedIn this case,_I_0 =6_._7ce|
|References|1113||10|75|5||9||12|4|4|4|15|, the best fit estimate ells (_T_0), and the tranulate the cell culture.|
|Experimental systemHuman|A/Hong Kong/123/77 (H1N1)A/Texas/91 (H1N1)|Horse|A/equine/Kildare/89 (H3N8)Mouse|A/Puerto Rico/8/34 (H1N1)A/Puerto Rico/8/34 (H1N1)|PR8-PB1-F2(1918)||A/Hong Kong/X31 (H3N2)|Cell Culture|A/Albany/1/98 (H3N2)|A/Puerto Rico/8/34 (H1N1) NIBSC|A/Puerto Rico/8/34 (H1N1) RKI|A/Wisconsin/67/2005 (H3N2)|A/equine/Newmarket/1/93 (H3N8)|For each virus strain and experimental systemclearance rate (_c_), the initial number of target c∗Parameters that were fixed.†Cells preinfected with virus were used to inoc|

**434**

kinetics of the two infections with the most notable influences of PB1-F2 on the viral replication rate ( _p_ ) and the infected cell death rate ( _δ_ ).5

### VIRUS CONTROL BY HOST IMMUNE RESPONSES

The limitation in viral growth that defines the viral titer peak may be controlled by innate immunity rather than by loss of target cells. Furthermore, adaptive immunity contributes to the eradication of virus,37 as virus can persist for long periods in immunocompromised hosts.38 Using both _in vitro_ and _in vivo_ experimental systems can provide information about the efficiency of a host’s immune response at controlling influenza infection. However, only comparing viral titer measurements from these systems gives no indication about adaptive immune responses versus innate immune responses. Therefore, quantitative measurements of immunological components are necessary to evaluate individual contributions of the host response.

One difficulty of this approach, however, is the limited availability of such kinetic data in coordination with viral titers. Early models focused on developing a comprehensive view of immune response dynamics but did not incorporate sufficient data to validate the models.6,17 More recent modeling efforts have examined these host responses by using data from experimental infections in horses10,31 and in mice.7–9,39

### Innate Immune Control

During primary influenza infection, the release of proinflammatory cytokines by antigen presenting cells and the infected lung epithelium initiates the innate immune response.40 In particular, the type I interferons, interferon alpha and beta (IFN- _α_ and IFN- _β_ ), are thought to play a major role in limiting viral replication by interacting with susceptible cells and rendering them ‘resistant’ to infection.32,41,42 This effectively prevents virus from establishing a productive infection within the cell and is thought to allow time for the adaptive immune system to respond and clear the virus.43 These antiviral effects have been explored with Eq. (2) in Box 27,11,44 and in a more complicated extension of this model.10

Interferon levels begin to rise shortly after virus becomes detectable and correlate well with viral replication.32 The time lag that occurs between the initiation of an influenza infection and the appearance of IFN has been modeled with the equation d _F/_ d _t_ = _ηI_ ( _t_ − _τ_ ) − _αF_ , where _η_ is the IFN production rate,

_α_ is the IFN decay rate, and _τ_ is a time delay (Box 3). Because IFN can reduce viral replication in an infected cell,45 the rate of viral production in the presence of IFN has been modeled as _p_ = _p_ˆ _/_ (1 + _ε_ 1 _F_ ). The rate that cells in the eclipse phase begin virus production ( _k_ ) may also be altered and was accounted for by redefining this parameter, _k_ = _k_ˆ _/_ (1 + _ε_ 2 _F_ ). The efficiency of these interferon effects is reflected by the parameters _ε_ 1 and _ε_ 2.11

Estimating these parameters is difficult because obtaining well-characterized IFN kinetics in the lungs is challenging, especially in human infections. Thus, incorporating the dynamics of IFN into Eq. (2) in Box 2, which increases the number of parameters, could not be statistically justified in one model given the lack of supporting data.11 However, including these dynamics could explain a potential biphasic increase or plateau of titers during the viral decay phase.11

Because IFN- _α_ is produced not only by infected cells but also by cells such as plasmacytoid dendritic cells,46 it was assumed in one model (Box 3) that the rate of IFN production was proportional to the amount of free virus rather than to infected cells.7 Interestingly, comparing this model to IFN measurements from influenza infected mice,32 it was necessary to enforce a decrease in interferon concentration on day 5 by setting the production rate to zero (i.e., _ω_ = 0) because this cytokine disappeared even when viral titers remained at high levels.7

Another way to model the effects of IFN is to explicitly consider cells that enter an antiviral state, in which they are refractory to infection (Box 3).6,10,44 Simultaneously fitting the model to viral titers, IFN concentrations and death of infected cells in horses experimentally infected with the equine influenza31 suggested that the contribution of the innate immune response in viral control outweighed the effects of target cell limitation in this system.10

### Adaptive Immune Control

Adaptive immune responses to influenza, involving B cells and T cells, are thought to dictate the decrease and eventual clearance of virus,37,47 particularly in individuals previously exposed to influenza.48 In addition to their antiviral effects, type I interferons stimulate effector cells, such as natural killer cells and cytotoxic T lymphocytes (CTLs), that destroy influenza infected epithelial cells.37,42 Virus-specific B cells and plasma cells, on the other hand, produce antibodies that can neutralize the virus and reduce its infectivity (anti-HA antibodies) or reduce viral levels (anti-NA antibodies),49 possibly by reducing virus release from infected cells.

**435**

### BOX 3

### MODELING THE EFFECTS OF INTERFERON

The effect that interferon ( _F_ ) has during a viral infection can be described by modifying Eq. (2) in Box 2 to account for the reduction in the rates of virus production ( _p_ ) and of cells entering a productively infected state ( _k_ ) in the presence of interferon.11 This model was fit to viral titer data from humans experimentally infected with influenza29 and was able to reproduce the bimodal titers observed in several patients11 :

10 810 610 410 2 d Fd t =  ηI ( t  − τ ) − αF (3)10 0 p ˆ k ˆp  = k  =10 −2 (1 +  ε 1 F ) , (1 +  ε 2 F )10 −40 1 2 3 4 5 6 7 8Time (days)was proportional to the amount of virus present 7,44 :d Fd t =  ωV − αF (4)-1Viral titer, (TCID) & IFNmL50<!-- End of picture text -->

Numerical solution (virus-black, IFN-blue) of Eq. (2)–(3) using parameter values and viral titer data (boxes) from a human infected with influenza.11

Other authors assumed the rate of IFN production was proportional to the amount of virus present7,44 :

The interferon response has also been modeled by explicitly including the dynamics of cells that become resistant to infection in the presence of interferon.6,10,44 Saenz et al.10 used six classes of cells [target cells ( _T_ ), two classes of latently infected cells ( _E_ 1, _E_ 2), prerefractory cells ( _W_ ), refractory cells ( _R_ ), and productively infected cells ( _I_ )], virus ( _V_ ), and interferon ( _F_ ). Interferon was assumed to be secreted by productively infected cells at a constant rate _q_ and by cells in the eclipse phase at a constant rate _nq_ . Production of interferon was assumed to render target cells resistant to infection at a rate _φF_ but only after they spend an average time 1 _/a_ in the prerefractory state, where they can be infected at the reduced rate _mβV_10 :

Simultaneously fitting Eq. (5) to viral loads [RNA copies mL−1 nasal secretion (NS)] and interferon concentrations in the nasal washes of a Welsh pony experimentally infected with influenza.10 (Reprinted with permission from Ref 10. Copyright 2010 American Society of Microbiology).

**436**

Including components of the adaptive response such as these to influenza models increases their complexity and requires sufficient data to support such a model. However, even with well-characterized data, a large number of model parameters may not be identifiable. In this case, simulating the equations with biologically plausible parameter values may be the only option.6,8,17

Less complicated models can still be useful for teasing apart the effects that adaptive immunity has on viral kinetics (Box 4). In several instances, modeling efforts have been focused on the CTL response,7,19,39,44 which in one study in mice was shown to begin increasing around day 5 after inoculation, to peak around 10 days and to return to a baseline level around 20 days postinfection.9 Each of the models suggested that the CTL response plays an important role in complete viral clearance. While CTLs have effects on infected cells, which in turn affects virus concentrations, antibodies have direct effects on free virus. The antibody response is important to consider because efficient removal of virus without damaging the respiratory tract, as with CTL killing of cells, is ideal. In mice, virus-specific antibodies begin increasing around 5 days after inoculation which is followed by a peak in IgM level around 8–10 days and in IgG levels around 25 days and eventual decay.9 The dynamics of antibody ( _A_ ), as measured in mice infected with A/Puerto Rico/8/34 (H1N1),32 were modeled in combination with the effects of the innate response (i.e., IFN) (Box 4). While the model fit the data well, replacing the antibody response with the CTL response resulted in fits that were equally as good.7 Therefore, additional data would be necessary to distinguish the contributions of these two responses to viral clearance.

Detailed models of the immune response to influenza virus infection highlight three important components: the effects of interferon (i.e., the removal of target cells available for infection), the effects of cellular immunity (i.e., the killing of infected cells), and the effects of antibodies (i.e., the effective virus concentration is reduced).6,8,9 Incorporation of the dynamics of antigen presenting cells, such as dendritic cells, has also been done.6,8 Only one study, however, used quantitative data from a large number of mice, in which virus, CD8 T cells, and antibody (both IgG and IgM) were all measured and combined with a detailed model. By doing so, model parameters could be estimated and the effects of the CTL response on reducing infected cell half-life and of antibody on increasing infectious virus loss were quantitatively assessed.9

### INFLUENZA KINETICS IN RESPONSE TO ANTIVIRALS

Influenza antiviral agents are used therapeutically and prophylactically to prevent individuals who are exposed from acquiring the virus, to reduce the severity of infection, and to limit virus transmission to others who are susceptible. Two classes of antiviral drugs are currently approved for treatment of influenza50 : the adamantanes (amantadine and rimantadine) and the neuraminidase inhibitors (NIs, oseltamivir and zanamivir) (reviewed in Refs 51–53). Viral resistance is prevalent with use of both classes of drugs, although resistance to the adamantanes is more common particularly when used therapeutically rather than prophylactically.54

Adamantanes reduce the ability of the virus to infect cells by blocking the activity of the M2 protein ion channel which has been modeled by reducing _β_ by (1 − _ε_ ( _t_ )), where _ε_ ( _t_ ) represents the effectiveness of the drug and may not be constant due to the pharmacokinetic and pharmacodynamic effects of the drug (Box 5). Fitting Eq. (2) in Box 1 to viral titers obtained in the presence of amantadine resulted in the estimate that this drug may at best only be 74% efficacious _in vitro_ with the low efficacy most likely due to rapid development of drug resistance.12

To analyze the effects of giving the antiviral drug oseltamivir, which blocks the release of virus from infected cells, the viral production rate ( _p_ ) is altered (Box 5). With _p_ multiplied by (1 − _ε_ NI), where _ε_ NI is the efficacy of the drug (e.g., _ε_ NI = 1 implies 100% effectiveness), the model was fitted to viral titers in patients post-treatment (the antiviral was administered early, 26 or 32 h postinoculation, or late, 50 h postinoculation)30 . With this data, the drug was estimated to stop 97–99% of viral production in humans infected with influenza A/Hong Kong/123/77 (H1N1) virus.11

The emergence of drug-resistant virus can alter infection dynamics. To model this scenario (Box 5), the virus population can be split into two classes: virions that are sensitive to the drug ( _V_ s) and virions that are resistant to the drug ( _V_ r). Mutations leading to resistant virus typically have an associated fitness cost such that either virus production ( _p_ ) is lowered or the infection rate ( _β_ ) is lowered.13 Examining the properties of resistant strains, such as the differences in viral titers and in plaque size and growth velocity, has also been done using modeling approaches.14 To do this, Holder and Beauchemin14 developed a partial differential equation model to examine plaque growth of an NI-resistant strain versus a wildtype strain,14 and the approximate solutions of the target cell limited model22 were used to examine the

**437**

### BOX 4

### MODELING THE EFFECTS OF ADAPTIVE IMMUNITY

Cytotoxic T lymphocytes (CTLs, _Z_ ) respond during an influenza infection and kill infected cells ( _I_ ). One model, which was utilized to compare infection dynamics in normal and T-cell deficient mice, excluded viral dynamics (i.e., no _V_ equation) but assumed that cells became infected at rate _βTI_ . The CTLs ( _Z_ ) were assumed to decay at rate _b_ and be recruited proportional to infected cells ( _I_ ) at rate _ν_ . When CTLs encounter an infected cell, the infected cell is killed at rate _r_39 :

A similar model also included the dynamics of infected cells that are in complexes with CTLs, _J_ , and assumed that the expansion rate of CTLs, was given by a function _ν_ ( _Z_ , _I_ , _J_ )19 :

In the presence of virus-specific antibody ( _A_ ), the virus can be neutralized and effectively removed from circulation. In this model, both the innate (i.e., IFN ( _F_ )) and the adaptive (i.e., antibody (A)) immune responses, and the dynamics of cell death ( _D_ ) were integrated. Antibody production was assumed to occur at rate _f_ proportional to the amount of virus present and decay at rate _h_ . Antibody-mediated clearance of virus was assumed to occur at rate _κ_ and follow the law of mass action, _κVA_7 :

In more complicated models of influenza kinetics, several components of the adaptive immune response have been considered.6,8,9,17 In one of these models,9 sufficient data was available for estimation of parameters:

7Fits of the model in Ref 9 6to data [viral titers (not 5 10shown), CD8 T cells, IgG and4IgM (not shown)] collectedfrom experimentally infected 3 5mice. 9 (Reprinted with per- 2mission from Ref 9. Copy-1right 2010 American Societyof Microbiology). 0 00 20 40 60 80 0 20 40 60 80Time (days) Time (days)-12IgG (pg mL) 10×4CD8+T cells 10×<!-- End of picture text -->

**438**

### BOX 5

### MODELING ANTIVIRAL TREATMENT

The two antiviral drugs approved for treatment of influenza virus infections are neuraminidase inhibitors and a adamantanes:

**Neuraminidase inhibitors (NIs):** When NIs are given, they are assumed to reduce the rate of viral production, _p_ , from infected cells with efficacy _ε_ NI, with _ε_ NI = 1 corresponding to 100% effectiveness11,13 :

**Adamantanes:** When adamantane antiviral drugs are given, they are assumed to reduce the rate of cell infection, _β_ , with efficacy _εA_12 :

The drug efficacy may be dependent on the pharmacodynamic effect of the drug. This can be described by _ε_ ( _t_ ), where _εmax_ is the maximal drug effect, _D_ ( _t_ ) is drug concentration at time _t_ , IC50 is the half-maximal inhibitory drug concentration, and _n_ is the Hill coefficient characterizing the steepness of the response110 :

Drug-resistant strains can emerge during treatment of influenza infections and may influence viral dynamics. To model this, viruses can be classified as either sensitive ( _V_ s) or resistant ( _V_ r) to the drug, where a fitness cost ( _σ_ ) is associated with the mutations ( _µ_ ) that lead to resistance13 :

Fits of Eq. (12)13 to viral titer data from humans infected with influenza that were either given no treatment (blue) or antiviral treatment early (29 h, red) or late (50 h, green).30 Total virus ( _V_ s+ _V_ r) − solid lines, Resistant virus ( _V_ r) − dashed lines. (Reprinted with permission from Ref 13. Copyright 2007).

10 310 110 −10 1 2 3 4 5 6 7Days postinfectionViral titer<!-- End of picture text -->

**439**

viral titers of the resistant and sensitive strains in cell culture.14

To reduce the effects that drug-resistant mutations have on viral dynamics during treatment, combination therapy can be used. The scenario was examined with a model, which assumed the effects of each drug were additive, and indicated that patients could benefit from treatment with both an amantadine and a neuraminidase inhibitor.8

In practice, antiviral drugs need to be given within the first 48 h of infection for maximum results.55 Indeed, the viral growth phase in influenza infected patients was estimated to last between 30 and 63 h,22 which was found to be similar in mice.5 At the point when viral growth significantly slows and a peak is reached, any drug-induced changes in the production of virus is predicted to have minimal effects.11

### CONCLUDING REMARKS

In the last 5 years, new kinetic models for influenza A virus infection driven by quantitative data from experimental infections have been developed. The number of these models has increased significantly in the last 2 years, which has led to an array of models being in the literature with varying complexity.4–15,17–21 Although controversy still exists about the necessity of including immune responses to describe influenza viral dynamics, kinetic analyzes have provided a way to investigate the properties of viral growth and decay and give insights into the control mechanisms involved in combating influenza infection. One general difficulty in developing, validating, and refining within-host influenza models is the lack of available data detailing immune kinetics and epithelial cell pathology, particularly for a natural infection.

An abundance of influenza viral load data exists (for example Refs 56–68) some of which has been used in modeling studies,4,5,7,9–15,18 but analyzing only this type of data may result in exclusion of important dynamics. For example, a recent study comparing influenza infections in aged and adult mice66 and another comparing influenza strains34 suggest that lung immunopathology, rather than viral load, is a better indicator of disease severity.

One type of data that is easily attainable and offers a new perspective into the characteristics of an infection is the assigning of a symptom score throughout the infection, which provides insight into how sick a host is. Data of this sort, which has been recorded in mice66 and in humans (see Ref 56 and references therein), indicates the extent to which

cytokines (e.g., TNF- _α_ ) are involved in pathogenesis because lung immunopathology is strongly correlated with increased cytokine production.69,70

Furthermore, increased viral replication, increased numbers of alveolar macrophages (AMs) and neutrophils, and elevated cytokines and chemokines have all been associated with influenza lethality (reviewed in Ref 71). While some cytokine data does exist (for example Refs 31,66,70,72–83) these molecules are typically excluded from models because their effects on virus concentrations are indirect. Fewer data sets contain measurements of cells involved in the innate immune response, like macrophages and neutrophils,66,78,82,84–87 and the effects of these cells have not been incorporated into influenza models. However, these cells may have a crucial role in viral control and clearance, particularly because higher viral titers are observed when AMs and, to a lesser extent, neutrophils are absent.59,78,85–88

Alveolar macrophages may have another role in influenza infections that could be investigated using a mathematical model. These cells can be infected by influenza virus,84,89–94 but it is unclear if the infection is productive (i.e., if infectious virus is produced within and released by AMs) and how much the infection of these cells contribute to the overall dynamics of the infection. That is, it may be of importance to understand whether the virus infection in AMs acts as a sink or a source for free virus.

An additional source of virus, such as from infected AMs, could explain the plateau, or potential second peak, in viral titers observed in some experimental infections during the recovery phase of infection (usually between days 5 and 7).29,70,95–101 One explanation of this phenomena came from a model which suggested that the decreasing interferon response could allow for an increase in viral production.11 However, other circumstances that allow the virus to undergo a surge in viral titer, such as the virus migrating into new areas of the respiratory tract resulting in an increase in the number of susceptible target cells, could be evaluated with a mathematical model. Besides AMs, other cells in the lung may act as influenza target cells. Furthermore, heterogeneity among lung epithelial cells may make some cells better targets than others. The effects of multiple types of target cells could be investigated with models, as has been done in the field of HIV modeling.102

The development of influenza kinetic models and the merging of theoretical analyses with experiments has increased significantly over the past several years. So far, these models have used quantitative descriptions of infection kinetics to aid the interpretation

**440**

of experimental data and improve our understanding of viral control and treatment. The modeling techniques described here focused on viral growth, viral decay, target cell depletion, and, to some extent, the immunological involvement. However, several aspects have not yet been addressed. While the dynamics of influenza A virus have been investigated in various studies, the dynamics of influenza B virus,103 which is also an important public health threat, have not been analyzed using kinetic models. The models developed thus far also generally do not incorporate multiple compartments, such as the lung, trachea, and nasopharynx,61 that may have interesting dynamical differences. Integrating the extracellular events (e.g.,

virus production and infected cell death) with the intracellular kinetics (e.g., RNA replication and virus assembly)23 or the transmission between hosts104,105 may give insight into the various aspects of influenza pathogenicity including why some strains cause more inflammation or are more easily transmitted. As the amount of information available continues to increase with new and different data, such as imaging and microarray analysis of gene expression,106–109 old models should become more refined and new models formulated thus increasing our understanding of influenza infections and how to better treat infected hosts.

## ACKNOWLEDGMENTS

This work was done under the auspices of the U. S. Department of Energy under contract DE-AC52-06NA25396 and supported by NIH contract N0I-AI50020 and grants RR06555 and AI28433.

## REFERENCES

1. Taubenberger JK, Morens DM. The pathology of influenza virus infections. _Ann Rev Pathol_ 2008, 3: 499–522.

2. Wright PF, Neumann G, Kawaoka Y. Orthomyxoviruses. In: Knipe D, Howley P, Griffin D, Lamb R, Martin M, Roizman B, Straus S, eds. _Fields Virology_ . 5th ed. Philadelphia, PA: Lippincott/The Williams & Wilkins Co.; 2007, 1691–1740.

3. Perelson AS. Modelling viral and immune system dynamics. _Nat Rev Immunol_ 2002, 2:28–36.

4. Schulze-Horsel J, Schulze M, Agalaridis G, Genzel Y, Reichl U. Infection dynamics and virus-induced apoptosis in cell culture-based influenza vaccine production--Flow cytometry and mathematical modeling. _Vaccine_ 2009, 27:2712–2722.

5. Smith AM, Adler FR, McAuley JL, Gutenkunst RN, Ribeiro RM, McCullers JA, Perelson AS. Effect of 1918 PB1-F2 expression on influenza A virus infection kinetics. _PLoS Comput Biol_ . Submitted for publication.

6. Hancioglu B, Swigon D, Clermont G. A dynamical model of human immune response to influenza A virus infection. _J Theor Biol_ 2007, 246:70–86.

7. Handel A, Longini IM, Antia R. Towards a quantitative understanding of the within-host dynamics of influenza A infections. _J R Soc Interface_ 2010, 7: 35–47.

8. Lee HY, Topham DJ, Park SY, Hollenbaugh J, Treanor J, Mosmann TR, Jin X, Ward B, Miao H, Holden-Wiltse J, et al. Simulation and prediction of

- the adaptive immune response to influenza A virus infection. _J Virol_ 2009, 83:7151–7165.

9. Miao H, Hollenbaugh JA, Zand MS, Holden-Wiltse J, Mosmann TR, Perelson AS, Wu H, Topham DJ. Quantifying the early immune response and adaptive immune response kinetics in mice infected by influenza A virus. _J Virol_ 2010, 84:6687–6698.

10. Saenz RA, Quinlivan M, Elton D, MacRae S, Blunden AS, Mumford JA, Daly JM, Digard P, Cullinane A, Grenfell BT, et al. Dynamics of influenza virus infection and pathology. _J Virol_ 2010, 84:3974–3983.

11. Baccam P, Beauchemin C, Macken CA, Hayden FG, Perelson AS. Kinetics of influenza A virus infection in humans. _J Virol_ 2006, 80:7590–7599.

12. Beauchemin CAA, McSharry JJ, Drusano GL, Nguyen JT, Went GT, Ribeiro RM, Perelson AS. Modeling amantadine treatment of influenza A virus in vitro. _J Theor Biol_ 2008, 254:439–451.

13. Handel A, Longini IM Jr, Antia R. Neuraminidase inhibitor resistance in influenza: assessing the danger of its generation and spread. _PLoS Comput Biol_ 2007, 3:e240.

14. Holder BP, Simon P, Liao LE, Abed Y, Bouhy X, Beauchemin CAA, Boivin G. Assessing fitness of an oseltamivir-resistant seasonal A/H1N1 influenza strain using a mathematical model. _PLoS ONE._ Submitted for publication.

15. M¨ohler L, Flockerzi D, Sann H, Reichl U. Mathematical model of influenza A virus production in largescale microcarrier culture. _Biotechnol Bioeng_ 2005, 90:46–58.

**441**

16. Genzel Y, Behrendt I, K¨onig S, Sann H, Reichl U. Metabolism of MDCK cells during cell growth and influenza virus production in large-scale microcarrier culture. _Vaccine_ 2004, 22:2202–2208.

17. Bocharov GA, Romanyukha AA. Mathematical model of antiviral immune response III. Influenza A virus infection. _J Theor Biol_ 1994, 167:323–360.

18. Holder B, Beauchemin C. In-host influenza modeling and non-exponential delays. _BMC Public Health._ Submitted for publication.

19. Tridane A, Kuang Y. Modeling the interaction of cytotoxic T lymphocytes and influenza virus infected epithelial cells. _Math Biosci Eng_ 2010, 7:171–185.

20. Smith DJ, Forrest S, Ackley DH, Perelson AS. Variable efficacy of repeated annual influenza vaccination. _Proc Natl Acad Sci USA_ 1999, 96:14001–14006.

21. Beauchemin C, Samuel J, Tuszynski J. A simple cellular automaton model for influenza A viral infections. _J Theor Biol_ 2005, 232:223–234.

22. Smith AM, Adler FR, Perelson AS. An accurate twophase approximate solution to an acute viral infection model. _J Math Biol_ 2010, 60:711–726.

23. Sidorenko Y, Reichl U. Structured model of influenza virus replication in MDCK cells. _Biotechnol Bioeng_ 2004, 88:1–14.

24. Nowak MA, May R. _Virus Dynamics: Mathematical Principles of Immunology and Virology_ . New York: Oxford University Press; 2001.

25. Smith AM, Ribeiro RM. Modeling the viral dynamics of influenza A virus infection. _Crit Rev Immunol_ 2010, 30:291–298.

26. Herz AV, Bonhoeffer S, Anderson RM, May RM, Nowak MA. Viral dynamics in vivo: limitations on estimates of intracellular delay and virus decay. _Proc Natl Acad Sci USA_ 1996, 93:7247–7251.

27. Mittler JE, Sulzer B, Neumann AU, Perelson AS. Influence of delayed viral production on viral dynamics in HIV-1 infected patients. _Math Biosci_ 1998, 152: 143–163.

28. Stafford MA, Corey L, Cao Y, Daar ES, Ho DD, Perelson AS. Modeling plasma virus concentration during primary HIV infection. _J Theor Biol_ 2000, 203:285–301.

29. Murphy BR, Rennels MB, Douglas R Jr, Betts RF, Couch RB, Cate T Jr, Chanock RM, Kendal AP, Maassab HF, Suwanagool S, et al. Evaluation of influenza A/Hong Kong/123/77 (H1N1) ts-1A2 and coldadapted recombinant viruses in seronegative adult volunteers. _Infect Immun_ 1980, 29:348–355.

30. Hayden FG, Treanor JJ, Betts RF, Lobo M, Esinhart JD, Hussey EK. Safety and efficacy of the neuraminidase inhibitor GG167 in experimental human influenza. _J Am Med Assoc_ 1996, 275:295–299.

31. Quinlivan M, Nelly M, Prendergast M, Breathnach C, Horohov D, Arkins S, Chiang YW, Chu HJ, Ng T,

- Cullinane A. Pro-inflammatory and antiviral cytokine expression in vaccinated and unvaccinated horses exposed to equine influenza virus. _Vaccine_ 2007, 25:7056–7064.

32. Iwasaki T, Nozima T. Defense mechanisms against primary influenza virus infection in mice: I. The roles of interferon and neutralizing antibodies and thymus dependence of interferon and antibody production. _J Immunol_ 1977, 118:256–263.

33. Conenello GM, Zamarin D, Perrone LA, Tumpey T, Palese P. A single mutation in the PB1-F2 of H5N1 (HK/97) and 1918 influenza A viruses contributes to increased virulence. _PLoS Pathog_ 2007, 3:e141.

34. McAuley JL, Chipuk JE, Boyd KL, Van De Velde N, Green DR, McCullers JA. PB1-F2 proteins from H5N1 and 20th century pandemic influenza viruses cause immunopathology. _PLoS Pathog_ 2010, 6:680–689.

35. McAuley JL, Hornung F, Boyd KL, Smith AM, McKeon R, Bennink J, Yewdell JW, McCullers JA. Expression of the 1918 influenza A virus PB1-F2 enhances the pathogenesis of viral and secondary bacterial pneumonia. _Cell Host & Microbe_ 2007, 2:240–249.

36. Zamarin D, Ortigoza MB, Palese P. Influenza A virus PB1-F2 protein contributes to viral pathogenesis in mice. _J Virol_ 2006, 80:7976–7983.

37. Doherty PC, Topham DJ, Tripp RA, Cardin RD, Brooks JW, Stevenson PG. Effector CD4+ and CD8+ T-cell mechanisms in the control of respiratory virus infections. _Immunol Rev_ 1997, 159:105–117.

38. Centre for Disease Control and Prevention. Clinical signs and symptoms of influenza. 2010. Available at: http://www.cdc.gov/flu/professionals/acip/clinical.htm (Accessed July 19, 2010).

39. Belz GT, Wodarz D, Diaz G, Nowak MA, Doherty PC. Compromised influenza virus-specific CD8+−T-cell memory in CD4+−T-cell-deficient mice. _J Virol_ 2002, 76:12388–12393.

40. Julkunen I, Mel´en K, Nyqvist M, Pirhonen J, Sareneva T, Matikainen S. Inflammatory responses in influenza A virus infection. _Vaccine_ 2000, 19:S32–S37.

41. Garc´ ıa-Sastre A, Durbin RK, Zheng H, Palese P, Gertner R, Levy DE, Durbin JE. The role of interferon in influenza virus tissue tropism. _J Virol_ 1998, 72: 8550–8558.

42. Santoli D, Trinchieri G, Koprowski H. Cell-mediated cytotoxicity against virus-infected target cells in humans: II. Interferon induction and activation of natural killer cells. _J Immunol_ 1978, 121:532–538.

43. Price GE, Gaszewska-Mastarlarz A, Moskophidis D. The role of alpha/beta and gamma interferons in development of immunity to influenza A virus in mice. _J Virol_ 2000, 74:3996–4003.

**442**

44. Chang DB, Young CS. Simple scaling laws for influenza A rise time, duration, and severity. _J Theor Biol_ 2007, 246:621–635.

45. Neumann AU, Lam NP, Dahari H, Gretch DR, Wiley TE, Layden TJ, Perelson AS. Hepatitis C viral dynamics in vivo and the antiviral efficacy of interferontherapy. _Science_ 1998, 282:103–107.

46. Colonna M, Krug A, Cella M. Interferon-producing cells: on the front line in immune responses against pathogens. _Curr Opin Immunol_ 2002, 14:373–379.

47. Topham DJ, Doherty PC. Clearance of an influenza A virus by CD4+ T cells is inefficient in the absence of B cells. _J Virol_ 1998, 72:882–885.

48. Clements ML, Betts RF, Tierney EL, Murphy BR. Serum and nasal wash antibodies associated with resistance to experimental challenge with influenza A wild-type virus. _J Clin Microbiol_ 1986, 24:157–160.

49. Johansson BE, Bucher DJ, Kilbourne ED. Purified influenza virus hemagglutinin and neuraminidase are equivalent in stimulation of antibody response but induce contrasting types of immunity to infection. _J Virol_ 1989, 63:1239–1246.

50. Centre for Disease Control and Prevention. Interim antiviral guidance for 2008-09. 2008. http://www.cdc. gov/flu/professionals/antivirals/ (Accessed July 19, 2010).

51. De Clercq E. Antiviral agents active against influenza A viruses. _Nat Rev Drug Discov_ 2006, 5:1015–1025.

52. Gubareva LV, Kaiser L, Hayden FG. Influenza virus neuraminidase inhibitors. _Lancet_ 2000, 355:827–835.

53. Jefferson T, Demicheli V, Rivetti D, Jones M, Di Pietrantonj C, Rivetti A. Antivirals for influenza in healthy adults: systematic review. _Lancet_ 2006, 367:303–313.

54. Hayden FG, Aoki FY. Amantadine, rimantadine, and related agents, antiviral agents. In: Yu V, Meigan T, Barriere S, eds. _Antimicrobial Therapy and Vaccines_ . Baltimore, MD: Williams and Wilkins; 1999.

55. Aoki FY, Macleod MD, Paggiaro P, Carewicz O, El Sawy A, Wat C, Griffiths M, Waalberg E, Ward P. Early administration of oral oseltamivir increases the benefits of influenza treatment. _J Antimicrob Chemother_ 2003, 51:123–129.

56. Carrat F, Vergu E, Ferguson NM, Lemaitre M, Cauchemez S, Leach S, Valleron AJ. Time lines of infection and disease in human influenza: a review of volunteer challenge studies. _Am J Epidemiol_ 2008, 167:775–785.

57. Chen GL, Lamirande EW, Yang CF, Jin H, Kemble G, Subbarao K. Evaluation of replication and crossreactive antibody response of H2 influenza subtype viruses in mice and ferrets. _J Virol_ . In press.

58. Durr FE, Lindh HF. Efficacy of ribavirin against influenza virus in tissue culture and in mice. _Ann NY Acad Sci_ 2006, 255:366–371.

59. Fujisawa H. Neutrophils play an essential role in cooperation with antibody in both protection against

and recovery from pulmonary infection with influenza virus in mice. _J Virol_ 2008, 82:2772–2783.

60. Herfst S, Chutinimitkul S, Ye J, de Wit E, Munster VJ, Schrauwen EJA, Bestebroer TM, Jonges M, Meijer A, Koopmans M, et al. Introduction of virulence markers in PB2 of pandemic swine-origin influenza virus does not result in enhanced virulence or transmission. _J Virol_ 2010, 84:3752–3758.

61. Larson EW, Dominik JW, Rowberg AH, Higbee GA. Influenza virus population dynamics in the respiratory tract of experimentally infected mice. _Infect Immun_ 1976, 13:438–447.

62. McAuley JL, Zhang K, McCullers JA. The effects of influenza A virus PB1-F2 protein on polymerase activity are strain specific and do not impact pathogenesis. _J Virol_ 2010, 84:558–564.

63. Seo SH, Hoffmann E, Webster RG. Lethal H5N1 influenza viruses escape host anti-viral cytokine responses. _Nat Med_ 2002, 8:950–954.

64. Szretter KJ, Gangappa S, Belser JA, Zeng H, Chen H, Matsuoka Y, Sambhara S, Swayne DE, Tumpey TM, Katz, JM. Early control of H5N1 influenza virus replication by the type I interferon response in mice. _J Virol_ 2009, 83:5825–5834.

65. Tang X, Chong KT. Histopathology and growth kinetics of influenza viruses (H1N1 and H3N2) in the upper and lower airways of guinea pigs. _J Gen Virol_ 2009, 90:386–391.

66. Toapanta FR, Ross TM. . Impaired immune responses in the lungs of aged mice following influenza infection. _Resp Res_ 2009, 10:112.

67. Van Reeth K, Gregory V, Hay A, Pensaert M. Protection against a European H1N2 swine influenza virus in pigs previously infected with H1N1 and/or H3N2 subtypes. _Vaccine_ 2003, 21:1375–1381.

68. Zitzow LA, Rowe T, Morken T, Shieh WJ, Zaki S, Katz JM. Pathogenesis of avian influenza A (H5N1) viruses in ferrets. _J Virol_ 2002, 76:4420–4429.

69. Eccles R. Understanding the symptoms of the common cold and influenza. _Lancet Infect Dis_ 2005, 5:718–725.

70. Hayden FG, Fritz RS, Lobo MC, Alvord WG, Strober W, Straus SE. Local and systemic cytokine responses during experimental human influenza A virus infection. _J Clin Invest_ 1998, 101:643–649.

71. La Gruta NL, Kedzierska K, Stambas J, Doherty PC. A question of self-preservation: immunopathology in influenza virus infection. _Immunol Cell Biol_ 2007, 85:85–92.

72. Barb´e F, Atanasova K, Van Reeth K. Cytokines and acute phase proteins associated with acute swine influenza infection in pigs. _Vet J_ . In press.

73. Conn CA, McClellan JL, Maassab HF, Smitka CW, Majde JA, Kluger MJ. Cytokines and the acute phase response to influenza virus in mice. _Am J Physiol Reg I_ 1995, 268: R78–R84.

**443**

74. Desmet EA, Hollenbaugh JA, Sime PJ, Wright TW, Topham DJ, Sant AJ, Takimoto T, Dewhurst S. Mixed lineage kinase 3 deficiency delays viral clearance in the lung and is associated with diminished influenza-induced cytopathic effect in infected cells. _Virology_ 2010, 400:224–232.

75. Fritz RS, Hayden FG, Calfee DP, Cass LMR, Peng AW, Alvord WG, Strober W, Straus SE. Nasal cytokine and chemokine responses in experimental influenza A virus infection: results of a placebocontrolled trial of intravenous zanamivir treatment. _J Infect Dis_ 1999, 180:586–593.

76. Grebe KM, Takeda K, Hickman HD, Bailey AM, Embry AC, Bennink JR, Yewdell JW. Cutting edge: Sympathetic nervous system increases proinflammatory cytokines and exacerbates influenza A virus pathogenesis. _J Immunol_ 2010, 184:540–544.

77. Hennet T, Ziltener HJ, Frei K, Peterhans E. A kinetic study of immune mediators in the lungs of mice infected with influenza A virus. _J Immunol_ 1992, 149:932–939.

78. Kim HM, Lee YW, Lee KJ, Kim HS, Cho SW, Van Rooijen N, Guan Y, Seo SH. Alveolar macrophages are indispensable for controlling influenza viruses in lungs of pigs. _J Virol_ 2008, 82:4265–4274.

79. Kaufmann A, Salentin R, Meyer RG, Bussfeld D, Pauligk C, Fesq H, Hofmann P, Nain M, Gemsa D, Sprenger H. Defense against influenza A virus infection: essential role of the chemokine system. _Immunobiology_ 2001, 204:603–613.

80. Skoner DP, Gentile DA, Patel A, Doyle WJ. Evidence for cytokine mediation of disease expression in adults experimentally infected with influenza A virus. _J Infect Dis_ 1999, 180:10–14.

81. Tumpey TM, Lu X, Morken T, Zaki SR, Katz JM. Depletion of lymphocytes and diminished cytokine production in mice infected with a highly virulent influenza A (H5N1) virus isolated from humans. _J Virol_ 2000, 74:6105–6116.

82. Wareing MD, Lyon AB, Lu B, Gerard C, Sarawar SR. Chemokine expression during the development and resolution of a pulmonary leukocyte response to influenza A virus infection in mice. _J Leukoc Biol_ 2004, 76:886–895.

83. Wu W, Booth JL, Duggan ES, Wu S, Patel KB, Coggeshall KM, Metcalf JP. Innate immune response to H3N2 and H1N1 influenza virus infection in a human lung organ culture model. _Virology_ 2010, 396: 178–188.

84. Perrone LA, Plowden JK, Garc´ ıa-Sastre A, Katz JM, Tumpey TM. H5N1 and 1918 pandemic influenza virus infection results in early and excessive infiltration of macrophages and neutrophils in the lungs of mice. _PLoS Pathog_ 2008, 4:e1000115.

85. Tate M, Brooks A, Reading P. The role of neutrophils in the upper and lower respiratory tract during

influenza virus infection of mice. _Respir Res_ 2008, 9:57.

86. Tate MD, Deng YM, Jones JE, Anderson GP, Brooks AG, Reading PC. Neutrophils ameliorate lung injury and the development of severe disease during influenza infection. _J Immunol_ 2009, 183:7441–7450.

87. Tumpey TM, Garc´ ıa-Sastre A, Taubenberger JK, Palese P, Swayne DE, Pantin-Jackwood MJ, SchultzCherry S, Sol´orzano A, Van Rooijen N, Katz JM, et al. Pathogenicity of influenza viruses with genes from the 1918 pandemic virus: functional roles of alveolar macrophages and neutrophils in limiting virus replication and mortality in mice. _J Virol_ 2005, 79: 14933–14944.

88. Fujisawa H. Inhibitory role of neutrophils on influenza virus multiplication in the lungs of mice. _Microbiol Immunol_ 2001, 45:679–688.

89. Bender B, Small P Jr. Influenza: pathogenesis and host defense. _Sem Resp Infect_ 1992, 7:38–45.

90. Nain M, Hinder F, Gong JH, Schmidt A, Bender A, Sprenger H, Gemsa D. Tumor necrosis factor-alpha production of influenza A virus-infected macrophages and potentiating effect of lipopolysaccharides. _J Immunol_ 1990, 145:1921–1928.

91. Reading PC, Whitney PG, Pickett DL, Tate MD, Brooks AG. Influenza viruses differ in ability to infect macrophages and to induce a local inflammatory response following intraperitoneal injection of mice. _Immunol Cell Biol_ 2010, 88:1–10.

92. Sareneva T, Matikainen S, Kurimoto M, Julkunen I. Influenza A virus-induced IFN- _α_ / _β_ and IL-18 synergistically enhance IFN- _γ_ gene expression in human T cells. _J Immunol_ 1998, 160:6032–6038.

93. Matikainen S, Pirhonen J, Miettinen M, Lehtonen A, Govenius-Vintola C, Sareneva T, Julkunen I. Influenza A and sendai viruses induce differential chemokine gene expression and transcription factor activation in human macrophages. _Virology_ 2000, 276:138–147.

94. Van Riel D, Munster VJ, De Wit E, Rimmelzwaan GF, Fouchier RAM, Osterhaus ADME, Kuiken T. Human and avian influenza viruses target different cells in the lower respiratory tract of humans and other mammals. _Am J Pathol_ 2007, 171:1215–1223.

95. Bender B, Small P Jr. Heterotypic immune mice lose protection against influenza virus infection with senescence. _J Infect Dis_ 1993, 168:873–880.

96. Bjornson A, Mellencamp M, Schiff G. Complement is activated in the upper respiratory tract during influenza virus infection. _Am Rev Respir Dis_ 1991, 143:1062–1066.

97. Douglas R Jr, Betts R, Simons R, Hogan P, Roth F. Evaluation of a topical interferon inducer in experimental influenza infection in volunteers. _Antimicrob Agents Ch_ 1975, 8:684–687.

98. Hale BG, Steel J, Medina RA, Manicassamy B, Ye J, Hickman D, Hai R, Schmolke M, Lowen AC, Perez

**444**

DR, et al. Inefficient control of host gene expression by the 2009 pandemic H1N1 influenza A virus NS1 protein. _J Virol_ 2010, 84:6909–6922.

99. Jao R, Wheelock E, Jackson G. Production of interferon in volunteers infected with Asian influenza. _J Infect Dis_ 1970, 121:419–426.

100. Murphy BR, Chanock RM, Douglas RG, Betts RF, Waterman DH, Holley HP, Hoover DL, Suwanagool S, Nalin DR, Levine MM. Temperature-sensitive mutants of influenza A virus: evaluation of the Alaska/77-ts-1 A 2 temperature-sensitive recombinant virus in seronegative adult volunteers. _Arch Virol_ 1980, 65:169–173.

101. Reuman PD, Bernstein DI, Keefer MC, Young EC, Sherwood JR, Schiff GM. Efficacy and safety of low dosage amantadine hydrochloride as prophylaxis for influenza A. _Antivir Res_ 1989, 11:27–40.

102. Perelson AS, Essunger P, Cao Y, Vesaneir M, Hurley A, Sakselat K, Markowitz M, Ho DD. Decay characteristics of HIV-1-infected compartments during combination therapy. _Nature_ 1997, 387:188–191.

103. Barroso L, Treanor J, Gubareva L, Hayden FG. Efficacy and tolerability of the oral neuraminidase inhibitor peramivir in experimental human influenza: randomized, controlled trials for prophylaxis and treatment. _Antivir Ther_ 2005, 10:901–910.

104. Germann TC, Kadau K, Longini IM Jr, Macken CA. Mitigation strategies for pandemic influenza in the

- United States. _Proc Natl Acad Sci USA_ 2006, 103: 5935–5940.

105. Mills CE, Robins JM, Lipsitch M. Transmissibility of 1918 pandemic influenza. _Nature_ 2004, 432:904–906.

106. Gonzalez SF, Lukacs-Kornek V, Kuligowski MP, Pitcher LA, Degn SE, Kim YA, Cloninger MJ, MartinezPomares L, Gordon S, Turley SJ, et al. Capture of influenza by medullary dendritic cells via SIGN-R1 is essential for humoral immunity in draining lymph nodes. _Nat Immunol_ 2010, 11:427–434.

107. Kash JC, Tumpey TM, Proll SC, Carter V, Perwitasari O, Thomas MJ, Basler CF, Palese P, Taubenberger JK, Garc´ ıa-Sastre A, et al. Genomic analysis of increased host immune and cell death responses induced by 1918 influenza virus. _Nature_ 2006, 443:578–581.

108. Kobasa D, Jones SM, Shinya K, Kash JC, Copps J, Ebihara H, Hatta Y, Kim JH, Halfmann P, Hatta M, et al. Aberrant innate immune response in lethal infection of macaques with the 1918 influenza virus. _Nature_ 2007, 445:319–323.

109. Rowe T, Le´on AJ, Crevar CJ, Carter DM, Xu L, Ran L, Fang Y, Cameron CM, Cameron MJ, Banner D, et al. Modeling host responses in ferrets during A/California/07/2009 influenza infection. _Virology_ 2010, 401:257–265.

110. Holford NH, Sheiner LB. Pharmacokinetic and pharmacodynamic modeling in vivo. _Crit Rev Bioeng_ 1981, 5:273–322.

**445**
