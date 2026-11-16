# A mathematical model for the global spread of influenza

### A Mathematical Model for the Global Spread of Influenza

LEONID A. RVACHEV

Gomulq~u _Institute of Epidemiology and Microbiology, Acudemy of Medical Sciences, Moscow, U.S..% R._

### AND

**IRA** M. LONGINI, JR.*+ _Depurtment of Statistics und Biometty, Emory Universit.v, Uppergute House, Atlanta, Georgiu 30322_

_Received 7 January 1985; revised IO April I985_

## ABSTRACT

A mathematical model is presented for forecasting the global spread of influenza based on information from the initial city in the transportation network to experience the disease. This model represents the natural extension of nearly 20 years of Soviet work on modeling the geographic spread of influenza in the U.S.S.R. and Bulgaria. However, the work presented in this paper is the first attempt at applying the methods on a global scale. A description of the model formulation is given along with a method for estimating critical parameters. The model is then applied to forecasting the global spread of the “Hong Kong” pandemic of 1968-1969 based on estimated parameters from Hong Kong, the initial city to report the appearance of the then new strain of influenza A. The forecast is shown to reproduce the general time-space spread of the actual epidemic as documented by World Health Organization sources.

## INTRODUCTION

Influenza is the last of the classic “great plagues” of the past which has yet to be brought under control. Major influenza pandemics (see Glossary for an explanation of epidemiological terms) occur every lo-12 years, and more localized “epidemics” occur almost amurally during the interpandemic periods [l]. The use of killed virus vaccines has had little effect on controlling

*Part of this paper was written while I. Longini was in the Departments of Biostatistics and Epidemiology at the University of Michigan. + Please address reprint requests to I. Longini.

_MATHEMATICAL BIOSCIENCES 75~3-22 (1985)_ QElsevier Science Publishing Co., Inc., 1985 52 Vanderbilt Ave., New York, NY 10017 0025-5564/85/$03.30

4 **LEONID A. RVACHEV AND IRA M. LONGINI, JR.** influenza spread. Effective control strategies may ultimately depend on greater understanding of the geographic transmission dynamics of influenza virus, which is caused by the flow of infected individuals traveling through the global transportation network.

