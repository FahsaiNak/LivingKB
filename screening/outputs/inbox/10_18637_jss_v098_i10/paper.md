# Continuous Time Individual-Level Models of Infectious Disease: Package EpiILMCT

JSS

### Journal of Statistical Software

_doi: 10.18637/jss.v098.i10_

_June 2021, Volume 98, Issue 10._

### Continuous Time Individual-Level Models of Infectious Disease: Package EpiILMCT

**Waleed Almutiry Vineetha Warriyar K V Rob Deardon** Qassim University University of Calgary University of Calgary

## Abstract

This paper describes the R package EpiILMCT, which allows users to study the spread of infectious disease using continuous time individual level models (ILMs). The package provides tools for simulation from continuous time ILMs that are based on either spatial demographic, contact network, or a combination of both of them, and for the graphical summarization of epidemics. Model fitting is carried out within a Bayesian Markov Chain Monte Carlo framework. The continuous time ILMs can be implemented within either susceptible-infected-removed ( _SIR_ ) or susceptible-infected-notified-removed ( _SINR_ ) compartmental frameworks. As infectious disease data is often partially observed, data uncertainties in the form of missing infection times – and in some situations missing removal times – are accounted for using data augmentation techniques. The package is illustrated using both simulated and an experimental data set on the spread of the tomato spotted wilt virus disease.

_Keywords_ : EpiILMCT, infectious disease, individual level modeling, spatial models, contact networks, R.

## Introduction

Innovative mathematical and mechanistic approaches to the modeling of infectious diseases are continuing to emerge in the literature. These can be used to understand the spread of disease through a population – whether homogeneous or heterogeneous – and enable researchers to construct predictive models to develop control strategies to disrupt disease transmission. For example, Deardon _et al._ (2010) introduced a class of discrete time individual-level models (ILMs) which incorporate population heterogeneities by modeling the transmission of disease given various individual-level risk factors. The general framework of ILMs have already been successfully applied to a broad range of epidemic data, e.g., the 2001 UK foot-andmouth outbreak (Deardon _et al._ 2010; Deeth and Deardon 2016; Malik, Deardon, and Kwong

2016), tomato spotted wilt virus (TSWV) disease (Pokharel and Deardon 2014, 2016), the spread of 1-18-4 genotype of the porcine reproductive and respiratory syndrome in Ontario swine herds (Kwong, Poljak, Deardon, and Dewey 2013), and influenza transmission within households in Hong Kong during 2008 to 2009 and 2009 to 2010 (Malik, Deardon, Kwong, and Cowling 2014). Equivalent continuous time ILMs which capture the complex interactions between susceptible and infected individuals through spatial and contact networks can also be considered. The inference and fitting of such models is generally considered within a Bayesian framework using Markov chain Monte Carlo (MCMC).

However, infectious disease epidemiologists have previously found it difficult to apply these individual-level models to real life problems. This is due to a dearth of readily available software products. The applicability of the aforesaid continuous time ILMs is implemented in an R (R Core Team 2021) package, EpiILMCT (Almutiry, Deardon, and Warriyar K V 2021) and is available from the Comprehensive R Archive Network (CRAN) at `https: //CRAN.R-project.org/package=EpiILMCT` . In this article, we describe the package EpiILMCT which allows users to simulate and fit epidemic data using distance- and/or networkbased models (Bifolchi, Deardon, and Feng 2013; Deardon _et al._ 2010; Jewell, Kypraios, Neal, and Roberts 2009), and can also incorporate risk factors associated with both susceptible and infectious individuals. EpiILMCT also uses data augmentation techniques to carry out inference when the infection and/or removal times are unknown or censored, as is usually the case. To the extent of our knowledge, this feature is not available in any existing R packages that permit epidemic data analysis and modeling. Tools for the graphical summarization of epidemic data sets and outcomes are also provided. The statistical inferences made in EpiILMCT are set in a Bayesian framework and are carried out using MCMC. The main aim here is to provide a fast implementation of continuous time ILMs under different epidemic modeling frameworks. Because of the computationally intensive nature of MCMC for such models, we have coded functions, including the MCMC algorithm, in Fortran to speed up computation.

There are several R packages that permit a range of different modeling tools that allow for fitting spatial-temporal epidemic data. For example, the packages splancs (Rowlingson and Diggle 2021), and lgcp (Taylor, Davies, Rowlingson, and Diggle 2013, 2015) provides methods for analyzing epidemic data as spatial and space-time point patterns. Also, the package surveillance (Meyer, Held, and Höhle 2017) implements a spatio-temporal point process model for epidemic data through the function `twinstim` . Other packages fit a range of autocorrelation regression spatio-temporal models, e.g., CARBayesST (Lee, Rushworth, and Napier 2018), spdep (Bivand, Hauke, and Kossowski 2013; Bivand and Piras 2015), and spTimer (Bakar and Sahu 2020, 2015). Further packages are mentioned in the CRAN Task View “Handling and Analyzing Spatio-Temporal Data” (Pebesma 2021). The R Epidemics Consortium (2018) provides further useful resources for disease outbreak analysis related R software packages.

However, in each case, the functionality (e.g., models available) of the packages above is quite different to that of EpiILMCT. The models of the EpiILMCT package are “mechanistic” in that they attempt to more directly model the mechanisms of transmission between individuals. Specifically, they take into account the spatial interactions between individuals with differing disease status (e.g., susceptible, infected, notified, removed) at continuous time points of the epidemic process. Those spatial interactions between susceptible and infectious individuals are incorporated as distance-based effects on the infectivity rate of individuals through an

infection kernel function (power-law or Cauchy). The infectivity rates can also depend upon various susceptibility and transmissibility covariates at the individual level. Additionally, and of key importance, none of the aforementioned packages account for uncertainty in the event times using the Bayesian data augmentation MCMC method.

There are several R packages that provide for the visualization, simulation and modeling the spread of epidemics through networks. The package EpiModel (Jenness, Goodreau, and Morris 2018) allows epidemic simulation from mathematical models of infectious disease through stochastic contact networks based on exponential-family random graph models (ERGMs). Some packages assume observed contact network or networks when fitting the specified model; for example, ergm (Handcock, Hunter, Butts, Goodreau, Krivitsky, and Morris 2021; Hunter, Handcock, Butts, Goodreau, and Morris 2008), Bergm (Caimo and Friel 2014), and hergm (Schweinberger, Handcock, and Luna 2021). Those packages implement Bayesian methods for fitting exponential-family transmission network models to observed contact network data.

A recently developed package, epinet (Groendyke and Welch 2018), allows users to infer transmission networks from time-series epidemic data by modeling the contact network using a generalization of the ERGMs. This package makes use of time-series epidemic data as the input assuming unknown contact network in their functionality, and producing parameter estimates of the epidemic model as well as the contact and transmission networks. The transmission model can contain various covariates that captures important features (summary statistics) of the contact network as well as epidemic transmission.

However, once again these packages have different approaches to that implemented in EpiILMCT. We focus here on incorporating a contact network as a covariate in the implemented ILMs in EpiILMCT. The response in the ILMs is the event (e.g., infection) time, rather than the transmission network (the transmission network can be inferred later via posterior predictive simulation, of course, but we do not address this here). This is different to epinet, for example, which models the transmission network directly. The EpiILMCT package allows for any user pre-specified contact networks, including various special cases such as spatial or random unweighted (binary) (un)directed contact networks or weighted contact networks.

As both spatio-temporal and contact network-based mechanisms can be key to understanding the dynamics of infectious disease spread, the ILMs in EpiILMCT allow for the incorporation of both contact network and distance-based effects jointly in the infectivity rate of individuals. None of the aforementioned packages have this feature in their functionalities.

The use of individual level data in more mechanistic epidemic models has been implemented in only a few other R packages. The most established of these is surveillance (Salmon, Schumacher, and Höhle 2016; Meyer _et al._ 2017), a package for temporal and spatio-temporal disease modeling. It provides tools for outbreak detection in routinely collected surveillance data, as well as a range of models for infectious disease data. The most closely related model in surveillance to those of EpiILMCT is the additive endemic-epidemic multivariate temporal point process model. These models are implemented in the `twinSIR` function for modeling the susceptible-infectious-recovered ( _SIR_ ) event history of a fixed population in continuous time using individual level data. However, not only is the underlying model framework different to that considered in the EpiILMCT package, but the `twinSIR` function does not allow for uncertainty in event times to be taken into account via data augmentation techniques. The function does not allow for only the epidemic terms of the model to be considered, as can be done in EpiILMCT; both endemic (e.g., seasonal) and epidemic terms must be included

in the analysis. In addition, the distance kernel used in the epidemic part of the `twinSIR` function is represented by a linear combination of non-negative basis functions and is thus different from the distance kernels used in the EpiILMCT package.

The EpiILM package (Warriyar K V, Almutiry, and Deardon 2020) that has recently been made available in R, provides similar utility to EpiILMCT, but for discrete-time ILMs. The models it contains provide options to include susceptible individual covariate information, as well as a choice to describe population heterogeneity. However, the package is limited to discrete-time distance-based or network-based infection kernels and requires known event histories (i.e., there is no data augmentation feature).

As stated previously, inference for the models of EpiILMCT is carried out in a Bayesian MCMC framework. Although there are packages available in R to implement MCMC algorithms such as MCMCpack (Martin, Quinn, and Park 2011) and adaptMCMC (Scheidegger 2021), all are based on the random walk Metropolis-Hastings (M-H) algorithm. The data augmented MCMC algorithm used in the EpiILMCT package to fit various models uses random walk and independence sampler (within Gibbs) steps within a M-H algorithm. The independence sampler algorithm in our package appears to be essential for updating the missing data efficiently (event times and infectious periods), given that the authors have not found it possible to achieve well-mixing MCMC chains if purely random walk M-H algorithms are used (even if tuned adaptedly).

Our main purpose of developing this package is to make the use of continuous time ILMs available to epidemiologists and statisticians, through R, one of the most commonly used statistical software packages. Overall, EpiILMCT offers greatly increased flexibility for analyzing complex disease data. The remainder of this paper is laid out as follows. In the next section, we describe the general continuous individual-level model implemented in EpiILMCT. We also discuss the different infection kernel functions implemented in the package. Sections 3 and 4 discuss the functions contained within the package and the underlying Bayesian inference, respectively. Section 5 illustrates the application of EpiILMCT to simulated and real data, while Section 6 concludes the paper with a short summary of the software package and its implications.

### 2. Model

The EpiILMCT package allows for the implementation of continuous time equivalents, and extensions, of the discrete-time individual-level models (ILMs) of Deardon _et al._ (2010). The compartmental frameworks considered are the susceptible-infectious-removed ( _SIR_ ) and susceptible-infectious-notified-removed ( _SINR_ ). In both frameworks, each individual is assumed to be in one of these states at any point in time, _t ∈_ R+ . In the _SIR_ framework, infected individuals transition between states, susceptible to infectious and from infectious to removed. Individuals are assumed to be in the susceptible ( _S_ ) state until they become infected at which point they become immediately infectious ( _I_ ), then being able to transmit the disease for the duration of their infectious periods before entering the removed ( _R_ ) state. In the _SINR_ framework, infectious individuals are assumed to move from the infectious state ( _I_ ) to a notified ( _N_ ) state. The latter represents a state in which individuals have been identified as having the disease, and may be subjected to various restrictions (e.g., government-imposed movement constraints in the 2001 UK FMD outbreak). The _N_ -state infectivity rate is often

assumed to be lower than that of _I_ -state. As infectious individuals enter the _R_ -state, they are removed from the infectious population (e.g., because of recovery and acquired immunity, death or quarantine) and from thereon play no role in transmitting the disease.

A full epidemic history consists of all transition event times for all individuals, and defines the state of all _n_ individuals at each point in time. For example for the _SINR_ framework, _S_ ( _t_ ), _I_ ( _t_ ), _N_ ( _t_ ) and _R_ ( _t_ ) at time _t_ for _t ∈_ [0 _, tobs_ ] are defined by all infection, notification and removal times. Here, _tobs_ is the maximum removal time i.e., the time that the last notified individual enters the removed state. We assume that each susceptible individual _j_ at time _t_ has an infectivity rate1 with a given infectious individual _i_ :

where

where Ω _S_ ( _j_ ) and Ω _T_ ( _i_ ) are the susceptibility and transmissibility functions, respectively. They are defined as:

