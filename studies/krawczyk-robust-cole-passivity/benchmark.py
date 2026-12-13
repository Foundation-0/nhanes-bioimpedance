"""Controlled synthetic stress tests. Never reads participant data."""
import json
import subprocess
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "pilot"))
import cole
import cases

GRID = np.array(cases.GRID)
SCALE = 13276


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def schema():
    cert = json.loads((ROOT / "results/pilot-2026-10-31/certificate.json").read_text())
    check(cert["completed_exams_with_all_frequencies"] == cert["spectra_refitted"] == SCALE,
          "pilot aggregate changed")
    check(cert["excellent_n"] == 12369 and cert["code5_n"] == 305, "pilot fit counts")
    check(np.array_equal(GRID * 1000, cole.F_LABEL), "pilot grid")
    suffix = [f"{k:03d}K" for k in GRID[:-1]] + ["1M"]
    check(cole.R_COLS == ["BIXS"+s for s in suffix] and
          cole.X_COLS == ["BIXC"+s for s in suffix] and GRID[21] == 50, "BIX schema")


def predict(params):
    r0, ri, fc, a, td = params.T[:, :, None]
    return cole.cole_z(cole.F_LABEL, r0, ri*r0/(r0-ri), 1000*fc, a, td*1e-9)


def batches(size, rng):
    """Same underlying circuits, delay and noise in all matched arms."""
    p = rng.uniform([430, .5, 24, .61, 4], [830, .75, 110, .91, 90], (size, 5))
    p[:, 1] *= p[:, 0]
    clean = predict(p)
    scale = np.abs(clean)
    noisy = clean + .0005 * scale * (rng.normal(size=clean.shape) + 1j*rng.normal(size=clean.shape))
    check(np.all(noisy.imag < 0), "unexpected sign reversal")
    yield "clean", clean, p, clean
    yield "noise", noisy, p, clean
    order = rng.random(clean.shape).argsort(axis=1)
    spike = scale*rng.uniform(.2, .7, clean.shape)
    direction = np.where(rng.random(clean.shape) < .5, 1., -1j)
    for fraction, count in (("10", 5), ("25", 12 + np.arange(size)[:, None] % 2)):
        yield "contact"+fraction, noisy + spike*direction*(order < count), p, clean
        yield "highX"+fraction, noisy - 1j*spike*(np.arange(49, -1, -1) < count), p, clean


def encode(z):
    return "".join(f"{k} {r:.17g} {x:.17g}\n" for row in z
                   for k, r, x in zip(cases.GRID, row.real, -row.imag)).encode("ascii")


def fit(binary, mode, payload, count):
    start = perf_counter()
    out = subprocess.run([binary, *mode.split()], input=payload, stdout=subprocess.PIPE,
                         check=True, timeout=60).stdout
    duration = perf_counter()-start
    p = np.loadtxt(out.splitlines(), ndmin=2)
    check(p.shape == (count, 5) and np.all(np.isfinite(p)), mode+" output")
    return p, duration


def pilot_fit(z):
    estimates = []
    for row in z:
        m = cole.fit_spectrum(cole.F_LABEL, row.real, -row.imag)
        check(m and m["converged"], "pilot solver failed")
        re, ri = m["re"], m["ri"]
        estimates.append([re, re*ri/(re+ri), m["fc_khz"], m["alpha"], m["td_ns"]])
    return np.asarray(estimates)


def metrics(p, truth, clean):
    # Evaluate even nonphysical estimates, outside the contaminated training target.
    r0, ri, fc, a, td = p.T[:, :, None]
    z = (ri+(r0-ri)/(1+(1j*GRID/fc)**a))*np.exp(-2j*np.pi*GRID*td*1e-6)
    rms = np.sqrt(np.mean(np.abs((z-clean)/clean)**2, axis=1))
    err = np.abs(p-truth)
    err[:, :3] /= truth[:, :3]
    return np.column_stack([err, rms, ((ri <= 0) | (ri >= r0))])