This paper reports on progress made by Soviet and Western researchers on the mathematical modeling of the geographic spread of influenza among the world’s major cities [2]. Although the model was originally constructed for influenza spread, it could be used to model the geographic spread of any agents that are transmitted from person to person. Furthermore, this research represents the first attempt at modeling the global spread of an infectious agent. It is the direct outgrowth of modeling studies of the geographic spread of influenza in the territory of the U.S.S.R. which were carried out as early as the 1960s [3, 41. During the 1970s numerous monographs and articles were published describing applications of such models to the territory of the U.S.S.R. (see [5] for a summary of this work) and to the territory of Bulgaria (e.g., see [6]). Reports in English on this work have been written by Baroyan et al. [7-lo], Bailey [ll] (see Chapter 19), and Fine [12] (see Section 2.4.2). Most recently, a refined model has been applied to the territory of the U.S.S.R. [13].

The objective of the present work is to model the pandemic spread of a single strain of influenza among 52 of the world’s major cities located on all the continents (see the list of cities in Table 1). The original global model is given in Baroyan et al. [lo], but the refinement and application of this work is covered in detail by the first set of algorithms in the previously cited manuscript [2]. This first set of algorithms describes the construction of the forecast on a computer. Rather than give the algorithms here, we instead give the formulation of the model, in detail, along with a description of the methods used for parameter estimation. This is followed by an example of how the model was used to forecast the 1968-1969 “Hong Kong” influenza pandemic based on initial epidemic data from Hong Kong, i.e., the first major city to report the then new variant of influenza A. This is followed by a general discussion of the method as well as of future applications and refinements of the model.

### THE MODEL

The model is formulated as a system of difference equations in a continuous state space and discrete time domain, where the time unit is one day. Intracity epidemics can occur in each of the n cities in the model. Individuals traveling through the transportation network can spread infection from city to city, creating the intercity pandemic; the cities are located on several continents.

_6_ LEONID A. RVACHEV AND IRA M. LONGINI, JR.

**_DYNAMIC VARIABLES_**

For modeling purposes, the population is partitioned into four explicit, disjoint disease states within each city, **_i =_** 1,2,. **_. , n,_** which are as follows: x, (t)= number of susceptible individuals on day t, u,( r, t)= number of latent (incubating) individuals on day t who were infected on day t-r,

y, ( T, t) = number of infectious (ill) individuals on day t who were infected on day t-r, z, (t) = number of recovered (immune) individuals on day t.

The population size, p,, of each city is assumed to be time invariant for the purposes of modeling influenza. Therefore, we have

where ri is the maximum length of the latent (incubation) period and r2 is the maximum length of the infected period, i.e., the latent plus infectious period, taken from the initial day of infection. The variable z,(t) can be considered redundant and, therefore, a total of **_n_ [l +** (TV + l)+ ( r2 + l)] = **_n (TV + TV +_** 3) equations are required to model the pandemic process. Insofar as the length of the latent and incubation periods can be considered equal for influenza [l], the latent and incubating states are identical. For epidemiological purposes, two additional dynamic variables are used. They are as follows:

w,( t)=number of individuals who became infectious (ill) on day t, i.e., daily morbidity or daily incidence of illness, b,(t)= computed (or modeled) number of new ill individuals reported to the health registry on day t.

**_DISTRIBUTION OF INFECTION IN INDIVIDUALS_**

The infection distribution for individuals is defined for a set of empirically derived probability distributions. For an infected individual, let L, be a random variable for the length of that individual’s latent period, and **_L,_** be a random variable for the length of that individual’s infectious period. Also, let .& be a set which is the statistical ensemble of individuals who were all initially infected at the same time. Then the infection states (i.e., latent, infected, removed) of the individuals in S? form a partition with the following discrete probability distributions:

MODEL FOR GLOBAL SPREAD 7

and f(7) + g( 7) + h(7) = 1, T 2 0; pi and **_T* are_** the maximum lengths of the latent and infectious periods, respectively. The distributions f(7), **_g(T),_** and h(7) can be thought of as the fractions of individuals in S? who are in the latent, infectious, and removed states, respectively. It is assumed that f(0) = 1 and therefore g(0) = h(0) = 0, since the latent period should be at least one day. Using Equations (2)-(4) and standard probability arguments, we derive the following two transition probabilities:

Then Y(T) is the probability that a latent individual becomes infectious (ill) on day T + 1, given that the individual was still latent on day T; while S(T) is the probability that an infectious (ill) individual recovers on day T + 1, given that the individual was still infectious (ill) on day 7.

_INFECTION PROCESS_

Within each city, susceptibles and infectives are assumed to mix homogeneously. The daily infectious contact rate h is defined as the average number of individuals with whom an infectious individual will make sufficient contact (to pass infection) in a day. Therefore, the average number of susceptibles infected by an infectious individual in city **_i_** on day 1 is Xx, **_(t)/p,._** The number of infectious individuals on day t is given by

Therefore, the number of new latent individuals due to infectious individuals in city **_i_** on day t is

_TRA NSPOR TA TION OPERA TOR_

Individuals move through the transportation network with daily intensity a,,. We define q, as the daily passenger flow from city **_i_** to city j, i.e., the average number of individuals that travel from city i to city j in a 24-hour

_8_ LEONID A. RVACHEV AND IRA M. LONGINI, JR. period. The n x n matrix u with elements a,, is assumed to be symmetrical, i.e., u,, = a,,, i,j=l , . . . , n. It is further assumed that the number of individuals in each disease state traveling from a particular city on day t is proportional to the fraction of individuals in each disease state in the city at that time and that the population size of each city p, remains constant over time. Ill individuals are assumed not to travel.

Based on the above assumptions, a transportation operator Q is constructed to operate on any dynamic variable A,(t):

A modification of D has been constructed to prevent premature epidemics in cities due to small (fractional) movements of latent individuals. This modification is discussed in the section on forecasting the 196881969 influenza pandemic.

_STATE EQUATIONS_

The state equations for the global system (i = 1,2,. . , n) are as follows:

Y(T>Q[u,(7,t)]+[I--(T)]y,(T,t), r=o,l,...,Tir y,(7+1,t+1)= _[I-6(T)]y,(T,t),T=T1+1,T1+2 ,..., T2-1, (11)_

h,(t+l)=Pw,(t+l), (13)

where p is defined as the fraction of newly ill individuals that are reported to the health registry, i.e., reported illnesses incidence. Note that X and p are the same for all cities.

The boundary conditions are given by Equation (7) and y, (0, _t) = 0._

_LOCAL. INFLUENZA AND THE INITIAL CONDITIONS_

_The_ city which experiences the earliest epidemic peak is taken as the index city _i,._ The epidemic process is first modeled locally, i.e., without the transportation operator, in order to estimate critical parameters from data and to index the starting time of the forecast. The usual data are the observed registered number of ill individuals reported { a,(,( t)} in the initial city. Other

**MODEL FOR GLOBAL SPREAD**

data can also be used, such as the total number of reported illnesses up to some point in time, or the reported influenza mortality [14]. The equations for local influenza are

where i is a shifted time domain, starting at i = 0, that is lined up with the actual calendar time domain f. Since the early stages of the epidemic are not observable, the most reliable point to make the alignment of t^ and t is that time, t,,, ,when {a,,(r)} reaches its peak. If we define i,, as that time when {b,&i)} reaches its peak, then we align times t,,, and i,,, and simultaneously count back in time until we reach that time where i = 0; the corresponding calendar time will signify the initial date of the epidemic in city _i,._

We initialize the local influenza epidemic by specifying time i = 0 as that time when u,&O, i) = 10m5p,0, since the model only includes cities with populations of at least 100,000. In order to get the full set of initial conditions on u,&O, +), we assume that the first appearance of new latent individuals in city _i,_ follows a geometric progression with parameter p > 1, i.e., x,&t) **_= x,&O),_** during the early stages of the epidemic. Then it follows that