where **S** and **T** are the (coefficient) parameter vectors of the susceptibility and transmissibility covariates with sizes equal to the number of susceptibility ( _pS_ ) and transmissibility ( _pT_ ) covariates, respectively; **X**_φ_ _.j_and**Z** _.i__ξ_arethe_j_thand_i_thcolumnsofthesusceptibilityand transmissibility risk factor matrices **X**_φ_ _∈_ R+ _pS ×n_and**Z**_ξ∈_R+ _pT ×n_,respectively;and_φ_and_ξ_ are vectors of the power parameters of the susceptibility and transmissibility functions with sizes equal to _pS_ and _pT_ , respectively. Note that, **X**_φ_ and **Z**_ξ_ are constrained to be positive. These power parameters allow for non-linearity between the susceptibility and transmissibility risk factors and the infection rate (Deardon _et al._ 2010). The notification effect parameter _γ_ is used to measure the risk of infection after notification that can be reduced or increased depending on the disease type. For example, the transmissibility has been observed to increase after symptoms in SARS (Pitzer, Leung, and Lipsitch 2007), whereas, it can be lower for the 2001 UK FMD (Jewell _et al._ 2009). The latter stated this effect parameter in their general model as a control measure parameter that accounts only the reduction in the risk of infection. In the case of _γ_ = 1, notification has no effect on infectivity.

So, the total rate of infectivity of each susceptible individual _j_ at time _t_ is given by:

where _N__−_ ( _t_ ) is the set of infectious individuals at time _t_ who have been infected but have not reached the notified state; and _N_+ ( _t_ ) is the corresponding set for notified individuals (Jewell _et al._ 2009).

> 1Note that, technically the infectivity rates are conditioned upon the past epidemic history, so might be written _λij_ ( _t|Ht_ ) where _Ht_ is the epidemic history up to time _t_ . However, for the sake of brevity and simplicity we have dropped the conditioning from the notation.

|Model|Kernel type|Kernel function|
|---|---|---|
|Distance-based ILMs|Power-law|_κ_(_i, j_) =_d__−β__ij_ ,_β >_0|
||Cauchy|_κ_(_i, j_) =_β__d_2_ij_+_β_2 ,_β >_0|
|Network-based ILMs|Unweighted, undirectedWeighted|_κ_(_i, j_) =_cij_ ,_cij_ = 0 or 1_κ_(_i, j_) =_wij_,_wij ∈_[0_, ∞_)|
|Combined distance and|Power-law|_κ_(_i, j_) =_d__−β_1_ij_+_β_2_cij__κ_(_i, j_) =_d__−β_1_ij_+_β_2_wij_|
|network-based ILMs|Cauchy|_κ_(_i, j_) =_β_1(_d_2_ij_+_β_21) +_β_2_cij__κ_(_i, j_) =_β_1(_d_2_ij_+_β_21) +_β_2_wij_,_β_1_, β_2 _>_0|

**Table 1.** Types of kernel functions that are applied in the EpiILMCT package for fitting continuous time ILMs.

The nomenclature is the same for the _SIR_ framework, but without the _N_ ( _t_ ) state, there is not need to compartmentalize infectious individuals into pre- and post-notification sets. Therefore, the total rate of infectivity of each susceptible individual _j_ at time _t_ is given by:

where _I_ ( _t_ ) is the set of infectious individuals at time _t_ (i.e., they have been infected, but not yet removed).

The infectivity rate _λj_ ( _t_ ) also contains a spark function that is denoted by _ϵ_ ( _j, t_ ) which allows for random infections otherwise unexplained by the model. This might represent, for example, the infection of a susceptible individual from a source outside of the observed population. In this model, we fix the spark term _ϵ_ ( _j, t_ ) such that _ϵ_ ( _j, t_ ) = _ϵ_ ; _ϵ ≥_ 0.

The infection kernel _κ_ ( _i, j_ ) represents shared risk factors between pairs of infected and susceptible individuals. In the EpiILMCT package we consider three kernel types: distance-based, network-based, and combined distance and network-based. Two sub-types of distance-based kernel are also considered: Cauchy and power-law. The infection kernel functions are given in Table 1. In the distance-based ILMs, the kernel function is based on the distances _dij_ between individuals generally, but not always, spatial Euclidean distance. In the network-based ILMs, the kernel function is based on the connections between individuals in a contact network that are represented by binary connections _cij_ = 0 or 1, or weighted connections _wij ∈_ [0 _, ∞_ ). In the combined ILMs the kernel consists of a linear function of both.

### 2.1. Likelihood function

We label the _m_ infected individuals _i_ = 1 _,_ 2 _, . . . , m_ with corresponding infection ( _Ii_ ) and removal ( _Ri_ ) times such that _I_ 1 _≤ I_ 2 _≤· · · ≤ Im_ . The _N − m_ individuals who remain uninfected after _tobs_ are labeled _i_ = _m_ + 1 _, m_ + 2 _, . . . , N_ with _Ii_ = _Ri_ = _∞_ . We then denote infection and removal time vectors for the population as **I** = _{I_ 1 _, . . . , Im}_ and **R** = _{R_ 1 _, . . . , Rm}_ , respectively. We assume that infectious periods follow a gamma distribution with a fixed shape _δa_ and rate _δb_ , _δ_ = ( _δa, δb_ ) (Jewell _et al._ 2009). The likelihood function can

be divided into two independent components: the infectious and the removed components. As we assumed earlier that each susceptible individual _j_ has a total infectivity rate _λj_ ( _Ij_ ) (their total specific infectious pressure) at the time of being infected ( _Ij_ ) from infectious individuals _i ∈I_ ( _Ij_ ), the infectious component under the _SIR_ continuous time ILMs can be written as:

where the product term represents the total specific infectious pressure that each infected individual receives from infectious individuals at the time of being infected, and the exponential integral represents the total person-to-person infectious pressure during the course of the epidemic.

The removed component then contains the contribution of the infectious periods to the likelihood function via their densities. As the infectious period of an infected individual _i_ ( _Di_ = _Ri − Ii_ ) is independent of others, the removed component is simply:

The likelihood function of the general _SIR_ continuous time ILMs can then be formed by combining the infectious and removal parts given as follows:

where the wedge symbol _∧_ denotes the minimum operator; **_θ_** is the vector of unknown parameters; _f_ ( _·_ ; _δ_ ) indicates the density of the infectious period distribution; and _Di_ is the infectious period of infected individual _i_ defined as _Di_ = _Ri − Ii_ . The integral in Equation 3, which represents the total person-to-person infectious pressure through the course of the epidemic, can be written as the double sum in the lower equation (Britton and O’Neill 2002; Jewell _et al._ 2009). The integral is transformed by discretizing it into a sum over the successive events of the epidemic and is substituted by the double sum. The likelihood function of the general _SINR_ continuous time ILMs can be formed in a very similar manner (see Appendix A).

### 3. Contents of the EpiILMCT package

The EpiILMCT package can be used to simulate and graphically summarize epidemics, and, for a given model, carry out Bayesian inference and calculate the log-likelihood. Most of the main package functions are written in Fortran 95 (called from within the R wrapper), since they are computationally intensive tasks. The functions contained in the package are reviewed in Table 2.

8 _EpiILMCT: Continuous Time ILMs of Infectious Disease_

|Function|Usage|
|---|---|
|`contactnet`|Generates undirected unweighted (binary) contact network ma-trices from spatial (`powerlaw`, or `Cauchy`), or `random`, networkmodels.|
|`plot.contactnet`|Provides plot of a contact network of class ‘`contactnet`’.|
|`datagen`|Generates epidemics from distance/network-based individuallevel models.|
|`as.epidat`|Generates objects of class ‘`datagen`’ that contain the individualevent history of an epidemic along with other individual levelinformation.|
|`plot.datagen`|Provides different plots summarizing an epidemic of class‘`datagen`’.|
|`epictmcmc`|Runs a Bayesian data augmented MCMC algorithm for fittingspecified models (_SIR_ or _SINR_).|
|`print.epictmcmc`|Prints the contents of ‘`epictmcmc`’ object to the console.|
|`summary.epictmcmc`|Summary method for ‘`epictmcmc`’ objects.|
|`plot.epictmcmc`|Plots the output of ‘`epictmcmc`’ object.|
|`loglikelihoodepiILM`|Calculates the log likelihood for a given compartmental frame-work and kernel type of the continuous time ILMs.|

**Table 2.** Description of functions and their usages in the EpiILMCT package.

### 3.1. Contact network

Various types of contact network can be considered. First, we consider unweighted (binary) contact networks which can be directed or undirected. In an undirected unweighted contact network, each pair of individuals share the same symmetric connection such that _cij_ = _cji_ for _i̸_ = _j_ ; _i_ , _j_ = 1 _, . . . , N_ ; and each network is defined by � _N_ 2 � elements where _cij_ = 1 if a connection exists between individuals _i_ and _j_ , and 0 otherwise. In a directed unweighted contact network, it is not necessary for individuals to share the same symmetrical relationship so that _cij̸_ = _cji_ for _i̸_ = _j_ ; _i_ , _j_ = 1 _, . . . , N_ . This leads to a non-symmetric contact network matrix. Weighted contact networks can also be considered in the EpiILMCT package in which the connections between individuals are not described as present or absent but are weighted according to their strength. These too can be directed or undirected.

A function ( `contactnet` ) is included to generate undirected unweighted contact networks. It can simulate both spatial networks where connections are more likely to occur between individuals closer in space (“spatial contact networks”), as well as random contact networks. The function `contactnet` has three available options ( `"powerlaw"` , `"Cauchy"` , and `"random"` ) for the network model, where the first two options simulate spatial contact networks in which the probability of connections between individuals are based on required XY coordinate input.

The inclusion of the two options `"powerlaw"` and `"Cauchy"` in the argument `type` is to allow the user to choose between two commonly assumed spatial forms to describe the underlying population. For example, the power-law network model is taken from Bifolchi _et al._ (2013) who use this network to test how well purely spatial power-law ILMs can approximate disease

spread through networks. The Cauchy model was used by Jewell _et al._ (2009) to model the 2001 UK foot-and-mouth outbreak in Cumbria; they found this kernel the most appropriate for predicting transmission of those tested.

We now describe the three model options in detail. First, in the power-law contact network model of Bifolchi _et al._ (2013) the probability of a connection between individual _i_ and _j_ is given by:

where _dij_ is the Euclidean distance between individuals _i_ and _j_ ; _β_ is the spatial parameter; and _ν_ is the scale parameter.

Under the Cauchy contact network model, as used in Jewell _et al._ (2009), the probability of a connection between individual _i_ and _j_ is given by:

where _dij_ is the Euclidean distance between individuals _i_ and _j_ ; and _β_ is the spatial parameter. Finally, under the random contact network model, the probability of a connection is simply generated from a Bernoulli distribution with probability equal to _β_ .

Let us now consider some examples. To create the above undirected unweighted contact networks, the function requires the network model to be specified ( `"powerlaw"` , `"Cauchy"` , or `"random"` ) via the `type` argument. If `"powerlaw"` or `"Cauchy"` are selected, the XY coordinates of individuals ( `location` ) have to be specified through the argument `location` . The function `contactnet` produces a list which includes the contact network matrix in a class, ‘ `contactnet` ’.

To obtain a plot of the contact network, we introduce an S3 `plot` method for ‘ `contactnet` ’ objects, which uses as its input an object of the class ‘ `contactnet` ’. The `plot` method for ‘ `contactnet` ’ objects uses code internal to EpiILMCT for the layout when plotting power-law or Cauchy network models, but depends on the package igraph (Csardi and Nepusz 2006) when plotting random network model.

The following code generates the three types of contact networks for a population of 50 individuals, with a uniformly distributed spatial layout for the spatial network models.

```
R>library("EpiILMCT")
R>set.seed(12345)
R>loc<-cbind(runif(50,0,10),runif(50,0,10))
```

```
R>net1<-contactnet(type="powerlaw",location=loc,beta=1.5,
+nu=0.5)
```

```
R>net2<-contactnet(type="Cauchy",location=loc,beta=0.5)
R>net3<-contactnet(type="random",num.id=50,beta=0.08)
R>par(mfrow=c(2,2))
```

```
R>plot(net1)
```

```
R>plot(net2)
```

- _`R> plot(net3, xlab = "(random)", vertex.color = "red", vertex.size = 20,`_

