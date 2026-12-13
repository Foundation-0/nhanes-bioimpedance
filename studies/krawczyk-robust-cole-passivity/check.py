"""Offline study replay. Exact checks are standard-library only."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cases
import passivity
from isolate import Box, Q, isolate, require


def reject(operation, error, message):
    try:
        operation()
    except error as exc:
        require(message in str(exc), "unexpected rejection")
    else:
        raise ArithmeticError("negative control accepted")


def exact():
    reject(lambda: 1/Box(Q(-1), Q(1)), ArithmeticError, "across zero")
    reject(lambda: passivity.certify_debye(cases.GRID, (1, 1), [((1, 2), (-1, 2))]),
           ValueError, "positive interval")
    reject(lambda: passivity._circuit(1, [], (1, -1, 541)), ValueError, "unstable")
    rows = cases.sweep(350, [(150, 50)])
    reject(lambda: isolate("debye", (Q(351), Q(150), Q(1)), rows),
           ArithmeticError, "no strict Krawczyk inclusion")
    return {"stationarity": cases.run(), "passivity": passivity.run(cases.GRID)}


def engine(binary):
    import benchmark as b
    import numpy as np

    def data(rows):
        return np.array([complex(r, -x) for _, r, x in rows])

    def compare(mode, z, target, tol):
        got, _ = b.fit(binary, mode, b.encode([z]), 1)
        np.testing.assert_allclose(got[0], target, rtol=tol, atol=tol)

    z = data(cases.sweep(350, [(100, 500), (20, 100)], 50))
    compare("double", z, [350, 20, 100, 100, 500], 1e-7)
    for point, start in zip(cases.TRAP[:2], ("5 400", "50 400")):
        r, a, t, c, u = map(float, point)
        compare("double-ols "+start, z, [r, c, 50/u, a, 50/t], 1e-4)
    compare("debye", data(cases.sweep(350, [(150, 50)])), [500, 350, 50, 1, 0], 1e-7)
    # Repeat the pilot regression test's synthetic parameters on the full grid.
    p = [500, 500*1000/1500, 50, .7, 4]
    pilot = b.cole.cole_z(b.cole.F_LABEL, 500, 1000, 50000, .7, 4e-9)
    for mode in ("ols", "robust"):
        compare(mode, pilot, p, 1e-7)
    np.testing.assert_allclose(b.holm([.04, .01, .03, .6]), [.09, .04, .09, .6])
    for bad in (b"5 200", b"5 nan 4", b"5 200 4 5 200 4", b"5 -1 3", b"1"*160):
        proc = subprocess.run([binary, "robust"], input=bad, stdout=subprocess.PIPE, timeout=5)
        require(proc.returncode == 2 and not proc.stdout, "invalid C input accepted")
    rational = data(cases.cole_fixture())
    true = b.cole.cole_z(b.cole.F_LABEL, 600, 900, 50000, .75, 40e-9)
    return float(np.max(np.abs((rational-true)/true)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--exact", action="store_true", help="skip C and numerical benchmarks")
    mode.add_argument("--full", action="store_true", help="13,276 sweeps per arm")
    mode.add_argument("--sanitize", action="store_true", help="instrumented C build")
    args = parser.parse_args()
    report = exact()
    if not args.exact:
        import benchmark as b
        with TemporaryDirectory() as tmp:
            binary = Path(tmp) / "refit"
            flags = ["-O3"]
            if args.sanitize:
                flags = ["-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                         "-fno-sanitize-recover=all"]
                os.environ["ASAN_OPTIONS"] = "detect_leaks=1:halt_on_error=1"
                os.environ["UBSAN_OPTIONS"] = "halt_on_error=1"
            subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                            *flags, HERE / "refit.c", "-lm", "-o", binary], check=True)
            report["pade_max_relative_difference"] = engine(binary)
            report["benchmark"] = b.run(binary, b.SCALE if args.full else 256)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