for i not too large. Iterating on (17) yields

Using the fact that u,~(O,O) = 10-5p,0 and substituting into (18) yields the conditions

The initial number of susceptibles is given by

where 0 < OL I 1 is the initial fraction of city _i,‘s_ population that is suscepti-

10 **LEONID A. RVACHEV AND IRA M. LONGINI, JR.** ble to the agent. (Note: (Y is assumed to be the same for all the cities, and when (Y < 1 some of the population may be immune from a previous epidemic.)

In order to initialize the pandemic process, we will define t, as the first day at which at least one latent individual (at any stage of infection) travels from city **_i,_** to another directly connected city. Since we are still dealing with the early stages of the epidemic in city **_i,, we_** substitute Equation (18) into

which yields

Then it follows from the above definition of f, that

The forecast is made using the state equations (7), (9)-(13) over the time domain t = t,, t, + 1,. **_. . , to + T,_** where **_T_** is the forecasting horizon. For the forecast. the initial conditions are set at

and

_ESTIMATOR OF FREE PARAMETERS_

The free parameters h and a are estimated from the ascending epidemic curve in initial city **_i,._** The estimation problem is to find estimates ^x and & which minimize the mean squared deviation between the daily reported morbidity { a,$ t)} and the computed morbidity { b,O( f)]~,~} over the time horizon of the available data. The estimated procedure involves minimizing the mean squared deviation A(k), which is a function of p [given in (17)] in the sense that the least squares estimates ^x and & are found at different values of h.

The two-dimensional estimation procedure is reduced to a one-dimensional procedure (to a variation of CL) by addition of the constraint ah = S, where s is a constant. The value of s, at fixed values of CL, is found by substituting (18) into (15) yielding

(Note: The subscript i, has been dropped in this section, since it is clear that we are referring to the initial city.) Simplifying and using the initial condition x(0) = ap in (27) yields

Now, in order to estimate X and cx, we let A **_=X/r_** and a! = **_r-i?,_** where x and 5 are arbitrary numbers (with 15 = s) and **_r_** is to be estimated. Then x=x/i and &=?C; also ^x&=s. Generally, we set A=s and Z=l. The estimate F is that value which minimizes the sum of squares

where the summation is taken over all values of t where {a(t)} is defined, and b(t) varies within the class of functions generated by Equations (14)-(16) at various pairs of A **_=x/r_** and a = r5 subject to Xa! = s. Thus, we compute b(t) using

where b(t) is found by stepping through Equations (14)-(16) when J =h and a = 5. The least squares estimator

is found by solving the equation

**_12_**

**_12_ LEONID A. RVACHEV AND IRA M. LONGINI. JR.** Since s is a function of p, then so are x and &, and we get a class of different “best” estimates of A and **a** when varying the fixed values of CL, say k[‘), k=1,2 ,..., I, e.g., pikJ E (1.05, 1.06,.. .,1.50}. Within this class, the X and OL are associated with the fixed value of p which minimizes the mean squared deviation