- _`+ edge.color = "black", vertex.label.cex = 0.5,`_

- _`+ vertex.label.color = "black")`_

( powerlaw ) ( Cauchy )5 4913 15 25 19 33 274623 14 31503224 21139 8 71237 3635 222648344318 9117424129 2845 64 20 40 30 3 4438 21 47 1016(random)<!-- End of picture text -->

**Figure 1.** Examples of the three undirected unweighted (binary) contact network models generated for the same population. Red dots represent nodes with size corresponding to their degree (number of edges).

A realization of the three networks for a given population is shown in Figure 1. Note the underlying spatial layout of the nodes is the same for both spatial network models.

### 3.2. Epidemic simulation

The function `datagen` allows the user to generate epidemics from the continuous time ILMs under the _SIR_ or _SINR_ compartmental frameworks. Which framework is to be used is specified through the `type` argument. Each infected individual in a simulated epidemic has an infection life history defined by their time of infection and the length of time spent in the infectious state. We assume the conditional intensity functions stay constant between events, such that the time to the next infection, given that the last infection occurred at time _t_ , follows _Wj ∼_ Exp( _λj_ ( _t_ )). Here, _Wj_ represents the “waiting time” for susceptible individual _j_ becoming infected.

Under the _SIR_ framework, and using the chosen distribution of the infectious period, an epidemic is simulated starting with a randomly chosen initial infected individual _k_ at time _I_ 1 = 0, or with initial infected individual(s) specified via the argument `initialepi` . This argument requires a vector or matrix containing the id number(s), removal time(s), infectious

period(s) and infection time(s) of the infected individual(s). At time _Is_ , the waiting time until infection for susceptible individual _j_ is then drawn from _Wj ∼_ Exp( _λj_ ( _Is_ )).

The individual with the minimum _W_ is taken as the next infected individual and assigned an infection time _Is_ +1 = _Is_ + min( _W_ ); an infection period _Dj_ (generated from _f_ ( _Dj_ ; _δ_ )); and a removal time _Rs_ +1 = _Is_ +1 + _Dj_ . The process is repeated until no infectives remain in the population or _Is_ +1 _> tmax_ , where _tmax_ is the time at which the epidemic simulation is set to end. _tmax_ can be then specified via the argument `tmax` .

Under the _SINR_ framework, each infected individual is considered to have an incubation period comprising the time from infection to notification, and a delay period comprising the time from notification to removal. Together the incubation and delay periods constitute the infectious period. An epidemic is simulated in the same manner described above for the _SIR_ framework, except that the infection period is replaced by incubation and delay periods _D_(_inc_) and _D_(_delay_) (generated from _f_ ( _Dj_(_inc_) ; _δ_(_inc_) ) and _f_ ( _Dj_(_delay_) ; _δ_(_delay_) ), respectively); and notification and removal times are assigned as _Ns_ +1 = _Is_ +1 + _Dj_(_inc_) and _Rs_ +1 = _Ns_ +1 + _Dj_(_delay_) , respectively.

In this function, the infectious, incubation and delay periods are assumed to follow either exponential or gamma distributions. These distributions can be specified through the `delta` argument. Under the _SIR_ framework, `delta` is a vector containing the shape and rate parameters of a gamma distribution, whereas under the _SINR_ framework it is a 2 _×_ 2 matrix where each row represents the parameters of the incubation and delay period distributions. Note that – as is often done – an exponential distribution can be assigned to any of these distributions by setting the shape parameter equal to one.

The epidemic data structure output of the `datagen` function is used throughout the EpiILMCT package. Under an _SIR_ ILM, it returns a matrix with four columns representing: the id numbers of the individuals, removal times, infectious periods, and infection times. Under an _SINR_ ILM, it returns a matrix with six columns: the id numbers of the individuals, removal times, delay periods, notification times, incubation periods, and infection times. Uninfected individuals are assigned infinity values ( `Inf` ) for both their removal and infection times. Epidemic data from other modeling packages can be extracted and modified to be used in EpiILMCT. For example, we show how this can be done using the individual level models from the surveillance package in Appendix B.

The choice of the kernel function _κ_ ( _i, j_ ) is specified using the `kerneltype` argument. This takes one of three options: `"distance"` for distance-based, `"network"` for network-based, or `"both"` for distance and network-based. The appropriate kernel matrix must also be provided via the `kernelmatrix` argument. If `"distance"` is chosen as the `kerneltype` , the user must choose a spatial kernel ( `"powerlaw"` or `"Cauchy"` ) through the `distancekernel` argument. The distance matrix can be obtained from XY coordinate data using the `dist` function from the stats package (R Core Team 2021). Otherwise the distance matrix can be specified by the user. Other arguments in the `datagen` function require the data and coefficient parameters for the susceptibility and transmissibility risk factors as explained in Section 2.

We define an object of class ‘ `datagen` ’ to take a list of values needed for the use of other functions, such as, the `plot` method for ‘ `datagen` ’ objects and `epictmcmc` . This list contains: `type` , `kerneltype` , `epidat` (event times), `location` (XY coordinates of individuals), and `network` (contact network matrix). In the case of setting the `kerneltype` to `"distance"` , a `NULL` value will be assigned to the `network` option. The package has also a separate

function `as.epidat` that generates an object of class ‘ `datagen` ’ for a given epidemic data set (Appendix B contains a brief example of using this function).

The package also contains an S3 `plot` method for ‘ `datagen` ’ objects, which illustrates disease spread through the epidemic timeline. This function can be used for either distance-based or network-based ILMs. The first input of this function has to be of class ‘ `datagen` ’. If the `plottype` argument is set to `"history"` , the function produces epidemic curves of infection and removal times. Example plots are shown in Figure 3. Conversely, setting this argument to `"propagation"` produces plots of the epidemic propagation over time. With the latter option, exactly which plots are output varies by kernel. With the network kernel, the function plots all the connections between individuals and overlays these with the epidemic pathway direction over time. This path direction consists of directed edges from all infectious individuals connected to a given newly infected individual _i_ with infection time _Ii_ (one per plot). Thus, this produces directed networks showing possible pathways of the disease propagation. With the distance kernel, the function plots the spatial epidemic dispersion over time. It shows the changes in the individual status that related to the chosen compartmental framework. To avoid displaying too many plots, the `time.index` argument allows user to obtain propagation plots at specific infection time points rather than at every infection time.

### 4. Bayesian inference

Prior distributions of the model parameters are selected from one of three options: gamma, positive half normal or uniform distribution. Then, Metropolis-Hastings MCMC is performed to estimate the joint posterior of the model parameters and latent variables (the latter if various event times are assumed unknown). This is achieved using the function `epictmcmc` . The parameters of the susceptibility and transmissibility functions, infection kernel and spark term (collectively denoted **_θ_** ) are updated using the random-walk proposals. The user is required to tune the proposal variances to achieve good mixing properties. Thus, the user must provide a vector of initial values, a prior distribution ( `"gamma"` , `"uniform"` , or `"halfnormal"` ), the prior parameters, and the variance of the normal proposal distribution for each parameter as shown in Figure 2. In case of running multiple MCMC chains, the user should provide a vector of initial values of the model parameters. Note that, setting the variance of the normal proposal distribution to zero fixes a parameter at its initial value. This option allows the user to fix such a parameter in the model while updating others (i.e., conditioning on the parameters).

Using the `datatype` argument, the `epictmcmc` function allows for three scenarios in terms of event time uncertainty: `"known epidemic"` can be used to model a fully observed epidemic with known infection and removal times; `"known removal"` can be used to model a partially observed epidemic where the infection times are unknown; and `"unknown removal"` can be used to model a partially observed epidemic where removal and infection times are unknown. The latter option is only available for the _SINR_ continuous time ILMs where notification times are assumed correctly known. When the `datatype` argument is set to `"known epidemic"` , the infectious periods are fixed by default.

When infection times are unknown, the rate(s) of the infectious, incubation and/or delay period distributions are assigned gamma prior distributions with shape _a_ and rate _b_ . Thus, the rate parameters have conditional distributions with a standard form following the gamma

**Figure 2.** A diagram of the input structure for the arguments `control.sus` , `control.trans` , `kernel.par` , `spark.par` , `gamma.par` and `delta` in the function `epictmcmc` .

distribution. For the _SIR_ continuous time ILMs, this is as follows:

where _δ_ is the rate of the infectious period distribution; _M_ =�_m_ _i_ =1(_Ri −Ii_);and_aδ_and_bδ_ are the prior parameters of the infectious period rate. For the _SINR_ continuous time ILMs, the distribution of the incubation rate and delay parameters are as follows:

where _δ_(_inc_) is the rate of the incubation period distribution; _Minc_ =�_m_ _i_ =1(_Ni −Ii_);and _aδ_ ( _inc_ ) and _bδ_ ( _inc_ ) are the prior parameters of incubation period rate; and

where _δ_(_delay_) is the rate of the delay period distribution; _Mdelay_ =� _i__m_ =1(_Ri −Ni_);and _aδ_ ( _delay_ ) and _bδ_ ( _delay_ ) are the prior parameters of delay period rate.

A Gibbs update (i.e., sampling from the conditional posterior distribution) is used for the infectious period rate (for the _SIR_ continuous time ILMs) or the incubation and/or delay period rates (for the _SINR_ continuous time ILMs). The required information for each period distribution are entered via the `delta` argument. We assume each period type follows a gamma distribution with fixed shape and unknown rate. Thus, to update the rate parameter of each period we specify `delta` , a list containing a vector of the fixed shape value(s), a vector (matrix) of the initial values of the rate(s), and a vector (matrix) for the parameters of the prior distribution of the rate parameter(s). In the case of incubation and delay periods being estimated, the input of the initial values is a 2 _×_ `nchains` matrix, and the prior parameters is a 2 _×_ 2 matrix where each row contains the required information for each period rate.

An independence sampler is then used to update the infection times/infectious periods (for the _SIR_ continuous time ILMs), or the infection times/incubation periods and/or the removal times/delay periods (for the _SINR_ continuous time ILMs). For the _SIR_ continuous time ILMs, the _i_ th infection time _Ii_ is updated by generating an infectious period _Di__∗_from a gamma proposal distribution such that _Di__∗∼_Γ(_a, b_).Then,thenewinfectiontimeisthe difference between the observed removal time and the new infectious period of the _i_ th individual. The same procedure is used for updating the missing event times, infectious periods and corresponding parameters for the _SINR_ continuous time ILMs. The parameter values of the gamma proposal distribution could be provided through the `periodproposal` argument. If they are not provided, the parameters of the gamma proposal distribution are then based on the fixed shape and updated rate values from the argument `delta` . Computationally, it may be more efficient to apply a block update for the periods and event times. This can be implemented using the `blockupdate` argument, which requires that the user specifies _m_ (assuming removal and infection times are known for the first _m_ individuals), and the size of each block.

The `epictmcmc` function allows for sampling from multiple MCMC chains. This is done by providing the number of chains to be run via the option `nchains` . Additionally, multiple chains can be run in parallel by setting `parallel = TRUE` . This implies the use of the `parLapply` function from the parallel package (R Core Team 2021). The number of cores to be used is set to the minimum of the number of chains and the available cores on the user’s computer. Note that, if `parallel` is set to `FALSE` and `nchains` is greater than one, multiple MCMC chains are run sequentially. When `parallel` is set to `TRUE` , the `clusterSetRNGStream` function from the parallel package (R Core Team 2021) is used to distribute the setting seed value by the `set.seed` function to each core to reproduce the same results, otherwise each core sets its seed value from the current seed of the master process.

The output of this function is an object of class ‘ `epictmcmc` ’. There are S3 methods: `print` , `summary` and `plot` that depend on the coda package (Plummer, Best, Cowles, and Vines 2006). The latter function has a `plottype` argument to specify which samples need to be plotted. This argument has three options: `"parameter"` to produce trace plots of the posterior distributions of the model parameters, and `"inf.times"` ( `"rem.times"` ) to produce plots of the average posterior and 95% CI of the unobserved infection (removal) times when `datatype` set to `"known removal"` ( `"unknown removal"` ). The S3 `plot` method for ‘ `epictmcmc` ’ objects has the same options as the method for ‘ `mcmc` ’ objects in the coda package, for example, `start` , `thin` , and `density` .

