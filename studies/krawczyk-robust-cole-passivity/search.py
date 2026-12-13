"""Numerical discovery of the two-Debye trap.

Eliminate the three linear parameters by least squares. At an interior
stationary point the residual must also be orthogonal to the derivatives
with respect to both time constants. Use mpmath to generate candidate
centres for the independent rational checker.
"""

import ast
from pathlib import Path

from mpmath import mp


# Take only the pilot's literal frequency list, avoiding its numerical imports.
pilot = Path(__file__).resolve().parents[2] / "pilot" / "cole.py"
LABEL_KHZ = next(ast.literal_eval(node.value) for node in ast.parse(pilot.read_text()).body
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id == "LABEL_KHZ")


def project(a, b):
    rows, response, da, db = [], [], [], []
    for f in LABEL_KHZ:
        s = mp.j * f / 50
        y = 350 + 100 / (1 + s / 10) + 20 / (1 + s / 2)
        if f == 5:
            y += 50 - 50 * mp.j
        u, v = 1 / (1 + s * a), 1 / (1 + s * b)
        for part in (mp.re, mp.im):
            rows.append([part(1), part(u), part(v)])
            response.append(part(y))
            da.append(part(-s * u**2))
            db.append(part(-s * v**2))

    design, target = mp.matrix(rows), mp.matrix(response)
    coef = mp.lu_solve(design.T * design, design.T * target)
    residual = design * coef - target
    return coef, (mp.fdot(da, residual), mp.fdot(db, residual))


def main():
    mp.dps = 50
    for seed in [("0.13", "12"), ("0.11", "1"), ("0.115", "1.6")]:
        a, b = mp.findroot(lambda x, y: project(x, y)[1], tuple(map(mp.mpf, seed)))
        (r, u, v), _ = project(a, b)
        print(tuple(mp.nstr(c, 34) for c in (r, u, a, v, b)))


if __name__ == "__main__":
    main()