where b(t) is b(r) evaluated at 1 and &, and ? is the total number of days over which {a(t)} is defined. There may be gaps in {a(f)}, since morbidity data may not be registered over weekends and holidays. The algorithm is summarized as follows:

1. Set up the values ).L[‘], **_k_** =1,2 ,..., 1.

2. For the present pL’] compute s from (28) and set Cu = 1, x = s.

3. Substitute x and Z into the state equations (14)-(16) and step through them, generating the sequence {b(t)}.

4. Substitute b(f) into (31) and obtain i.

5. Find 1 =I/?, 8= Gi, and {g(r)} = i{%(f)}.

6. Substitute {b(t)} into (33) and obtain A(p).

7. Return to 2 for next value of pLkl until **_k = 1._**

8. Choose ^x and & associated with the smallest A(k) as the best estimates.

It is useful to plot A(p) against p and to approximate the plot with a smooth curve; the minimum of this curve should be close to the same p, as is the minimum A(p). In those rare cases when this does not hold, one should consult Reference [5]. When other data than {a(t)} are available, the algorithm can be modified accordingly.

**_THL HEMISPHERIC SEASONAL SWING_**

P&gents causing upper respiratory illness tend to occur during the colder months, when conditions are best for person-to-person spread. Accordingly, the timing of epidemics in cities in the northern and southern hemispheres is affected by the beginning and ending of the colder months. In order to model this :easonal swing in the most parsimonious fashion, the cities modeled are distrbuted into three zones: northern, southern, and tropical, with the variable Sn, coded 1, - 1, and 0, respectively, indicating in which zone city _i_ is locited. For cities in the northern and southern zones, seasonal alterations which affect spread of the agents are assumed to be pronounced; for cities in the tnpical zone they are assumed to be absent.

Fo the northern and southern zones, the dates Ti and **_T2_** correspond to the btginning and end of the epidemic season in the northern zone. Con-

versely, **_T,_** and **_Tl_** correspond to the epidemic season in the southern zone. The daily infectious contact rate is reduced by a factor of 0.1 during the nonepidemic period, producing the following seasonal pattern in each zone:

Northern zone (Sn, = 1):

Southern zone (Sn, = - 1):

Tropical zone (Sn, = 0):

For influenza pandemics, the calendar dates for **_Tl_** and **_T2_** are set at 1 October and 1 April, respectively.

_ALGORITHMS FOR COMPUTATION_