The class ‘ `epictmcmc` ’ contains the MCMC samples of the model parameters and the missing information (if `datatype` is not set to `"known epidemic"` ) as an `mcmc` matrix, and other useful information to be used in other functions, such as the above S3 methods. So standard summary methods from coda, such as `summary` and `plot` methods for ‘ `mcmc` ’ objects, can be employed using these MCMC samples as inputs.

Posterior predictive checks of the fitted model can be performed using the `datagen` function. This requires that the user supplies the model parameter values with a combined sample of the MCMC model parameter outputs. If desired, the simulation can be constrained to the first _m_ infected individuals and their event times. This can be achieved by appending this information to the `initialepi` option.

### 5. Examples

### 5.1. Simulated network-based epidemic

In this section, we illustrate the EpiILMCT package by fitting a simple _SIR_ network-based continuous time ILM to a simulated epidemic. We consider an isolated population of 50 individuals distributed uniformly in an area of 10 _×_ 10 units. We also consider a binary susceptibility covariate _z_ which can be thought as being, say, an individual’s treatment or vaccination status. Thus, the infectivity rate given in Equation 2 becomes:

where the susceptibility function Ω _S_ ( _j_ ) = _α_ 0 + _α_ 1 _zj_ ; there are no transmissibility covariates Ω _T_ ( _i_ ) = 1; and _ϵ_ = 0. First, let us simulate the XY coordinates of individuals and the binary covariate _z_ as follows:

```
R>set.seed(91938)
```

```
R>loc<-cbind(runif(50,0,10),runif(50,0,10))
R>cov<-cbind(rep(1,50),rbinom(50,1,0.5))
```

To simulate the epidemic, we generate a contact network using the `contactnet` function. Here, we use the power-law contact network model with _β_ = 1 _._ 8 and _ν_ = 1, as illustrated in the following code:

```
R>net<-contactnet(type="powerlaw",location=loc,beta=1.8,nu=1)
```

**Figure 4.** shows the contact network (grey lines). The epidemic is then generated using the `datagen` function. Here, the epidemic is initialized with a randomly chosen infectious individual; then generated by providing the function with the contact network matrix, the susceptibility covariate and the following parameter values: _α_ 0 = 0 _._ 08, _α_ 1 = 0 _._ 5, and _Di ∼_ Γ(4 _, δ_ = 2). This is coded as follows:

```
R>epi<-datagen(type="SIR",kerneltype="network",
+kernelmatrix=net,suspar=c(0.08,0.5),delta=c(4,2),
```

- _`+ suscov = cov)`_

The object `epi` is stored in the data file `NetworkData` as a class ‘ `datagen` ’, along with the susceptibility covariate ( `cov` ), available in the EpiILMCT package.

```
R>data("NetworkData",package="EpiILMCT")
```

```
R>class(NetworkData[[1]])
```

```
[1]"datagen"
```

```
R>names(NetworkData[[1]])
```

```
[1]"type""kerneltype""epidat""location""network"
```

16 _EpiILMCT: Continuous Time ILMs of Infectious Disease_

### `R> head(NetworkData[[1]]$epidat)`

|`id.individual `|`rem.time `|`inf.period`|`inf.time`|
|---|---|---|---|
|`[1,]``50 `|`1.526078`|`1.5260782 `|`0.0000000`|
|`[2,]``16 `|`2.612491`|`1.9933013 `|`0.6191893`|
|`[3,]``5 `|`2.394094`|`1.6567882 `|`0.7373061`|
|`[4,]``45 `|`3.169602`|`2.2370141 `|`0.9325876`|
|`[5,]``44 `|`1.805656`|`0.5661341 `|`1.2395222`|
|`[6,]``19 `|`1.737867`|`0.4576725 `|`1.2801945`|

To illustrate the propagation of the epidemic, we set the argument `plottype` to `"propagation"` . To limit the number of plots, we assign the `time.index` option to be a vector containing time points for plots to be generated as shown in the following code:

```
R>plot(NetworkData[[1]],plottype="propagation",
+time.index=seq_len(6))
```

We can also produce density plots of the infection and removal times, and a plot of the infectious periods, by specifying the argument `plottype` to `"history"` as shown in the following code:

### `R> plot(NetworkData[[1]], plottype = "history")`

**Figure 3.** shows the densities of the infection and removal times, and the infectious periods; while Figure 4 shows the epidemic propagation plot.

To illustrate fitting continuous time ILMs to data, we analyze the epidemic using the function `epictmcmc` . This is done under two observation scenarios: `"known epidemic"` and `"known removal"` . For the former analysis, we assign Γ(1 _,_ 0 _._ 1) gamma prior distributions to the model parameters _α_ 0 and _α_ 1 and use normal MCMC proposals with variances equal to 0.5 and 1, respectively. As we have two susceptibility parameters, the argument `control.sus` is then a list that contains: 1) a list of a vector of initial values of _α_ 0 and _α_ 1, and a 2 _×_ 4 matrix in which each row represents the required information for updating each parameter; and 2) a 50 _×_ 2 matrix of the covariates representing the unity intercept and the binary covariate _z_ . Now, we run the MCMC using the `epictmcmc` function for sampling a single chain of 150,000 iterations using the following code:

### `R> set.seed(91938)`

```
R>suscov<-list(NULL)
```

```
R>suscov[[1]]<-list(c(0.01,0.1),matrix(c("gamma","gamma",
```

```
+1,1,0.1,0.1,0.5,1),ncol=4,nrow=2))
```

```
R>suscov[[2]]<-NetworkData[[2]]
```

```
R>mcmc1<-epictmcmc(object=NetworkData[[1]],
```

```
+datatype="knownepidemic",nsim=150000,control.sus=suscov)
```

The estimates of the model parameters can be obtained through the S3 `summary` method for ‘ `epictmcmc` ’ objects. The posterior means and 95% credible intervals of these parameters can be obtained via the following command:

Epidemic curve of the infection times0 1 2 3 4 5 6Infection timesThe epidemic time-lines history0 5 10 15 20 25 30Time points0.30.2Density0.10.064event times20<!-- End of picture text -->

Epidemic curve of the removal times2 4 6 8 10Removal times0.200.15Density 0.100.050.00<!-- End of picture text -->

**Figure 3.** The epidemic curves of the infection and removal times for the epidemic that was generated using the simple network-based continuous time ILM. The red shaded area in the third plot represents the infectious periods.

```
R>summary(mcmc1,start=10000,thin=10)
```

```
Model:SIRnetwork-basedcontinuous-timeILM
Method:MarkovchainMonteCarlo(MCMC)
Dataassumption:fullyobservedepidemic
number.chains:1chains
number.iteration:140000iterations
number.parameter:2parameters
```

```
1.Empiricalmeanandstandarddeviationforeachvariable,
plusstandarderrorofthemean:
```

```
Alpha_s[1]0.08505790.02685040.0002269190.000298624
Alpha_s[2]0.50820120.12909940.0010910500.001179665
```

Infection time ( 1 ) Infection time ( 2 ) Infection time ( 3 )0 2 4 6 8 10 0 2 4 6 8 10 0 2 4 6 8 10x x xInfection time ( 4 ) Infection time ( 5 ) Infection time ( 6 )0 2 4 6 8 10 0 2 4 6 8 10 0 2 4 6 8 10x x xsusceptible newly-infected infectious removed10 10 108 8 86 6 6y y y4 4 42 2 20 0 010 10 108 8 86 6 6y y y4 4 42 2 20 0 0<!-- End of picture text -->

**Figure 4.** The directed pathway network of the generated epidemic over its time-line using the simple network-based ILMs.

### `2. Quantiles for each variable:`

```
Alpha_s[1]0.04172530.06551980.08243740.1018680.143758
Alpha_s[2]0.28560680.41636820.49827120.5879710.789077
```

`3. Empirical mean, standard deviation, and quantiles for the log likelihood, Mean SD Naive SE Time-series SE`

`-55.8040938 1.0188095 0.0086102 0.0104071`

```
```

```
-58.5949-56.1864-55.4943-55.0810-54.8118
```

```
4.acceptance.rate:
```

```
Alpha_s[1]Alpha_s[2]
```

```
0.1123610.222748
```

Trace of Alpha_s[1] Trace of Alpha_s[2]20000 80000 140000 20000 80000 140000Iterations Iterations1.00.200.80.150.60.100.40.050.2<!-- End of picture text -->

**Figure 5.** The MCMC chains of the posterior distributions of the model parameters fitting the simulated epidemic using the network-based continuous time ILM assuming fully observed epidemic.

The MCMC trace plots for the model parameters can be produced using the S3 `plot` method for ‘ `epictmcmc` ’ objects.

### `R> plot(mcmc1, plottype = "parameter", start = 10000, thin = 10, + density = FALSE)`

**Figure 5.** shows the MCMC trace plots for the model parameters _α_ 0 and _α_ 1. We observe a posterior mean of _α_ ˆ1 = 0.508 with 95% credible (percentile) interval (0.286, 0.789) and a posterior mean of _α_ ˆ0 = 0.085 with 95% credible interval (0.042, 0.144). We also observed well-mixed MCMC chains for both model parameters. The computation time for running the above MCMC code was 16 seconds on an Apple MacBook Pro with i5-core Intel 2.4 GHz processors with 8 GB of RAM.

For the known removal times analysis, EpiILMCT uses data augmented MCMC to infer infection times and the infectious period rate. Here, we assume that the infectious period follows a gamma distribution with shape 4 and unknown rate parameter _δ_ ; so _Di ∼_ Γ(4 _, δ_ ). Here, we also include a spark term _ϵ_ . This is not strictly necessary but tends to improve MCMC mixing. We assigned gamma prior distribution Γ(4 _,_ 2) for _δ_ and an exponential prior distribution with rate 0.01 for _ϵ_ .

We can then run the MCMC using the `epictmcmc` function for sampling a single chain of 150,000 iterations using the following code:

- _`R> set.seed(91938)`_

- _`R> suscov <- list(NULL)`_

- _`R> suscov[[1]] <- list(c(0.01, 0.1), matrix(c("gamma", "gamma", 1, 1, 0.1,`_

- _`+ 0.1, 0.2, 0.8), ncol = 4, nrow = 2))`_

- _`R> suscov[[2]] <- NetworkData[[2]]`_

- _`R> spark <- list(0.01, c("gamma", 1, 0.01, 0.1))`_

- _`R> mcmc11 <- epictmcmc(object = NetworkData[[1]],`_

- _`+ datatype = "known removal", nsim = 150000, control.sus = suscov,`_

- _`+ spark.par = spark, delta = list(4, 2, c(4, 2)))`_

The computation time for the above code on the aforementioned machine was 201 seconds. Figure 6 shows typical MCMC trace plots for the model parameters _α_ 0, _α_ 1, _ϵ_ , and _δ_ . Wellmixed MCMC chains are observed for all the model parameters.

As the posterior samples of the model parameters are stored in the ‘ `epictmcmc` ’ object as an ‘ `mcmc` ’ object of the type used in the coda package, the standard `summary` methods from coda can be employed, inserting `mcmc1$parameter.samples` as the input of this function. This is illustrated in the following command:

- _`R> summary(window(mcmc11$parameter.samples, start = 10000, thin = 10))`_

### `Iterations = 10000:150000`

```
Thinninginterval=10
Numberofchains=1
```

```
Samplesizeperchain=14001
```

`1. Empirical mean and standard deviation for each variable, plus standard error of the mean:`

```
Alpha_s[1]0.057170.034970.00029550.0004005
Alpha_s[2]0.429760.143200.00121020.0015706
Spark0.037420.020010.00016910.0002553
Infectiousperiodrate2.646730.494440.00417860.0074440
2.Quantilesforeachvariable:
Alpha_s[1]0.0044020.030590.053220.078170.13770
Alpha_s[2]0.1897930.328990.416980.516330.75099
Spark0.0049770.022460.035480.049990.08208
Infectiousperiodrate1.8216922.293012.599272.941683.73862
```

Thus, the posterior means and 95% credible intervals of the model parameters are as follows: _α_ ˆ0 = 0 _._ 057 (0.004, 0.138), _α_ ˆ1 = 0 _._ 430 (0.190, 0.751), _ϵ_ ˆ = 0 _._ 037 (0.005, 0.082), and _δ_ˆ = 2 _._ 647 (1.822,3.739). The infection times are also well-approximated (see Figure 7). Figures 6 and 7 are produced using the following code:

