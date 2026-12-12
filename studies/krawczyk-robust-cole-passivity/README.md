# What can a good fit at 50 frequencies miss?

One spike at 5 kHz is enough to give the two-dispersion least-squares objective two strict local minima. Both circuits are passive. And a different circuit can agree with the uncorrupted sweep to within one part in ten million at **every** measured frequency and still have negative resistance between 500 and 582 kHz.

**Status is claimed.** All experiments here are synthetic. The [pilot](../../README.md) counts 305 exams coded “could not be fit” and 602 other non-excellent completed fits. Neither count tells us which failure mode occurred. This study uses the [Hydra 4200 labels](../../pilot/cole.py) and the [aggregate pilot certificate](../../results/pilot-2026-10-31/certificate.json) for scale. It evaluates no participant, survey outcome or proprietary fitter.

## Replay

From the repository root with Python 3.12, the [pinned pilot packages](../../requirements.txt) and a C11 compiler with libm, run

```sh
export CUDA_VISIBLE_DEVICES="" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
cd studies/krawczyk-robust-cole-passivity
python3 -I -B check.py
python3 -I -O -B check.py
python3 -I -B -W error check.py
python3 -I -B check.py --sanitize
python3 -I -B check.py --full
```

Each command prints aggregate JSON and fails on a missed check. The first four use 256 sweeps per condition. The last uses 13,276 **per condition**. Builds go to a temporary directory. The default is `-O3 -std=c11 -Wall -Wextra -Werror`. The sanitised build replaces optimisation with `-O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=all`.

For the rational checks alone, `python3 -I -B check.py --exact` needs only the standard library. Optional discovery with `python3 -I -B search.py` uses mpmath 1.4.1. Repository CI covers the existing pilot and guards. Run the study commands separately.

## MODEL · Controlled refits

[benchmark.py](benchmark.py) checks all BIXS and BIXC column names against the [pilot](../../pilot/cole.py), including 50 kHz at zero-based index 21, and uses its forward model with $Z=R-j|X|$. The 50 labels run from 5 to 1000 kHz. [check.py](check.py) also exercises the parameter example from the [pilot perturbation test](../../tests/test_pilot_fits_verify.py).

With seed 4200, independently draw uniform $R_0$ in 430–830 Ω, $R_\infty/R_0$ in 0.50–0.75, $f_c$ in 24–110 kHz, $\alpha$ in 0.61–0.91 and cable delay in 4–90 ns. Reuse each circuit and its Gaussian noise (SD 0.0005 times local magnitude per component) across corruptions. Add 20–70% of local magnitude to either R or X at scattered labels, or to X at the highest labels. Five spikes give 10%. Alternating 12 and 13 gives 25% over each matched cohort.

[refit.c](refit.c) reads 50 increasing whitespace-separated triples `kHz R X` per sweep. The `ols` baseline runs single-start Levenberg–Marquardt on the pilot's relative complex residual, starting at 50 kHz, 0.7 and zero delay. Both C fits project onto the real span of the delayed constant and dispersion at fixed nonlinear parameters by solving the weighted normal equations. They clamp $f_c$ to 1–1000 kHz, $\alpha$ to 0.3–1 and delay to ±100 ns. The baseline allows unphysical linear coefficients. The separate `pilot` comparison runs the actual bounded SciPy fit on the first 32 matched sweeps in each condition.

The `robust` fit starts at five shapes. At each it projects on 16 disjoint interleaved triples, scores the best 35 of 50 complex residuals by absolute squared magnitude, then updates that binary mask after accepted steps. Even 13 corrupted labels leave at least three clean triples. Two final relative fits restore points within five retained RMS errors (floor $10^{-8}$ Ω). It requires positive resistances and dispersion. This searches for a high-breakdown trimmed fit. Clean triples alone cannot guarantee convergence, a global optimum or a breakdown point for the implemented heuristic.

Both modes print `R0 Rinf fc_kHz alpha Td_ns`. Mode `debye` fixes alpha at one. Undelayed `double` and `double-ols` use unweighted errors and print `Rinf A1 fc1_kHz A2 fc2_kHz` in increasing corner order. Exit 2 signals invalid input and 3 a failed fit. A finite estimate can still be poorly identified.

## VERIFIED · Finite replay on synthetic sweeps

The table gives absolute relative $f_c$ errors in percent. The last two columns count errors above 10% on the same sweeps. On noiseless data the largest relative $f_c$ error for either C fit was below $2\times10^{-14}$. Noise alone imposed a small cost.

| Condition | LS median | Robust median | LS p95 | Robust p95 | LS count | Robust count |
|---|---:|---:|---:|---:|---:|---:|
| Noiseless | <0.00001 | <0.00001 | <0.00001 | <0.00001 | 0 | 0 |
| Noise only | 0.10645 | 0.10660 | 0.414 | 0.415 | 0 | 0 |
| Scattered 10% | 15.445 | 0.112 | 80.859 | 0.434 | 8,654 | 0 |
| Scattered 25% | 30.416 | 0.123 | 98.282 | 0.478 | 10,841 | 0 |
| High X 10% | 25.678 | 0.129 | 49.392 | 0.552 | 12,274 | 0 |
| High X 25% | 28.871 | 0.243 | 346.190 | 1.253 | 11,144 | 0 |

The JSON vectors give relative errors in $R_0,R_\infty,f_c$, absolute errors in $\alpha,T_d$ (ns for delay), then RMS of relative complex prediction errors against the **clean** curve. At 25% high X the median delay error was 52.54 ns for LS and 0.258 ns for the robust fit. One local optimised full replay measured 10,799 LS and 2,651 robust spectra/s across the six conditions, including subprocess startup and pipe I/O in batches of up to 256, excluding Python synthesis and scoring. Timing varies by machine.