The forecast is accomplished by stepping through the first set of algorithms given in [2]. We give a brief description of these algorithms here. Algorithm 1 (infection process): Sets up the distributions (S), (6), given the distributions (2)-(4). Algorithm 2 (local influenza): Steps through Equations (14)-(16), (19)-(20) in the initial city i,. Algorithm 3 (free parameters): Estimates the free parameters LY, X from data for the initial city i, using the algorithm given after Equation (331. Algorithm 4 (initial conditions): Computes t, from (23) and sets mitial conditions for algorithm 6 using Equations (24)-(26). Algorithm 5 (transport operator): Applies the operators **_E_** and D as given by Equations (37) and (8) respectively. Algorithm 6 (global influenza): Steps through Equations (7) (C)-(13), i=1,2 ,...,n.

A seventh coordinating algorithm also is given to direct the timng and movement of flow as the computer passes through the above six algorithms. Given this set of algorithms, it is fairly easy to write down the compllter code in any standard computer language, e.g., **FORTRAN** or **PL/I.**

14 LEONID A. RVACHEV AND IRA M. LONGINI, JR. FORECASTING OF THE 1968-1969 INFLUENZA PANDEMIC

In July 1968, a new strain of influenza A, i.e., influenza A(H3N2), caused a major epidemic in Hong Kong. This influenza virus, which probably originated in southern China, subsequently swept the globe, terminating its first wave late in 1969 [15]. It was subsequently given the name Hong Kong influenza. The model described in the previous section is used to forecast the influenza pandemic of 1968-1969 in 52 cities based only on background data and the first half of the epidemic curve in Hong Kong.

_THE DATA_

The population sizes for each city, p,, in 1968, were taken from demographic reference books and are given in Table 1. Also given in Table 1 are the estimates for the transportation matrix taken from international air transport statistics [16-221. The upper triangle of this symmetric matrix has 440 nonzero entries; e.g., an average of 68 individuals traveled between London and Sydney during each 24hour period in 1968.

The distribution of the length of the latent period, f(7), was the same as that used by Elveback et al. [23] for simulating influenza A epidemics. The distribution of the length of the infectious period, g(7), was taken from past Soviet work [5, 241. Then h(7) was computed by subtraction, and Y(T) and **&(T)** were computed using Equations (5), (6), respectively. The distributions are given in Table 2, and we see that **T, = 2** and **TV =** 8.

_ESTIMATION OF FREE PARAMETERS_

Hong Kong was taken as the initial city, and therefore we set i, = 10. The only source of morbidity data for Hong Kong is that of Chang [25], where the weekly morbidity from nine state clinics is given. Extrapolating the sequence {a(t)} from the weekly totals does not produce a stable sequence

TABLE 2”

|||Infe|ction|Process|Distri|butions|||||
|---|---|---|---|---|---|---|---|---|---|---|
|Distribution|0|1|2|3|4|5|6|7|8|9|
|f(T)|1.00|_0.70_|_0.20_|_0.00_|_0.00_|_0.00_|_0.00_|_0.00_|_0.00_|_0.00_|
|_g(7)_|_0.00_|_0.30_|_0.77_|_0.82_|_0.54_|_0.30_|0.15|_0.06_|0.01|0.00|
|h(T)|0.00|0.00|_0.03_|_0.18_|_0.46_|_0.70_|_0.85_|_0.94_|_0.99_|1.00|
|Y(T)|_0.30_|_0.70_|1.00|0.00|0.00|0.00|0.00|0.00|0.00|0.00|
|S(7)|0.00|0.10|_0.20_|_0.34_|_0.44_|_0.50_|_0.60_|_0.83_|1.00|0.00|

“From Belova et al. [2].

‘Tlrne since initial day of infection.

**MODEL FOR GLOBAL SPREAD**

for estimating h and a, although such a sequence is useful for approximating p. Chang [25] reported 250 notifications during the first week of the epidemic and 1150 during the second week. Using this information, we extrapolate fi = (1150/250)“’ = 1.2436. Thi s value of p compares well with the value estimated for the influenza A(H3N2) epidemic during January-February of 1969 in the Soviet city of Kuibyshev. From the Kuibyshev data, F = 1.24 was estimated from a proper sequence {a(t)} (see, [5, p. 2041 and, [24, p. 531). This estimate was subsequently used to produce a very good forecast of the daily influenza morbidity in 40 Soviet cities (see, [5, p. 4771 and [24, p. 561). The closeness of these two estimates is remarkable considering that different methods were used to estimate p for the two cities. We further note that Kuibyshev is in the northern zone while Hong Kong is in the tropical zone, and that the estimates were made during different seasons. The estimate F = 1.24 was thus taken as the best estimate and used for the estimation of h and cy. Substituting p =1.24 into Equation (28) yields s = 0.641 and therefore Cu = 0.641.

The population of Hong Kong in 1968 was about 3.9 million people. Thus, from Equation (19) we set St0 (0,O) = urO (O,O)h, = 39, and we also computed the initial conditions ~(0, - r), r = 1,2,. . . ,8, from (19). Then the sequence {W(i)} = { w(i)h6} was computed via Algorithm 2. From (13) it is easy to see that the sequences W(i) and b(i) peak at the same time, I,,,, . This time was found to be i,, = 44. The calendar time, I,, , when (a(t)} reached its peak was extrapolated to be 27 July 1968. By aligning t,, with Lx and counting back, the calendar time corresponding to i = 0 was found to be 13 June 1968.

In order to estimate X and a, the computed (from Algorithm 2) number of reported illness in Hong Kong up to the peak of the epidemic, Sb( i,,) = C&b(i), was set equal to the observed number Sa( t,,). The latter number was estimated to be 292,000 individuals from Chang’s data [25]. From Equations (13), (30) we have

and

where w(t) is computed using Algorithm 2 with X =x = 1 and OL = 5 = 0.641. From Equations (34) and (35) we have

**LEONID A. RVACHEV AND IRA M. LONGINI, JR.**

and we estimate r by

and ^x=x/i=l.OS, &=?&=0.61.

The value of t, was computed from Equation (23) and was found to correspond to 12 July 1968. Accordingly, the initial conditions (24)-(26) were set. The forecasting time horizon was set at _T =_ 440 days, which yields a forecast up to 26 September 1969. However, since data were used from Hong Kong up to 27 July 1968, the actual forecast was over a 425 day period. During the first attempt at modeling the 1968-1969 influenza pandemic it was observed that epidemics in cities began too early because of small fractions of latent individuals, e.g., 0.001 latent individuals, passing through the transportation network and initiating epidemics. The problem did not arise previously when the model was applied within the USSR territory and the duration of the epidemic process usually did not exceed three months. This problem was circumvented by constructing an operator, _E,_ that allows latent individuals at a particular stage to be present in a city i only if the approximate expected sum of these individuals in city i and those entering from the other connected cities is at least one. The form of this operator is as follows:

The physical interpretation of _E_ is most apparent if we assume that the epidemic is peaking at time t = t* in city i. This implies that

since **_71_** is small. Then, the total number of latents in city i at time t = t* is

Substituting (38) into (39) yields

Thus, the factor C:,,f( T) is the expected number of latents in all classes for each new latent when the epidemic is peaking. In order to forecast the 1968-1969 influenza pandemic, Equations (lo)-(12) were modified by applying the operator _E_ to all 3[ u, (7, t)].

### THE FORECAST

_The_ results of the forecast in terms of predicted daily reported morbidity, { b,(t)}, versus observed daily reported morbidity, { ai( t)}, are given in Figure 1. The observed values were taken from World Health Organization sources [26-301. For some cities the data were quite detailed, but for many cities only the duration and peak period of influenza activity were available. The most conspicuous disadvantage of the data is the absence of empirical information on influenza activity in many of the cities modeled. Probably, in the majority of cases, this means that there was no epidemic in these cities. It is hard to imagine that no information would have reached the World Health Organization had epidemics occurred at least in the territories around the cities in question. Only Havana was predicted not to experience influenza activity over the time period of the simulation. Nevertheless, the occurrence of cities not experiencing significant influenza activity during the pandemic is consistent with the basic premises used in building the model, since the infectious contact rate in cities is decreased during the “nonepidemic” period in the northern and southern zones. In Figure 1, we see that on the space scale of the globe and the time scale of a year the predicted epidemic course generally corresponds to the outline of the real course of the pandemic.

## DISCUSSION

The original global model was formulated as a system of integrodifferential equations with partial derivatives [lo]. In order to develop the first step of computer algorithms briefly discussed in this paper, the system of difference equations (7)-(13) was formulated as the discrete analog of the original system of equations. A second set of algorithms also has been developed to forecast the global spread of an infectious agent which spreads like the influenza virus but exhibits a higher case fatality rate like the agent of Legionnaire’s disease. In this case, the rapid isolation of exposed and infective individuals is important. Accordingly, the model is expanded to incorporate isolated states, and vital dynamics are added to account for high case fatality rates, i.e., p, becomes a dynamic variable. More advanced methods are used to estimate the free parameters A and (Y where p is not treated as a constant but rather as a continuous function. Further details are available in [2].

With regard to the forecast of the 1968-1969 influenza pandemic, the most time-consuming task was the construction of the transportation matrix.

<!-- Start of picture text -->
1Each  days: 0 for  the four dayspandemic.duringinfluenzaoccurred. . . . . .two days in each month.per lo5 over four calendar,this indicates. . . . . . --++++, + --...  incidence..,.  .++f+r+ . . . . . . ..--..-  a(r) course of the 1968-1969months..,morbidity..r,...  I  h(f) and actualrepion.the daily forecastedIrepresentsplot of the forecasteddata am joint wit/l Ihe surro”“di”g  symbolsA schematicWhen a symbol falls directly on a border betweenCairo  Kinshasa  * Empirical1  026  26  FIG.  1.of the following  b,(t) < 10, - for 10 I b,(r) I 100, + for 100 > b,(r), and i_ when the peak in morbidity  indicated.<!-- End of picture text -->

<!-- Start of picture text -->
lines  lines are  whenparallelindicated;then the parallelthe period of peak activitythat three of the four days were in the  is given by the lines above the symbols. A  was reported,from the city or regionin time. towards  .was reportedof the actual pandemic  the direction,If only the peak periodFIGURE 1  (continued)  .activityThe prevalence  indicateinfluenza  was reported.  from Belova et al. 121.)from the left or from the right, this indicates(Redrawnthe borderthat significanttouchesby short solid lines. The arrowsthat a peak in morbidityIf the symbol  month to the right or left, respectively.  solid line indicates  indicate  surrounded  peaks were not reported..<!-- End of picture text -->

_20_

LEONID A. RVACHEV AND IRA M. LONGINI, JR.

For this first application, only the daily intercity airline passenger turnover was used for the 52 cities modeled. Numerous technical difficulties had to be overcome. For example, many passengers going from city i to _j_ may have a short intermediate stop in some other city, _k._ However, the airline statistics would record the flow from cities i to _k_ and _k_ to j separately, thus inflating the estimated number of individuals who are actually staying in the cities involved. This difficulty, as well as others, had to be resolved by considering that the transportation matrix is not a separate empirical source of data but rather a set of parameters that have to work in concert with the state equations and the estimated population sizes of cities of departures.

In order to make the forecast more realistic, it is necessary to expand the number of cities modeled from 52 to at least 152. It is also desirable to refine the transportation matrix to include other sources of transportation such as ground transportation and the movement of freight personnel. There also should be a separate transportation matrix for each day of the week in order to simulate the weekly periodicity of the world timetable of airflights. Another complication involves the modeling of infected individuals. It was assumed that all infectious individuals were ill. However, a certain fraction of infected individuals are asymptomatic for influenza [23]. Since it would be hard to separate this factor (i.e., pathogenicity) from the estimation of /3, asymptomatic individuals were not modeled separately. The model with asymptomatic individuals is given elsewhere [13].

In conclusion, the model was successful in forecasting the broad patterns of the geographic spread of Hong Kong influenza. This lends credence to the theoretical correctness of the concepts used to build the model. The length of the forecasting interval, which proceeded from 27 July 1968 to 26 September 1969, may indeed be a milestone since hardly anybody has ever predicted, even roughly, any daily course of events in the world society for such a period-about 425 days.

### GLOSSARY OF EPIDEMIOLOGICAL TERMS

Agent. An entity which causes disease (e.g., an influenza virus). _Epidemic._ Unusually frequent occurrence of disease compared to background level (e.g., outbreak of disease in a single city). _Incubation period. The_ period of time beginning when an individual first harbors an agent and ending when that individual begins to manifest symptoms of disease.

_Infected._ Harboring an agent of disease. _Infectious period. The_ period of time when an infected individual can spread the agent to other individuals. This period begins at the end of the latent period and usually ends with recovery.

_Lutent period. The_ period of time beginning when an individual first harbors an agent and ending when that individual becomes infectious.

_21_

### MODEL FOR GLOBAL SPREAD

_Pandemic._ An epidemic which includes significant outbreaks in many regions of the world. Puthogenicity. A measure of the ability of an agent to cause illness once the agent has infected an individual.

_L. A. Rvachev would like to express his gratitude to V. E. Kvitka, Deputy Director and M. L. Petryanova, Senior Researcher, of the Research Institute of the Ministty of Civil Aviation, U.S.S.R.; E. N. Chernvochkin, Department Manager of Automated Control Systems, of the Sklifosovsky Institute; V. A. Becketova, G. P. Busuyok, Y V. Gudkova, Research Workers at the Gamaleya Institute; and V. Z. Sotnikov at the Institute of Applied Mathematics of the Academy of Sciences of the U.S.S.R._

_I. Longini would like to thank P. E. M. Fine for introducing him to the work described here._

## REFERENCES

- 1 E. D. Kilbourne, _The lnfluenzu Viruses und Influenzu,_ Academic, New York, 1975. 2 L. A. Belova. J. W. Donovan, P. E. M. Fine, D. W. Fraser, M. B. Gregg, L. A. Rvacbev, V. A. Shashkov, and V. I. Vasilyeva, Experiment on pandemic process modelling (Part I-influenza), Unpublished manuscript (in Russian and English), 1983.

- 3 0. V. Baroyan and L. A. Rvachev, Deterministic epidemic models for a territory with a transport network (in Russian), _Kiherneriku, No. 3,_ pp. _67-74 (1967)._

- 4 L. A. Rvachev, Computer modelling experiment on large-scale epidemic (in Russian), _Dokl. Akud._ Ncluk _SSSR_ 180(2):294-296 (1968).

- 5 0. V. Baroyan, L. A. Rvachev, and Y. G. Yvannikov, _Modeling und Forecusting of Influenzu Epidemics for Terriroty of the U.S.S.R._ (in Russian), Gamaleya Inst. of Epidemiology and Microbiology, Moscow, 1977.

- 6 0. V. Baroyan, L. A. Rvachev, K. Frank, et al., Model of influenza epidemics spread through the territory of Bulgaria and its significance (in Bulgarian), J. _Eprdemiol. Microhiol. Jnfecr._ Dis. (Soficr) 15(3):168-173 (1978).

- 7 0. V. Baroyan, V. V. Basilevsky, V. V. Ermakov, et al., Computer modeling of influenza epidemics for large-scale systems of cities and territories (in Russian and English), Working Paper for W.H.O. Symposium on Quantitative Epidemiology, Moscow, 23-27 Nov. 1970.

- 8 0. V. Baroyan, L. A. Genchikov. L. A. Rvachev, and V. A. Shashkov, An attempt at large-scale influenza epidemic modelling by means of a computer, _Bull. Inrernur. Epidemiol. Assoc. 18:22-31 (1969)._

- 9 _0._ V. Baroyan, L. A. Rvachev. V. V. Basilevsky, et al., Computer modelling of influenza epidemics for the whole country (U.S.S.R.), _Ado. Appl. Pro/x&. 3~224-226 (1971)._

- 10 _0._ V. Baroyan. G. A. Mironov, and L. A. Rvachev, An algorithm modeling global epidemics of mutant origin, _Progrumming_ and Comput. _Software_ 6(5):272-277 (1981) English transl. from _Programmirovunie, No. 5,_ pp. 73-79 (1980) (in Russian).

- **11** N. T. J. Bailey, _The Muthemutical Theoy of Infectious Diseases and its Applrcutrons,_ Charles Griffin, London, 1975.

- 22 LEONID A. RVACHEV AND IRA M. LONGINI, JR.

- 12 P. E. M. Fine, Background paper, in **_Influenza Models -_** Prospects **for** **_Development and Use_** (P. Selby, Ed.), MTP Press, Boston, 1982, pp. 18-85.

- 13 L. A. Belova et al., New influenza epidemic model for the U.S.S.R. territory (in Russian), presented at Seventh International Symposium on Influenza, Lenningrad, 10 Dec. 1982.

- 14 C. C. Spicer, The mathematical modelling of influenza epidemics, hit. **_Med. Bull. 35:23-28 (1979)._**

- 15 W. C. Cockbum, P. J. Delan, and W. Ferreira, Origin and progress of the 196881969 Hong Kong influenza epidemic, Bull. **_M/id. Hlth. Org. 41:345-348 (1969)._**

- **_16 Air Trunsport Stntistics, international Air Transport, 1980._** Dept. of Trans., Canberra, Australia, June 1981.

- 17 J. W. Donovan, Australian International Airport Traffic, Dynamics 1968-1980. Working Paper.

- 18 ARC **_World Airyvs Guide:_** (a) Part One, (b) Part Two, ABC Travel Guides, Ltd., Dunstable. Beds, U.K., Aug. 1981.

- 19 **_Official Airline Guide,_** North American ed., OAG Inc., Oak Brook, Ill., Oct. 1981. 20 **_Officrul Airline Guide,_** Worldwide ed. OAG Inc., Oak Brook, III.. Dec. 1981.

- 21 Data from the International Civil Aviation Organization for the years 1968-1982. 22 G. P. Busuyok. V. A. Becketova, and V. P. Charlamov, The methods of epidemiological modelling of the U.S.S.R. passenger traffic (in Russian), presented at Seventh International Symposium on Influenza, Leningrad, Dec. 1982.

- 23 L. R. Elveback, J. P. Fox, E. Ackerman, et al.. An influenza simulation model for immunization studies, **_Amer. J. Epid. 103:152-165 (1976)._**

- **_24 0._** V. Baroyan and L. A. Rvachev. Mathematics and epidemiology (in Russian), in **_Znanie,_** Moscow, 1977, pp. l-64.

- 25 W. K. Chang, National influenza experience in Hong Kong, 1968, **_Bull. Wld. Hlth. Org. 41:349-351 (1969)._**

- **_26_** International Conference on Hong Kong Influenza, **_Bull. W/d. Hlth. Org. 41:345-414 (1969)._**

- **_27 Week!v Epidemiological Record. No. 34-52._** Wld. Hlth. Org.. Geneva, 1968.

- 28 **_Week!v Epidemrologicul Record, No. l-40,_** Wld. Hlth. Org.. Geneva, 1969.

- 29 **_W/d. Hlth. Stutist. Rep. (Geneva) 22. No. 7 (1969)._**

- **_30 Wld. Hlth. Statist. Rep. (Geneva) 23, No. 7 (1970)._**