- _`R> plot(mcmc11, plottype = "parameter", start = 10000, thin = 10,`_

- _`+ density = FALSE)`_

Trace of Alpha_s[1] Trace of Alpha_s[2]20000 60000 100000 140000 20000 60000 100000 140000Iterations IterationsTrace of Spark Trace of Infectious period rate20000 60000 100000 140000 20000 60000 100000 140000Iterations Iterations1.20.20 1.00.80.60.100.40.20.0050.120.08 430.0420.00<!-- End of picture text -->

**Figure 6.** The MCMC chains of the posterior distributions of the model parameters for fitting the simulated epidemic using the network-based continuous time ILM assuming partially observed epidemic (unknown infection times).

- _`R> plot(mcmc11, epi = NetworkData[[1]], plottype = "inf.times",`_

- _`+ start = 10000, thin = 10)`_

- _`R> lines(NetworkData[[1]]$epidat[,4], type = "l", col = "blue")`_

To check the fit of the model, we consider the posterior predictive distribution of four statistics. Specifically, we consider: _T_ 1, the total number of infected individuals; _T_ 2, the average removal time; _T_ 3, the variance of the removal times; and _T_ 4, the length of the epidemic. Here, we simulate 10,000 epidemics based on random draws of the model parameters from the MCMC output (excluding burnin) of the known removal times analysis (i.e., unknown infection times). We condition our simulation on the first ten infected individuals, then calculated the four statistics for each simulation. This simulation procedure is implemented in parallel using the `future_lapply` function from the future.apply package (Bengtsson 2021) as follows:

```
R>set.seed(524837)
```

```
R>mb<-sample(seq(10000,150000),10000)
```

The average posterior and 95% CI of the infection timesRemoval timesAverage posterior of infection times95% CI0 5 10 15 20 25 30Index64Infection times20<!-- End of picture text -->

**Figure 7.** The posterior means and 95% credible intervals of the infection times for fitting the simulated epidemic using the network-based continuous time ILM assuming partially observed epidemic (unknown infection times). The black line represent the observed removal times, solid red line represent the posterior means, dotted red lines represent the 95% credible interval, and the blue line represents the observed infection times.

```
R>posterior.pred<-function(x){
```

- _`+ epi <- datagen(type = "SIR", kerneltype = "network",`_

- _`+ kernelmatrix = NetworkData[[1]]$network, initialepi =`_

- _`+ matrix(NetworkData[[1]]$epidat[1:10, ], ncol = 4, nrow = 10),`_

- _`+ suspar = c(mcmc11$parameter.samples[x, 1],`_

- _`+ mcmc11$parameter.samples[x, 2]),`_

- _`+ spark = mcmc11$parameter.samples[x, 3],`_

- _`+ delta = c(4, mcmc11$parameter.samples[x, 4]),`_

- _`+ suscov = NetworkData[[2]])$epidat`_

- _`+ numinf <- sum(epi[, 2] != Inf)`_

- _`+ muremtime <- mean(epi[1:numinf, 2])`_

- _`+ varremtime <- var(epi[1:numinf, 2])`_

- _`+ lengthepi <- max(epi[1:numinf, 2])`_

- _`+ result <- c(numinf, muremtime, varremtime, lengthepi)`_

- _`+ return(result)`_

- _`+ }`_

- _`R> library("future.apply")`_

- _`R> plan(multiprocess, workers = 4)`_

15 20 25 30 35 40 45 50 4 6 8 10The number of infected individuals The average of the removal times0 10 20 30 40 50 60 5 10 15 20 25 30The variance of the removal times The length of epidemics1400 2500200010001500Frequency 600 Frequency10005002000 05000250030001500Frequency Frequency1000 5000 0<!-- End of picture text -->

**Figure 8.** The posterior predictive distributions of four statistics: The number of infected individuals, the average removal times, the variance of removal times, and the length of epidemic for fitting partially observed epidemic (unknown infection times) using networkbased continuous time ILM. The red vertical lines represent the observed statistic values and the solid and dotted blue vertical lines represents the posterior predictive means and 95% credible intervals of the four statistics.

```
R>datmcmc<-future_lapply(mb,FUN=posterior.pred,future.seed=TRUE)
R>summary.results<-sapply(datmcmc,unlist,simplify=TRUE)
```

The posterior predictive distributions of the four statistics are shown in Figure 8. We can see that each distribution captures the observed statistics well.

### 5.2. Case study: Tomato spotted wilt virus (TSWV) data

We further illustrate the EpiILMCT package by analyzing the TSWV data as described in Hughes, McRoberts, Madden, and Nelson (1997) and analyzed with spatial ILMs by Pokharel and Deardon (2014, 2016). These data represent the results of an experiment designed to study the spread of the disease amongst 520 pepper plants raised in a greenhouse. Plants were evenly distributed across a 10 _×_ 26 meter area as shown in Figure 9. The experiment began on May 26, 1993 and finished on August 16, 1993. Plants were checked for the disease

0 5 10 15 20 25X1086Y42<!-- End of picture text -->

**Figure 9.** A grid plot of the XY coordinates of plants of TSWV data. The red points represent infected plants at the end of the disease.

every 14 days, and ultimately 327 were infected. Following Pokharel and Deardon (2014, 2016) these observation points are recorded to _t_ = 1 _,_ 2 _, . . . ,_ 7. We set the initial infection time to _t_ = 2 in line with the original data set.

We here analyze the epidemic under two data availability scenarios. First, we assume that the event times of the TSWV disease are fully observed. Here, the infectious period was fixed at three time points (42 days) following Pokharel and Deardon (2014, 2016). Additionally, the last observed time point was at _t_ = 7. Second, we assume the epidemic is partially observed. Specifically, we assume that the infection and removal times are unknown, and treat the reported infection times as the notified time points. This entails considerable uncertainty and makes the MCMC analysis much more time consuming (more than 13 times longer than the computation time of the first analysis), because it is necessary to estimate both incubation and delay periods along with the infection and removal times.

The data is stored in the data file `tswv` , available in the EpiILMCT package. It contains a list of the TSWV epidemic data set for the two compartmental frameworks ( _SIR_ and _SINR_ ) structured as a ‘ `datagen` ’ class.

The following code shows how the TSWV data set can be extracted and the associated Euclidean distance matrix built.

```
R>data("tswv",package="EpiILMCT")
```

```
R>names(tswv)
```

- `[1] "tswvsir" "tswvsinr"`

```
R>plot(tswv$tswvsir$location,col="gray",pch=19)
```

```
R>k1<-sum(tswv$tswvsir$epidat[,2]!=Inf)
```

```
R>points(tswv$tswvsir$location[tswv$tswvsir$epidat[1:k1,1],],
```

- _`+ col = "red", pch = 19)`_

Following Pokharel and Deardon (2014, 2016), we implement the distance-based continuous time ILM with power-law kernel and without susceptibility and transmissibility covariates. For the first analysis, an _SIR_ distance-based continuous time ILM is used where the infectivity rate given in Equation 2 becomes:

To perform the MCMC, the `epictmcmc` function should be used with `datatype` set to `"known epidemic"` . Here, we assume exponential prior distributions with rate 0.01 for the model parameters _α_ and _β_ ; and we request 150,000 MCMC samples. The code to achieve this is as follows:

- _`R> covsus <- list(NULL)`_

- _`R> covsus[[1]] <- list(0.02, c("gamma", 1, 0.01, 0.01))`_

- _`R> covsus[[2]] <- rep(1, length(tswv$tswvsir$epidat[,1]))`_

- _`R> kernel1 <- list(2, c("gamma", 1, 0.01, 0.1))`_

- _`R> set.seed(524837)`_

- _`R> tswv.full.observed <- epictmcmc(object = tswv$tswvsir,`_

- _`+ distancekernel = "powerlaw", datatype = "known epidemic", nsim = 150000,`_

- _`+ control.sus = covsus, kernel.par = kernel1)`_

- _`R> plot(tswv.full.observed, plottype = "parameter", start = 10000, thin = 10,`_

- _`+ density = FALSE)`_

**Figure 10.** shows the resulting MCMC chains for the model parameters with a burn-in of 10,000 iterations and thinning interval of 10. The posterior mean of _α_ and _β_ were _α_ ˆ = 0 _._ 012 and _β_ˆ = 1 _._ 306, with 95% credible intervals of (0.007, 0.017) and (0.973,1.592), respectively. The estimates of _α_ ˆ and _β_ˆ are consistent with those of Pokharel and Deardon (2014, 2016). The above `epictmcmc` function had a run time of one hour on an Apple MacBook Pro with i5-core Intel 2.4 GHz processors with 8 GB of RAM.

In the second analysis (i.e., where infection and removal times are treated as unknown), we assume notified times were observed for all infected individuals. Consequently, an _SINR_ distance-based continuous time ILM is used where the infectivity rate given in Equation 1 becomes:

We here assume the risk of infection does not reduce after notification, and set the notification effect parameter to _γ_ = 1. The infectious period here is divided into the incubation and delay periods. We assume the total infectious period to be within three time points (42 days) following Pokharel and Deardon (2014, 2016); Brown _et al._ (2005). Thus, we assumed the incubation periods to follow an exponential distribution such that _Di_(_inc_) _∼_ Exp( _δ_(_inc_) ) with initial value of _δ_(_inc_) = 1, whereas the delay periods are assumed to follow a gamma

Trace of Alpha_s[1] Trace of Spatial parameter20000 80000 140000 20000 80000 140000Iterations Iterations1.80.0201.60.015 1.41.20.0101.00.80.005<!-- End of picture text -->

**Figure 10.** The MCMC chains of the posterior distributions of the model parameter _α_ and _β_ for fitting the fully observed TSWV data using the SIR distance-based continuous time ILM.

distribution such that _Di_(_delay_) _∼_ Γ(10 _, δ_(_delay_) ) with initial value of _δ_(_delay_) = 5. We assign gamma prior distributions for both rates such that _δ_(_inc_) _∼_ Γ(10 _,_ 10) and _δ_(_delay_) _∼_ Γ(60 _,_ 12). These choices are to cover the support of our assumptions about the infectious periods. For simplicity, we assume the infection time of the first infected plant is known. We set its incubation period to one time point.

We assign exponential prior distributions with rate 0.01 to the model parameters _α_ and _β_ . To perform the MCMC, we use the `epictmcmc` function with `type` and `datatype` set to `"SINR"` and `"unknown removal"` , respectively. At each iteration, the infection and removal times are updated in blocks of 10 randomly selected individuals ( `blockupdate` ). For faster implementation, we run the `epictmcmc` function in parallel to obtain 50,000 samples from four MCMC chains with four different sets of initial values of the model parameters and seed values. To do so, we set the argument `nchains = 4` and set `parallel = TRUE` . The number of cores to be used depends on the minimum number of the available cores and the number of chains ( `nchains` ). The following code was run using the four available cores of an Apple iMac with i5-core Intel 2.4 GHz processors and 8 GB of RAM.

```
R>covsus<-list(NULL)
```

```
R>covsus[[1]]<-list(NULL)
```

||_α_|_β_|_δ_(_inc_)|_δ_(_delay_)|
|---|---|---|---|---|
|Mean|0.043|2.037|2.992|9.139|
|95% CI|(0.034, 0.051)|(1.780, 2.275)|(2.264, 3.874)|(8.046, 10.292)|

**Table 3.** The posterior means and 95% credible intervals (CIs) of the model parameters, with a burn-in of 5,000 iterations and thinning interval of 10 for each of the four MCMC chains, for fitting the TSWV using the SINR distance-based continuous time ILM under the assumption of unknown removal and infection times.

- _`R> covsus[[1]][[1]] <- c(0.02, 0.1, 1.5, 3)`_

- _`R> covsus[[1]][[2]] <- c("gamma", 1, 0.01, 0.01)`_

- _`R> covsus[[2]] <- rep(1, length(tswv$tswvsir$epidat[,1]))`_

- _`R> kernel1 <- list(c(0.1, 5, 1, 10), c("gamma", 1, 0.01, 0.1))`_

- _`R> delta1 <- list(NULL)`_

- _`R> delta1[[1]] <- c(1,10)`_

- _`R> delta1[[2]] <- matrix(c(10, 5, 1, 0.5, 15, 2, 1, 15), ncol = 4, nrow = 2) R> delta1[[3]] <- matrix(c(10, 60, 10, 12), ncol = 2, nrow = 2)`_

