"""Exact synthetic Xitron cases. Candidate centres are untrusted inputs."""
from fractions import Fraction as Q
from itertools import combinations

import passivity
from isolate import inertia, isolate, normal, require

GRID = (5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 23, 25, 28, 31, 35, 39,
        43, 50, 54, 60, 67, 75, 83, 93, 100, 115, 128, 143, 159, 177, 200, 220, 245, 273,
        304, 339, 378, 421, 469, 500, 582, 649, 723, 806, 898, 1000)

# Independently rediscoverable with search.py. No solver code is imported.
TRAP = [tuple(map(Q, row.split())) for row in (
    "356.7474475272520048168336850807884 110.0190236685726902959203471835216 "
    "0.1268815359110080958077247075903453 28.23775596881903973804021556754022 "
    "12.85142479668711356843636365209546",
    "352.3012883560033592434412370919403 105.8974020829662488237792414359347 "
    "0.1101078479582224820212536063327466 15.53944736097929907537817757119486 "
    "1.074849117614884711056101321175108",
    "353.4170990428790714226275222697655 107.5916517741106347290692537610207 "
    "0.1149346508248520777019971799460985 13.79254432817251744926839102809519 "
    "1.624956541988575974755853388263336")]


def sweep(r_inf, terms, spike=0):
    rows = []
    for f in GRID:
        bump = spike if f == 5 else 0
        r = r_inf + bump + sum(Q(a*c*c, c*c+f*f) for a, c in terms)
        x = bump + sum(Q(a*c*f, c*c+f*f) for a, c in terms)
        rows.append((f, r, x))
    return rows


def cole_fixture():
    """R0=600, Rinf=360, fc=50 kHz, alpha=3/4, delay=40 ns.

    Evaluate as a quotient of complex polynomials P,Q directly, independently
    of the real jets. Q(z) reverses the coefficients of P(z).
    """
    rows = []
    for f in GRID:
        u, y = Q(f, 50), Q(355*40*f, 113*10**6)
        # 16 P = 5 + 110 z + 77 z²
        p, q, b = 5-77*u*u, 77-5*u*u, 110*u
        # (360 P + 600 Q)(1-j y) / ((P+Q)(1+j y))
        a, c = 360*p+600*q, 960*b
        nr, ni = a+c*y, c-a*y
        dr, di = p+q-2*b*y, 2*b+(p+q)*y
        d = dr*dr+di*di
        rows.append((f, (nr*dr+ni*di)/d, (nr*di-ni*dr)/d))
    return rows


def passive(grid, kind, box):
    """Send an enclosure of the entire stationary box to the passivity checker."""
    if kind == "debye":
        require(all(v.lo > 0 for v in box), "nonpositive Debye parameter")
        base = box[0]
        terms = [((a.lo, a.hi), (50/t.hi, 50/t.lo)) for a, t in zip(box[1::2], box[2::2])]
    else:
        # After undoing delay, the Pade response splits into two Debye
        # branches. Their dimensionless corners have product 1 and sum s>2.
        r0, ri, t, a, _ = box
        require(0 < a.lo and a.hi < 1 and t.lo > 0, "outside Pade domain")
        w = 3*a/(4+2*a*a)
        s = (16-4*a*a)/(4+2*a*a)
        require(s.lo > 2, "no distinct real poles")
        amp = (r0-ri)*w
        base = ri+(r0-ri)*(Q(1, 2)-w)
        # Both corners lie in (1/s,s), avoiding irrational root evaluation.
        terms = [((amp.lo, amp.hi), (50/(s.hi*t.hi), 50*s.hi/t.lo))]*2
    return passivity.certify_debye(grid, (base.lo, base.hi), terms)


def run():
    trap = sweep(350, [(100, 500), (20, 100)], 50)
    cases = [("debye", tuple(map(Q, (350, 150, 1))), sweep(350, [(150, 50)])),
             ("cole", tuple(map(Q, (600, 360, 1, "3/4", 40))), cole_fixture())]
    cases.extend(("debye", point, trap) for point in TRAP)
    results, roots = [], []
    for kind, centre, data in cases:
        require(tuple(row[0] for row in data) == GRID, "label mismatch")
        box, loss, signs, ratio = isolate(kind, centre, data, Q(1, 10**20))
        expected = (1, 0, 4) if centre == TRAP[-1] else (0, 0, len(centre))
        require(signs == expected, "wrong inertia")
        bounds = passive(GRID, kind, box)
        if data is trap:
            require(box[2].hi < box[4].lo, "possible label swap")
            roots.append((box, loss))
        else:
            require(normal(kind, centre, data)[0] == 0, "fixture mismatch")
        results.append(dict(model=kind, inertia=signs, loss_milli_bounds=[
            max(0, loss.lo*1000//1), -((-loss.hi)*1000//1)], contraction_ppb_ceiling=-((-ratio)*10**9//1),
            band_lower_milliohm=[Q(x)*1000//1 for x in bounds["band_lower_ohm"]]))
    for (box, loss), (other, value) in combinations(roots, 2):
        require(any(a.hi < b.lo or b.hi < a.lo for a, b in zip(box, other)), "overlap")
        require(loss.hi < value.lo, "objective intervals not strictly ordered")

    ridge = tuple(map(Q, (350, 75, 1, 75, 1)))
    rows = cases[0][2]
    loss, grad, hessian = normal("debye", ridge, rows)
    require(loss == 0 and not any(grad) and inertia(hessian) == (0, 2, 3), "ridge rank")
    try:
        isolate("debye", ridge, rows)
    except ArithmeticError as exc:
        require(str(exc) == "singular centre", "unexpected rejection")
    else:
        raise ArithmeticError("contracted on a continuum")
    return dict(isolated=results, ridge_inertia=inertia(hessian))