def holm(p):
    p = np.asarray(p)
    order = p.argsort()
    adjusted = np.empty_like(p, dtype=float)
    adjusted[order] = np.minimum(1, np.maximum.accumulate(p[order]*np.arange(len(p), 0, -1)))
    return adjusted


def controls(phase, params):
    """Conditional feature scores against a fixed 50 kHz baseline under exchangeable labels."""
    rng = np.random.default_rng(912)
    b = 999
    phase = phase-phase.mean()
    phase /= np.linalg.norm(phase)
    features = params-params.mean(axis=0)
    features -= np.outer(phase, phase @ features)
    features /= np.linalg.norm(features, axis=0)
    design = np.column_stack((phase, features))
    m = design.shape[1]
    check(m/(b+1) < .05, "insufficient permutation resolution")

    def test(labels):
        # Matched permutations preserve dependence among all six scores.
        pool = rng.permuted(np.broadcast_to(labels, (b, len(labels))), axis=1)
        scores = np.abs(np.vstack((labels, pool)) @ design)
        p = (1+(scores[1:] >= scores[0]).sum(axis=0))/(b+1)
        return holm(p)

    nulls = np.array([test(rng.normal(size=len(phase))) for _ in range(256)])
    positive = test(features[:, 2] + .02*rng.normal(size=len(phase)))
    check(positive[3] <= .05, "missed injected fc signal")
    check(np.all(nulls >= m/(b+1)), "invalid Holm resolution")
    return dict(m=m, permutations=b, holm_floor=m/(b+1), null_trials=len(nulls),
                any_rejections=int((nulls.min(axis=1) <= .05).sum()),
                first_adjusted=nulls[0].round(5).tolist(), injected_fc_adjusted=float(positive[3]))


def run(binary, n):
    schema()
    rng = np.random.default_rng(4200)
    samples, timing = {}, {"ols": 0., "robust": 0.}
    for offset in range(0, n, 256):
        size = min(256, n-offset)
        for arm, z, truth, clean in batches(size, rng):
            payload = encode(z)
            results = samples.setdefault(arm, {"ols": [], "robust": [], "pilot": []})
            for mode in timing:
                fitted, duration = fit(binary, mode, payload, size)
                timing[mode] += duration
                results[mode].append(metrics(fitted, truth, clean))
                if offset == 0 and arm == "contact25" and mode == "robust":
                    null = controls(-np.angle(z[:, 21]), fitted)
            if offset == 0:
                results["pilot"].append(metrics(pilot_fit(z[:32]), truth[:32], clean[:32]))

    summary = {}
    for arm, runs in samples.items():
        summary[arm] = {}
        for mode, groups in runs.items():
            errors = np.vstack(groups)
            med, p95 = np.quantile(errors[:, :6], [.5, .95], axis=0)
            summary[arm][mode] = dict(n=len(errors), median=med.round(8).tolist(),
                                     p95=p95.round(8).tolist(), nonphysical=int(errors[:, 6].sum()),
                                     fc_over_10pct=int((errors[:, 2] > .1).sum()))
            if arm == "clean":
                summary[arm][mode]["max_error"] = errors[:, :6].max(axis=0).tolist()
                check(errors[:, :6].max() < (1e-4 if mode == "pilot" else 1e-8),
                      mode+" noiseless recovery")
            elif mode == "robust":
                check(p95[2] < .05 and p95[5] < .01 and not errors[:, 6].any(), arm+" robust tail")
        ls, robust = (summary[arm][key]["median"][2] for key in ("ols", "robust"))
        if arm == "noise":
            check(robust <= ls*1.1, "clean efficiency")
        elif arm != "clean":
            check(robust*10 < ls, arm+" failed to improve median fc tenfold")
    return dict(synthetic_per_arm=n, spectra_per_second={k: round(n*len(samples)/v)
                for k, v in timing.items()}, controls=null, arms=summary)