- _`R> set.seed(524837)`_

- _`R> tswv.unknown.remov.infect1 <- epictmcmc(object = tswv$tswvsinr,`_

- _`+ distancekernel = "powerlaw", datatype = "unknown removal",`_

- _`+ blockupdate = c(1, 10), nsim = 50000, nchains = 4, parallel = TRUE,`_

- _`+ control.sus = covsus, kernel.par = kernel1, delta = delta1)`_

**Figure 11.** shows the MCMC trace plots and Gelman-Rubin convergence diagnostic plots for the model parameters _α_ , _β_ , _δ_(_inc_) and _δ_(_delay_) with a burn-in of 5,000 iterations removed and a thinning interval of 10 for the four MCMC chains. Figure 11 can be produced using the following code:

- _`R> layout(matrix(c(5, 1, 6, 2, 7, 3, 8, 4), ncol = 2, byrow = TRUE)) R> m1 <- window(tswv.unknown.remov.infect1$parameter.samples[[1]], + start = 5000)`_

- _`R> m2 <- window(tswv.unknown.remov.infect1$parameter.samples[[2]], + start = 5000)`_

- _`R> m3 <- window(tswv.unknown.remov.infect1$parameter.samples[[3]], + start = 5000)`_

- _`R> m4 <- window(tswv.unknown.remov.infect1$parameter.samples[[4]], + start = 5000)`_

- _`R> gelman.plot(mcmc.list(m1, m2, m3, m4), auto.layout = FALSE)`_

- _`R> plot(tswv.unknown.remov.infect1, plottype = "parameter", start = 5000,`_

- _`+ thin = 10, density = FALSE, smooth = FALSE, auto.layout = FALSE)`_

The posterior means and 95% credible intervals of these parameters are given in Table 3. The MCMC chains show good mixing with both trace and Gelman-Rubin plots suggesting convergence.

Figures 12 and 13 show the posterior means and 95% credible intervals of the infection and removal times. These figures can be produced using the following commands:

Trace of Alpha_s[1] Alpha_s[1]median97.5%10000 20000 30000 40000 50000 10000 20000 30000 40000 50000Iterations last iteration in chainTrace of Spatial parameter Spatial parametermedian97.5%10000 20000 30000 40000 50000 10000 20000 30000 40000 50000Iterations last iteration in chainTrace of Incubation period rate Incubation period ratemedian97.5%10000 20000 30000 40000 50000 10000 20000 30000 40000 50000Iterations last iteration in chainTrace of Delay period rate Delay period ratemedian97.5%10000 20000 30000 40000 50000 10000 20000 30000 40000 50000Iterations last iteration in chain0.061.60.03 shrink factor 1.02.2 1.41.6 shrink factor 1.04.01.42.0 shrink factor 1.011 1.89 1.47 shrink factor 1.0<!-- End of picture text -->

**Figure 11.** The four MCMC chains (left) and Gelman-Rubin convergence diagnostic (right) plots of the posterior distributions of the model parameters _α_ , _β_ , _δ_(_inc_) and _δ_(_delay_) for fitting the partially observed TSWV data (unknown infection and removal times) using the SINR distance-based continuous time ILM.

- _`R> plot(tswv.unknown.remov.infect1, epi = tswv$tswvsinr, + plottype = "inf.times", start = 5000, thin = 10)`_

- _`R> plot(tswv.unknown.remov.infect1, epi = tswv$tswvsinr,`_

- _`+ plottype = "rem.times", start = 5000, thin = 10)`_

Using the `summary` function of the object `tswv.unknown.remov.infect1` , the posterior means (95% CIs) of the incubation and delay periods were found to be 0.320 (0.242, 0.414) and 1.082 (0.957, 1.224) observation time points, respectively, indicating an average infectious period of 19.628 days (1.402 time points).

Note that, infection and removal times are updated here in blocks of 10 (via the `blockupdate`

The average posterior and 95% CI of the infection timesNotification timesAverage posterior of infection times95% CI0 50 100 150 200 250 300Index7654Infection times321<!-- End of picture text -->

**Figure 12.** The posterior means (solid red line) and 95% credible intervals (dotted red lines) of the infection times for fitting the partially observed TSWV data (unknown infection and removal times) using the SINR distance-based continuous time ILM. The black line represents the observed notification times.

argument) for reasons of computational efficiency. The `epictmcmc` function had a run time of 9.51 hours using the parallel method with 4 cores, but this was computationally much more efficient than if single updates were used ( _≈_ 124 hours, calculated based on ten MCMC iterations).

## Conclusion

This paper introduces the R software package EpiILMCT, which facilitates the use of a broad range of continuous time ILMs under two compartmental frameworks ( _SIR_ and _SINR_ ). It also allows for the analysis of partially observed infectious diseases data, achieved using data augmented MCMC within a Bayesian framework. We illustrated the package by fitting continuous time ILMs on simulated and real epidemic data. The paper did not cover all functionality of the package. For instance, we did not illustrate incorporating both distance and network in the kernel function, or allowing for nonlinearity between the susceptibility and transmissibility risk factors and the infection rate. However, implementation of such

The average posterior and 95% CI of the removal timesNotification timesAverage posterior of removal times95% CI0 50 100 150 200 250 300Index1086Removal times42<!-- End of picture text -->

**Figure 13.** The posterior means (solid red line) and 95% credible intervals (dotted red lines) of the removal times for fitting the partially observed TSWV data (unknown infection and removal times) using the SINR distance-based continuous time ILM. The black line represents the observed notification times.

facets is simple. Additional functionality that was not covered in Sections 5 can be found via `help(package = "EpiILMCT")` .

Also, it is possible to use EpiILMCT to test the efficacy of disease control strategies (e.g., vaccination or culling) via simulation study. This can be done by simulating epidemics in small time steps and then manipulating infection and/or removal times according to a given control policy, before simulating the next step of the epidemic simulation conditional upon the manipulated epidemic history just determined. We illustrate this via a simple ring-culling strategy in Appendix C.

In terms of future developments, the authors intend to expand the modeling framework to allow for latent periods i.e., susceptible-exposed-infectious-removed ( _SEIR_ ) and susceptibleexposed-infectious-notified-removed ( _SEINR_ ). This would be useful for many disease systems in which the time between infection (exposure) and infectiousness cannot be reasonably ignored. Additionally, expanding the compartmental frameworks to allow for reinfection would also be useful for diseases such as influenza. That is, we could allow for frameworks: susceptible-infectious-susceptible ( _SIS_ ), susceptible-exposed-infectious-susceptible ( _SEIS_ ), etc.

Incorporating more data uncertainty into the analyses, especially under the network-based model, is an option for future development of this package EpiILMCT. For example, networks are often only partially observed. However, the data augmentation could easily make the computation time for data analyses prohibitive. Various strategies for mitigating this might be available. For example, approximate forms of inference such as Gaussian process emulation (Pokharel and Deardon 2016), approximate Bayesian computation (Beaumont, Cornuet, Marin, and Robert 2009), machine learning based model classification (Pokharel and Deardon 2014), data-sampled likelihood approximation (Malik _et al._ 2016), or data-aggregation (Deeth and Deardon 2016) could all prove useful for overcoming these computational issues. Finally, it would be possible to extend our modeling framework to allow for multiple, interacting disease strains or pathogens (Romanescu and Deardon 2016).

## Acknowledgments

This work was funded by the Ontario Ministry of Agriculture, Food and Rural Affairs (OMAFRA), and the Natural Sciences and Engineering Research Council of Canada (NSERC). Almutiry was also funded by Qassim University through the Saudi Arabian Cultural Bureau in Canada. Warriyar was funded by the University of Calgary Eyes High Post Doctoral Scholarship scheme. We thank the editor and referees for their valuable suggestions and comments, which greatly improved both the software package and this manuscript.

## References

- Almutiry W, Deardon R, Warriyar K V V (2021). _EpiILMCT: Continuous Time DistanceBased and Network-Based Individual Level Models for Epidemics_ . R package version 1.1.7, URL `https://CRAN.R-project.org/package=EpiILMCT` .

- Bakar KS, Sahu SK (2015). “spTimer: Spatio-Temporal Bayesian Modeling Using R.” _Journal of Statistical Software_ , **63** (15), 1–32. `doi:10.18637/jss.v063.i15` .

- Bakar KS, Sahu SK (2020). _spTimer: Spatio-Temporal Bayesian Modeling Using R_ . R package version 3.3.1, URL `https://CRAN.R-project.org/package=spTimer` .

- Beaumont MA, Cornuet JM, Marin JM, Robert CP (2009). “Adaptive Approximate Bayesian Computation.” _Biometrika_ , **96** (4), 983–990. `doi:10.1093/biomet/asp052` .

- Bengtsson H (2021). _future.apply: Apply Function to Elements in Parallel Using Futures_ . R package version 1.7.0, URL `https://CRAN.R-project.org/package=future.apply` .

- Bifolchi N, Deardon R, Feng Z (2013). “Spatial Approximations of Network-Based Individual Level Infectious Disease Models.” _Spatial and Spatio-Temporal Epidemiology_ , **6** , 59–70. `doi:10.1016/j.sste.2013.07.001` .

- Bivand R, Hauke J, Kossowski T (2013). “Computing the Jacobian in Gaussian Spatial Autoregressive Models: An Illustrated Comparison of Available Methods.” _Geographical Analysis_ , **45** (2), 150–179. `doi:10.1111/gean.12008` .

32 _EpiILMCT: Continuous Time ILMs of Infectious Disease_

- Bivand R, Piras G (2015). “Comparing Implementations of Estimation Methods for Spatial Econometrics.” _Journal of Statistical Software_ , **63** (18), 1–36. `doi:10.18637/jss.v063. i18` .

- Britton T, O’Neill PD (2002). “Bayesian Inference for Stochastic Epidemics in Populations with Random Social Structure.” _Scandinavian Journal of Statistics_ , **29** (3), 375–390. `doi: 10.1111/1467-9469.00296` .

- Brown S, Csinos A, Díaz-Pérez JC, Gitaitis R, LaHue SS, Lewis J, Martinez N, McPherson R, Mullis S, Nischwitz C, _et al._ (2005). “Tospoviruses in Solanaceae and Other Crops in The Coastal Plain of Georgia.” _Research Report 704_ , The University of Georgia College of Agriculture and Environmental Sciences.

- Caimo A, Friel N (2014). “Bergm: Bayesian Exponential Random Graphs in R.” _Journal of Statistical Software_ , **61** (2), 1–25. `doi:10.18637/jss.v061.i02` .

- Csardi G, Nepusz T (2006). “The igraph Software Package for Complex Network Research.” _InterJournal_ , **Complex Systems** , 1695.

- Deardon R, Brooks SP, Grenfell BT, Keeling MJ, Tildesley MJ, Savill NJ, Shaw DJ, Woolhouse MEJ (2010). “Inference for Individual-Level Models of Infectious Diseases in Large Populations.” _Statistica Sinica_ , **20** (1), 239.

- Deeth LE, Deardon R (2016). “Spatial Data Aggregation for Spatio-Temporal IndividualLevel Models of Infectious Disease Transmission.” _Spatial and Spatio-Temporal Epidemiology_ , **17** , 95–104. `doi:10.1016/j.sste.2016.04.013` .

- Groendyke C, Welch D (2018). “epinet: An R Package to Analyze Epidemics Spread across Contact Networks.” _Journal of Statistical Software_ , **83** (11), 1–22. `doi:10.18637/jss. v083.i11` .

- Handcock MS, Hunter DR, Butts CT, Goodreau SM, Krivitsky PN, Morris M (2021). _ergm: Fit, Simulate and Diagnose Exponential-Family Models for Networks_ . The Statnet Project ( `https://statnet.org/` ). R package version 4.0.1, URL `https://CRAN.R-project.org/ package=ergm` .

- Höhle M, Meyer S, Paul M (2021). _surveillance: Temporal and Spatio-Temporal Modeling and Monitoring of Epidemic Phenomena_ . R package version 1.19.1, URL `https://CRAN. R-project.org/package=surveillance` .

- Hughes G, McRoberts N, Madden LV, Nelson SC (1997). “Validating Mathematical Models of Plant-Disease Progress in Space and Time.” _Mathematical Medicine and Biology: A Journal of the IMA_ , **14** (2), 85–112. `doi:10.1093/imammb/14.2.85` .