For the first 256 scattered 25% sweeps, take 50 kHz phase and the five robust features after projecting out an intercept and phase. Score absolute inner products of centred, unit-length columns with independent Gaussian labels. Use the same 999 permutations of the labels across the six tests, $p=(1+\#\{T_b\ge T\})/1000$, then Holm step-down at 0.05. The minimum possible adjusted p is $m/(B+1)=0.006$. With seed 912, **10 of 256** null families had any rejection. Adding a signal from the residualised $f_c$ column gave adjusted p 0.006. This checks calibration under exchangeable labels. It says nothing about incremental prediction for a real outcome.

## CHECKER · Stationarity and identifiability

Use $t=50/f_c$ with frequencies in kHz, equivalently $2\pi\cdot50000\,\tau$. For one or two Debye branches use $Z=R_\infty+\sum A_k/(1+j f t_k/50)$. For the rational Cole example set $z=j f t/50$ and replace $z^\alpha$ by its [2/2] Padé approximant at one, $P(z)/Q(z)$, where

$$P(z)=(1-\alpha)(2-\alpha)+2(4-\alpha^2)z+(1+\alpha)(2+\alpha)z^2,\qquad Q(z)=z^2P(1/z).$$

The model is $[R_\infty+(R_0-R_\infty)Q/(P+Q)](1-jy)/(1+jy)$ with $y=355 f T_d/(113\cdot10^6)$ for delay in ns. Here $R_0,R_\infty$ are coefficients. The approximant changes the asymptotes. Its largest relative discrepancy against the transcendental pilot on this example is 2.482%. Only this rational surrogate receives a Cole stationarity certificate.

[isolate.py](isolate.py) shares no model or derivative code with either numerical solver. For stacked R and X errors $e$, it differentiates $L=e^Te/2$ twice using rational jets. The normal equations are $g=J^Te=0$ and $H=J^TJ+\sum e_i\nabla^2 e_i$. It rounds interval contributions outwards to multiples of $10^{-42}$ before summing. A rational inverse of the centre Hessian rounded to 36 places supplies $C$.

For a box $X$ centred at $c$ with common radius $r=10^{-20}$, each row must satisfy

$$|(Cg(c))_i|/r + \sum_j \sup |(I-CH(X))_{ij}| < 1.$$

Thus $x\mapsto x-Cg(x)$ maps the closed box into its interior and is a contraction. Since $C$ is invertible, its unique fixed point is the unique stationary point there. Symmetric elimination by congruence bounds the inertia throughout the box by signed pivots. Ambiguous pivots fail closed.

## PROVEN · Consequences of the checked rational inequalities

[cases.py](cases.py) starts from 350 Ω plus branches of 100 Ω at 500 kHz and 20 Ω at 100 kHz. Add $50-50j$ Ω at 5 kHz alone. The checker separates three ordered boxes with $t_1<t_2$, excluding pole relabelling, and bounds their losses in Ω².

| Type | Loss enclosure | Inertia (−, 0, +) |
|---|---|---|
| Minimum | [2210.771, 2210.772] | (0, 0, 5) |
| Minimum | [2409.266, 2409.267] | (0, 0, 5) |
| Saddle | [2410.861, 2410.862] | (1, 0, 4) |

The C starts `double-ols 5 400` and `double-ols 50 400` approach the respective minima. The trimmed fit recovers the planted circuit. With equal 50 kHz corners and two 75 Ω branches, transferring amplitude between branches leaves the sweep invariant. The exact zero-loss Hessian has inertia (0, 2, 3) and inversion fails. The one-branch and Padé examples instead have positive definite Hessians. These are local statements. The finite checker itself has no formal verification.

### Between the labels

[passivity.py](passivity.py) uses the positive scaling $s=j f$ in kHz after removing delay. Each positive branch $A c/(s+c)$ has positive real part and $X=-\Im Z\ge0$ for all finite nonnegative frequencies. Interval bounds cover every fitted parameter box over all 49 adjacent bands. For Padé, writing $w=3\alpha/(4+2\alpha^2)$, the dispersion factor splits into a constant $1/2-w$ and two Debye branches of weight $w$. Their dimensionless corners have product one and sum $(16-4\alpha^2)/(4+2\alpha^2)>2$. This gives rational enclosing boxes even for irrational corners.

The checker expands $Z(j f)=(P-j f Q)/D$ in $f^2$ and applies Sturm counts to the midpoint polynomials on the nonnegative axis. The positive branch argument covers the entire parameter box. Stable proper circuits have $Z(s)-Z(\infty)=O(1/s)$ and no pole on the closed right half-plane, so contour integration gives the subtracted Kramers–Kronig identity in the module. Positive real boundary values and a positive limit imply positivity inside by the harmonic minimum principle, making $iZ(-iz)$ Herglotz in the upper half-plane.

Add $a b s/(s^2+b s+541^2)$ to the clean circuit with $b=10^{-6}$ kHz. Both attacks have positive R and X and relative complex error at most $10^{-7}$ at all labels. Sturm checks and interval Horner evaluation certify negative R from 541 kHz for $a=-1000$ Ω and negative X from $541-b/2$ kHz for $a=200$ Ω, each over a width $b/64$. The second remains positive-real. Capacitive sign is a separate restriction. These deliberately narrow resonances demonstrate what sampling can miss, without estimating how often it happens.