- Hunter DR, Handcock MS, Butts CT, Goodreau SM, Morris M (2008). “ergm: A Package to Fit, Simulate and Diagnose Exponential-Family Models for Networks.” _Journal of Statistical Software_ , **24** (3), 1–29. `doi:10.18637/jss.v024.i03` .

- Jenness SM, Goodreau SM, Morris M (2018). “EpiModel: An R Package for Mathematical Modeling of Infectious Disease over Networks.” _Journal of Statistical Software_ , **84** (8), 1–47. `doi:10.18637/jss.v084.i08` .

- Jewell CP, Kypraios T, Neal P, Roberts GO (2009). “Bayesian Analysis for Emerging Infectious Diseases.” _Bayesian Analysis_ , **4** (3), 465–496. `doi:10.1214/09-ba417` .

- Kwong GPS, Poljak Z, Deardon R, Dewey CE (2013). “Bayesian Analysis of Risk Factors for Infection with A Genotype of Porcine Reproductive and Respiratory Syndrome Virus in Ontario Swine Herds Using Monitoring Data.” _Preventive Veterinary Medicine_ , **110** (3-4), 405–417. `doi:10.1016/j.prevetmed.2013.01.004` .

- Lee D, Rushworth A, Napier G (2018). “Spatio-Temporal Areal Unit Modeling in R with Conditional Autoregressive Priors Using the CARBayesST Package.” _Journal of Statistical Software_ , **84** (9), 1–39. `doi:10.18637/jss.v084.i09` .

- Malik R, Deardon R, Kwong GPS (2016). “Parameterizing Spatial Models of Infectious Disease Transmission That Incorporate Infection Time Uncertainty Using Sampling-Based Likelihood Approximations.” _PLOS One_ , **11** (1), e0146253. `doi:10.1371/journal.pone. 0146253` .

- Malik R, Deardon R, Kwong GPS, Cowling BJ (2014). “Individual-Level Modeling of the Spread of Influenza within Households.” _Journal of Applied Statistics_ , **41** (7), 1578–1592. `doi:10.1080/02664763.2014.881787` .

- Martin AD, Quinn KM, Park JH (2011). “MCMCpack: Markov Chain Monte Carlo in R.” _Journal of Statistical Software_ , **42** (9), 22. `doi:10.18637/jss.v042.i09` .

- Meyer S, Held L, Höhle M (2017). “Spatio-Temporal Analysis of Epidemic Phenomena Using the R Package surveillance.” _Journal of Statistical Software_ , **77** (11), 1–55. `doi:10.18637/ jss.v077.i11` .

- Pebesma E (2021). _CRAN Task View: Handling and Analyzing Spatio-Temporal Data_ . Version 2021-05-26, URL `https://CRAN.R-project.org/view=SpatioTemporal` .

- Pitzer VE, Leung GM, Lipsitch M (2007). “Estimating Variability in the Transmission of Severe Acute Respiratory Syndrome to Household Contacts in Hong Kong, China.” _American Journal of Epidemiology_ , **166** (3), 355–363. `doi:10.1093/aje/kwm082` .

- Plummer M, Best N, Cowles K, Vines K (2006). “coda: Convergence Diagnosis and Output Analysis for MCMC.” _R News_ , **6** (1), 7–11. URL `https://CRAN.R-project.org/doc/ Rnews/` .

- Pokharel G, Deardon R (2014). “Supervised Learning and Prediction of Spatial Epidemics.” _Spatial and Spatio-Temporal Epidemiology_ , **11** , 59–77. `doi:10.1016/j.sste.2014.08.003` .

- Pokharel G, Deardon R (2016). “Gaussian Process Emulators for Spatial Individual-Level Models of Infectious Disease.” _Canadian Journal of Statistics_ , **44** (4), 480–501. `doi:10. 1002/cjs.11304` .

- R Core Team (2021). _R: A Language and Environment for Statistical Computing_ . R Foundation for Statistical Computing, Vienna, Austria. URL `https://www.R-project.org/` .

- R Epidemics Consortium (2018). “Released Projects and Packages.” Retrieved 2018-03-28 from `http://www.repidemicsconsortium.org/projects/` .

- Romanescu R, Deardon R (2016). “Modeling Two Strains of Disease via Aggregate-Level Infectivity Curves.” _Journal of Mathematical Biology_ , **72** (5), 1195–1224. `doi:10.1007/ s00285-015-0910-3` .

- Rowlingson B, Diggle P (2021). _splancs: Spatial and Space-Time Point Pattern Analysis_ . R package version 2.01-42, URL `https://CRAN.R-project.org/package=splancs` .

- Salmon M, Schumacher D, Höhle M (2016). “Monitoring Count Time Series in R: Aberration Detection in Public Health Surveillance.” _Journal of Statistical Software_ , **70** (10), 1–35. `doi:10.18637/jss.v070.i10` .

- Scheidegger A (2021). _adpatMCMC: Implementation of a Generic Adaptive Monte Carlo Markov Chain Sampler_ . R package version 1.4, URL `https://CRAN.R-project.org/ package=adaptMCMC` .

- Schweinberger M, Handcock M, Luna P (2021). _hergm: Hierarchical Exponential-Family Random Graph Models with Local Dependence_ . R package version 4.1-7, URL `https: //CRAN.R-project.org/package=hergm` .

- Taylor BM, Davies TM, Rowlingson BS, Diggle PJ (2013). “lgcp: An R Package for Inference with Spatial and Spatio-Temporal Log-Gaussian Cox Processes.” _Journal of Statistical Software_ , **52** (4), 1–40. `doi:10.18637/jss.v052.i04` .

- Taylor BM, Davies TM, Rowlingson BS, Diggle PJ (2015). “Bayesian Inference and Data Augmentation Schemes for Spatial, Spatiotemporal and Multivariate Log-Gaussian Cox Processes in R.” _Journal of Statistical Software_ , **63** (7), 1–48. `doi:10.18637/jss.v063.i07` .

- Warriyar K V V, Almutiry W, Deardon R (2020). _EpiILM: Spatial and Network Based Individual Level Models for Epidemics_ . R package version 1.5.2, URL `https://CRAN. R-project.org/package=EpiILM` .

### A. The likelihood of the general SINR continuous time ILMs

where the wedge symbol _∧_ denotes the minimum operator; and _Di__inc_ and _Di__delay_ are the incubation and delay periods such that _Di__inc_ = _Ni − Ii_ and _Di__delay_ = _Ri − Ni_ , respectively.

### B. R code to extract individual level data from surveillance

Here, we illustrate the extraction of individual level data from the surveillance package for use in the EpiILMCT package. We consider the toy data set representing a population of 100 individuals that is used in the `twinSIR` examples of the surveillance package (Höhle, Meyer, and Paul 2021).

```
R>library("surveillance")
```

```
R>data("fooepidata",package="surveillance")
```

```
R>names(fooepidata)
```

The `fooepidata` event history consists of 178 time `BLOCK` s of 100 rows, where each row describes the state of individual id during the corresponding time interval ( `start` , `stop` ).

```
R>head(fooepidata,n=5)
```

||`BLOCK id star`|`t``stop `|`atRiskY `|`event `|`Revent`|`x`|`y`|
|---|---|---|---|---|---|---|---|
|`1`|`1``1`|`0 0.6970682`|`1`|`0`|`0`|`1.262954285`|`0.7818592`|
|`246`|`1``2`|`0 0.6970682`|`1`|`0`|`0 `|`-0.326233361 `|`-0.7767766`|
|`369`|`1``3`|`0 0.6970682`|`1`|`0`|`0`|`1.329799263 `|`-0.6159899`|
|`612`|`1``4`|`0 0.6970682`|`1`|`0`|`0`|`1.272429321`|`0.0465803`|
|`760`|`1``5`|`0 0.6970682`|`1`|`0`|`0`|`0.414641434 `|`-1.1303858`|
||`z1``z2 `|`B1 B2`||||||
|`1`|`0 0.0000000`|`0``0`||||||
|`246`|`1 0.6931472`|`0``0`||||||
|`369`|`0 1.0986123`|`0``0`||||||
|`612`|`1 1.3862944`|`0``0`||||||
|`760`|`1 1.6094379`|`0``0`||||||

```
[....]
```

The `start` and `stop` variables represent the start and end of interval time points (in continuous time) that indicate the waiting time between consequence event times (infection and removal times). The binary variables `event` and `Revent` are used to indicate the occurrence of newly infected or removed individuals at the stop time of each time interval ( `BLOCK` ), respectively. Thus, the `stop` time is taken to be the infection or removal times of the infected or removed individuals in each time interval. The coordinates of individuals is represented in columns `x` and `y` . The `fooepidata` data set contains also endemic and epidemic covariates. Endemic covariates are represented by the columns named `z1` and `z2` (the exact interpretation of these covariates is not given). Epidemic covariates are represented by the columns named `B1` and `B2` , and they indicate the count of currently infective individuals for each individual within, and greater than one unit distance, respectively. See ( `help(epidata, package= "surveillance")` ) for more details about the data structure. From this data set, we extract only the event times and XY coordinates of each individual, ignoring the purely spatial epidemic covariates which are directly modelled by the distance kernel in EpiILMCT.

- _`R> epi <- summary(fooepidata)$byID`_

- _`R> loc <- summary(fooepidata)$coordinates`_

- _`R> epi[is.na(epi)] <- Inf`_

- _`R> epi <- transform(epi, period = ifelse(is.infinite(time.I), 0, + time.R - time.I))`_

- _`R> epi$id <- as.integer(as.character(epi$id))`_

- _`R> epidat <- as.matrix(epi[c("id", "time.R", "period", "time.I")])`_

- _`R> library("EpiILMCT")`_

- _`R> epi <- as.epidat(type = "SIR", kerneltype = "distance",`_

- _`+ inf.time = epidat[, 4], rem.time = epidat[, 2],`_

- _`+ id.individual = epidat[, 1], location = loc)`_

The object `epi` of class ‘ `datagen` ’ can be now used in the EpiILMCT package using the model given in Equation 2 without covariates through the following code:

```
R>set.seed(101)
```

- _`R> sus.par <- list(NULL)`_

```
R>sus.par[[1]]<-list(0.1,c("gamma",1,0.001,0.005))
```

```
R>sus.par[[2]]<-matrix(rep(1,length(epi$epidat[,1])),ncol=1)
```

```
R>kernel<-list(0.1,c("gamma",1,0.001,0.1))
```

```
R>spark<-list(0.1,c("gamma",1,0.001,0.05))
```

```
R>mcmc1<-epictmcmc(object=epi,distancekernel="powerlaw",
```

- _`+ datatype = "known epidemic", nsim = 50000, control.sus = sus.par,`_

- _`+ kernel.par = kernel, spark.par = spark)`_

We include the spark term here to best model the endemic component used in the `twinSIR` model. The inclusion of the spark term also allows for the fact that there are no infectious individuals during times intervals ( `BLOCK` ) of the epidemic. The infection of individuals in these periods is captured by the endemic part in `twinSIR` function.

Without incorporating the spark term in the `epictmcmc` function, a zero likelihood will result, preventing the successful fitting of the model to the data. To get the output estimates of the model parameters, we used the S3 `summary` method for ‘ `epictmcmc` ’ objects as follows:

```
R>summary(mcmc1,start=1000)
```

```
Model:SIRdistance-basedcontinuous-timeILM
Method:MarkovchainMonteCarlo(MCMC)
Dataassumption:fullyobservedepidemic
number.chains:1chains
number.iteration:49000iterations
number.parameter:3parameters
```

```
```

```
1.Empiricalmeanandstandarddeviationforeachvariable,
plusstandarderrorofthemean:
```

```
Alpha_s[1]0.008890420.001105534.99425e-061.54972e-05
Spark0.007788190.004368391.97342e-056.85098e-05
Spatialparameter0.941756140.182589268.24846e-043.82173e-03
2.Quantilesforeachvariable:
Alpha_s[1]0.006861250.008110980.008842010.009627890.0111386
Spark0.001312690.004520880.007183770.010344240.0180864
Spatialparameter0.540323750.828339310.955934441.070003311.2615483
3.Empiricalmean,standarddeviation,andquantilesfortheloglikelihood,
-2.30176e+021.23456e+005.57714e-032.00104e-02
-233.367-230.757-229.854-229.263-228.752
4.acceptance.rate:
Alpha_s[1]SparkSpatialparameter
0.2539450.1695430.810156
```

We also demonstrate the modeling of these data using `twinSIR` function with no endemic covariates. However, a baseline term (baseline hazard rate) will be included in this case

in the endemic component to represent the background rate of infection in the population, as explained in the note Section in `help("twinSIR", package = "surveillance")` . The following code illustrates the use of `twinSIR` in analyzing this data set.

```
R>fit1<-twinSIR(~B1+B2,data=fooepidata)
R>summary(fit1)
```

```
Call:
twinSIR(formula=~B1+B2,data=fooepidata)
Coefficients:
EstimateStd.ErrorzvaluePr(>|z|)
B10.0239600.0042085.6931.25e-08***
B20.0033950.0011193.0340.00241**
cox(logbaseline)-6.0105800.659257-9.117<2e-16***
Signif.codes:0'***'0.001'**'0.01'*'0.05'.'0.1''1
Totalnumberofinfections:88
One-sidedAIC:474.05
Log-likelihood:-235.2
Numberoflog-likelihoodevaluations:26
```

The posterior means of the ILM parameters ( _α_ , _β_ ) are 0.009 and 0.945, respectively. Figure 14 shows the ILM power-law distance kernel function under the posterior mean, along with the distance function suggested by the MLEs of the model parameters from the `twinSIR` analysis. We can see broad agreement, although the step function assumption of the `twinSIR` seems less reasonable than the continuous decay of the ILM kernel for short distances (less than one distance unit).

### C. R code to implement ring-based control strategy

Here, we illustrate the use of the EpiILMCT package in testing the efficacy of a ring-based control strategy for mitigating the spread of disease. We consider an example in which an infectious disease is transmitted between 625 individuals located in a square area of 50 _×_ 50 units. These individuals could be thought to represent farms or trees, say. We implement control measures upon all individuals within a circle of _r_ radius of newly infected individuals. This control strategy essentially places these individuals in the removed set. These measures could be thought to represent vaccination or quarantine, but here we assume it is a culling strategy.

To illustrate we first simulate the XY coordinates of individuals from a uniform distribution. This is done as follows:

```
R>library("EpiILMCT")
R>set.seed(101)
R>n<-625
R>loc<-cbind(runif(n,0,50),runif(n,0,50))
```

0 1 2 3 4 5Distance0.100.08Distance kernel 0.060.040.020.00<!-- End of picture text -->

**Figure 14.** The marginal posterior distribution of the distance kernels. Black line represents the spatial terms of the surveillance package, and red line represents the distance kernel function of the EpiILMCT package.

We assume that the epidemic starts with an initial infected individual _k_ = 386, who has an infection time _I_ 1 = 0 and an infectious period of 3 days. We then implement the culling policy within an epidemic simulation study using the `datagen` command to simulate epidemics in a specified small time steps (e.g., a day at a time). This is done by setting the argument `tmax` , and starting each new simulation step with initially infected and removed individuals set according to the epidemic history, and the culling policy implemented at the current time step. This is done using the `initialepi` option. We build a `control.strategy` function to implement the above culling policy using an _SIR_ distance-based continuous time ILM with power-law kernel and no covariates, in which the infectivity rate given in Equation 2 becomes:

with infectious periods assumed to follow a gamma distribution such that _γi ∼_ Γ(6 _, δ_ ).

- _`R> control.strategy <- function(init.epi, location, inf.time, par.sus,`_

- _`+ par.ker, delt, cov.sus = NULL, radius) {`_

- _`+ n <- length(location[, 1])`_

- _`+ tss <- init.epi`_

- _`+ cov1 <- cov.sus`_

- _`+ dis <- as.matrix(dist(location))`_

- _`+ for (i in 2:length(inf.time)) {`_

- _`+ mn <- sum(tss[, 4] <= inf.time[i-1])`_

40 _EpiILMCT: Continuous Time ILMs of Infectious Disease_

- _`+ initial1 <- matrix(tss[1:mn,], ncol = 4, nrow = mn) + tss1 <- datagen(type = "SIR", kerneltype = "distance", + kernelmatrix = location, distancekernel = "powerlaw", + initialepi = initial1, tmax = inf.time[i], suspar = par.sus, + transpar = NULL, kernel.par = par.ker, delta = delt, + transcov = NULL, suscov = cov1) + tss <- tss1$epidat + newlyinfected <- tss[which(tss[, 4] > inf.time[i-1] & + tss[, 4] <= inf.time[i]), 1] + num.infected <- sum(tss[, 2] != Inf) + uninfected <- tss[(num.infected+1):n, 1] + for (j in 1:length(newlyinfected)) { + mk <- as.integer(which(dis[newlyinfected[j], uninfected] < + radius)) + if (length(mk) > 0) { + cov1[uninfected[mk], ] = 0 + } + } + } + list(tss1, cov1) + }`_

Let us assume we have estimates of the model parameters as _α_ ˆ = 1.5, _β_ˆ = 4, and _δ_ˆ = 2. Using these estimates, we test the above function for eight values of the radius of the culling policy, and obtain 32 replicated epidemics for each radius setting. The code to achieve this is as follows:

```
R>id.init<-386
R>inf.period.init<-3
R>kl<-which(seq_len(625)!=id.init)
```

```
R>init.epi<-rbind(c(386,inf.period.init,inf.period.init,0),
+cbind(kl,rep(Inf,624),rep(0,624),rep(Inf,624)))
R>rr<-seq_len(8)
R>inf.time<-seq(0,30,by=1)
R>par.sus<-1.5
R>par.ker<-4.0
R>delt<-c(6,2)
```

```
R>sus.cov<-matrix(rep(1,625),ncol=1)
```

- _`R> ninfected <- matrix(0, ncol = 32, nrow = length(rr))`_

- _`R> numb.culled <- matrix(0, ncol = 32, nrow = length(rr))`_

- _`R> len.infection <- matrix(0, ncol = 32, nrow = length(rr))`_

- _`R> for (i in 1:length(rr)) {`_

- _`+ for (j in 1:32) {`_

- _`+ epi.cont <- control.strategy(init.epi, location = loc, inf.time,`_

- _`+ par.sus, par.ker, delt, cov.sus = sus.cov, radius = rr[i])`_

- _`+ ninfected[i, j] <- sum(epi.cont[[1]]$epidat[, 2] != Inf)`_

- _`+ numb.culled[i, j] <- n - apply(epi.cont[[2]], 2, sum)`_

- _`+ len.infection[i, j] <- max(epi.cont[[1]]$epidat[1:ninfected[i, j],`_

- _`+ 2]) - min(epi.cont[[1]]$epidat[1:ninfected[i, j], 4])`_

- _`+ }`_

- _`+ }`_

The output of the above loops is an 8 _×_ 32 matrices of the number of infected and culled individuals and the length of epidemics for the radius set. We then use the function `apply` from the base package (R Core Team 2021) to get the average of each summary at each radius, and plot them versus radius using the following code:

```
R>plot(rr,apply(ninfected,1,mean),type="o",ylab="Numberof
```

- _`+ individuals", xlab = "radius", ylim = c(0, n), pch = 19)`_

```
R>lines(rr,apply(numb.culled,1,mean),type="o",pch=19,col="red")
```

```
R>legend("topright",c("Averagenumberofinfectedindividuals","Average
```

- _`+ number of culled individuals"), col = c("black", "red"), lty = c(1, 1),`_

- _`+ pch = c(19, 19))`_

```
R>plot(rr,apply(len.infection,1,mean),type="o",ylab="Lengthof
```

- _`+ epidemic", xlab = "radius", pch = 19)`_

**Figure 15.** shows the average number of infected and culled individuals at each radius. We can see that the number of infected individuals tends to decrease dramatically as the radius of the ring increases, levelling off once we have to get around _r_ = 5 units. However, the number of culled individuals also increases quite dramatically with increasing the radius of the ring, also levelling off around _r_ = 7 units. We can also see from Figure 16 increasing the radius _r_ tends to decrease the length of the epidemic.

Of course, the `control.strategy` function can be easily modified to impose other control strategies. For example, instead of culling within a time step as in the case here, we could allow for (stochastic) delays between infection and culling for surrounding individuals, or allow for only a probability of failure regarding each cull or vaccination event.

### D. Comparing computation times to run different models

Here, we compare the effect of population size and the number of infected individuals on the computation time for running the `epictmcmc` function. We considered five population sizes (50, 250, 450, 650 and 850 individuals), and generated three different epidemics using _SIR_ distance-based continuous time ILMs, via the `datagen` function, resulting in different numbers of infected individuals. These epidemics are categorized into three levels as: small, medium, large defined as epidemics in which the number of infected individuals are less than 25%, between 25% and 50%, or greater than 50% of the population, respectively. Then, we run the `epictmcmc` three times assuming `datatype` = `"known epidemic"` , `"known removal"` with single chain, and `"known removal"` with three chains, updating the infection times in blocks of size five.

**Figure 17.** shows the computation times in hours for running the `epictmcmc` function on the above epidemics to obtain 150,000 MCMC samples. The computation times were approximated on the basis of running ten iterations, as our concern here is just to see to estimate the effect of population size and number of infected individuals upon computation time. We

G Average number of infected individualsG Average number of culled individualsGG GGGG GG G G G G G GG1 2 3 4 5 6 7 8radiusThe average number of infected (black) and culled (red) individuals at each radius.GGGGGG GG1 2 3 4 5 6 7 8radius600500400300Number of individuals20010003332313029Length of epidemic282726<!-- End of picture text -->

**Figure 15.** The average number of infected (black) and culled (red) individuals at each radius.

**Figure 16.** The average length of epidemics at each radius.

datatype = "known removal" single chainsmall Medium Large15001000500Computation time (in hours)0<!-- End of picture text -->

datatype = "known epidemic" single chainsmall Medium Large small MediumThe size of the number of infected The size of the number of infecteddatatype = "known removal" three chainspopulation size = 50population size = 250population size = 450population size = 650population size = 850small Medium LargeThe size of the number of infected67 150054 100032 5001Computation time (in hours) Computation time (in hours)0 020015010050Computation time (in hours)0<!-- End of picture text -->

The size of the number of infected<!-- End of picture text -->

**Figure 17.** Approximate computation times of running the `epictmcmc` function for fitting different epidemic data sets, with different population sizes and number of infected individuals, using _SIR_ distance-based continuous time ILMs under three scenarios: fully observed epidemics, partially observed epidemics with a single MCMC chain, and three MCMC chains.

observed strong correlation between the population sizes and number of infected individuals in all of the considered analysis scenarios.

We see that under the fully observed epidemic assumption ( `datatype = "known epidemic"` ), the function `epictmcmc` can be performed in reasonable time for all scenarios. However, computation time becomes an issue for partially observed epidemics ( `datatype` = `"known removal"` ) when updating the infection times in turn in a single chain. Larger epidemics with larger population sizes were estimated to take more than four weeks to obtain 150,000 MCMC samples. Computation time is greatly reduced by running `epictmcmc` over multiple chains and updating infection times in blocks of size five. For example, with an epidemic in a population of size was 850 individuals, and almost all of individuals infected, the computation time was reduced from approximately 1548 hours ( _≈_ 65 days) to 157 hours ( _≈_ 7 days).

44 _EpiILMCT: Continuous Time ILMs of Infectious Disease_

### Affiliation:

Waleed Almutiry Department of Mathematics College of Science and Arts in Ar Rass Qassim University Qassim, Saudi Arabia E-mail: `wkmtierie@qu.edu.sa`

Vineetha Warriyar K V Sport Injury Prevention Research Centre Faculty of Kinesiology University of Calgary Calgary, AB Canada E-mail: `vineethawarriyar.kod@ucalgary.ca`

Rob Deardon Faculty of Veterinary Medicine Department of Mathematics and Statistics University of Calgary Calgary, AB Canada E-mail: `robert.deardon@ucalgary.ca` URL: `http://people.ucalgary.ca/~robert.deardon/`

_Journal of Statistical Software_ `http://www.jstatsoft.org/` published by the Foundation for Open Access Statistics `http://www.foastat.org/` June 2021, Volume 98, Issue 10 _Submitted:_ 2018-03-30 `doi:10.18637/jss.v098.i10` _Accepted:_ 2020-01-25
