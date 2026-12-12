"""Exact sign certificates after removal of the cable delay. Use s = j f, f in kHz.

Z(s) = Rinf + sum A c/(s+c) + a b s/(s²+b s+h²), with optional last term.
Positive c,b,h put every pole in the open left half-plane. Hence G = Z-Z(∞)
is analytic on the closed right half-plane and O(1/s) at infinity. Closing
there with a small indentation gives the subtracted Kramers–Kronig relation
G(jf) = (j/pi) PV integral G(ju)/(u-f) du over the real line.

If Z(∞) > 0 and Re Z(jf) > 0 along the whole axis, the harmonic minimum
principle on large right half-disks gives Re Z > 0 inside. Equivalently,
i Z(-i z) is Herglotz on Im z > 0. X = -Im Z >= 0 for f >= 0 is an extra
capacitive sign condition. A stable inductor-like response can fail it.
"""

from fractions import Fraction as Q


def _require(ok, detail):
    if not ok:
        raise ValueError(detail)


def _q(value):
    if type(value) not in (int, Q):
        raise TypeError("expected exact integers or fractions")
    return Q(value)


# Ascending powers of x = f². Drop leading zeros, with () for zero.
def _trim(p):
    while p and not p[-1]:
        p.pop()
    return tuple(p)


def _plus(p, q):
    r = [Q(0)] * max(len(p), len(q))
    for t in (p, q):
        for i, a in enumerate(t):
            r[i] += a
    return _trim(r)


def _times(p, q):
    r = [Q(0)] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        for j, b in enumerate(q):
            r[i+j] += a*b
    return _trim(r)


def _eval(p, x):
    y = Q(0)
    for a in reversed(p):
        y = y*x + a
    return y


def _strict(p, lo=0, hi=None):
    """Sturm certificate for strict positivity on [lo,hi], with None for +∞.

    A zero, including a tangency, fails this sufficient test. The X test
    uses X/f, allowing the required zero at DC.
    """
    lo, hi = _q(lo), None if hi is None else _q(hi)
    _require(hi is None or lo <= hi, "reversed Sturm bounds")
    p = _trim(list(map(_q, p)))
    if not p or _eval(p, lo) <= 0 or (p[-1] if hi is None else _eval(p, hi)) <= 0:
        return False
    chain = [p]
    q = tuple(i*p[i] for i in range(1, len(p)))
    while q:
        chain.append(q)
        r = p
        while len(r) >= len(q):
            factor = r[-1] / q[-1]
            offset = len(r) - len(q)
            r = _plus(r, (0,)*offset + tuple(-factor*a for a in q))
        p, q = q, tuple(-a for a in r)

    def variations(x):
        vals = [t[-1] if x is None else _eval(t, x) for t in chain]
        signs = [v > 0 for v in vals if v]
        return sum(a != b for a, b in zip(signs, signs[1:]))

    return variations(lo) == variations(hi)


def _circuit(r_inf, terms, resonance=None):
    """Return P,Q,D such that Z(jf) = (P(x) - jf Q(x))/D(x)."""
    p, q, d = (_q(r_inf),), (), (1,)
    for amp, corner in terms:
        a, c = _q(amp), _q(corner)
        _require(c > 0, "nonpositive corner")
        t = (c*c, 1)
        p = _plus(_times(p, t), _times(d, (a*c*c,)))
        q = _plus(_times(q, t), _times(d, (a*c,)))
        d = _times(d, t)
    if resonance is not None:
        a, b, h = map(_q, resonance)
        _require(b > 0 and h > 0, "unstable or marginal resonance")
        t = (h**4, b*b - 2*h*h, 1)
        p = _plus(_times(p, t), _times(d, (0, a*b*b)))
        q = _plus(_times(q, t), _times(d, (-a*b*h*h, a*b)))
        d = _times(d, t)
    return p, q, d


def _positive_box(pair):
    lo, hi = map(_q, pair)
    _require(0 < lo <= hi, "expected a strictly positive interval")
    return lo, hi


def certify_debye(grid, r_inf, terms):
    """Cover the full parameter box. Each Rinf, amplitude and corner is (lo,hi)."""
    r = _positive_box(r_inf)
    branches = [(_positive_box(a), _positive_box(c)) for a, c in terms]
    f = tuple(map(_q, grid))
    _require(branches and len(f) == 50 and f[0] == 5 and f[-1] == 1000, "bad band")
    lower = []
    for left, right in zip(f, f[1:]):
        _require(left < right, "unordered grid")
        # Positive factors permit endpoint bounds even across a peak of X.
        real, x = r[0], Q(0)
        for (a, _), (c, top) in branches:
            denom = top*top + right*right
            real += a*c*c / denom
            x += a*c*left / denom
        lower.append((real, x))
    # For *every* member and all finite f >= 0, D factors into c² + f²
    # and both sums have positive summands (X vanishes at zero). Also
    # cross-check all three expanded polynomials at the box midpoint.
    mid = _circuit(sum(r)/2, [(sum(a)/2, sum(c)/2) for a, c in branches])
    _require(all(_strict(p) for p in mid), "midpoint Sturm check failed")
    return {"intervals": len(lower),
            "band_lower_ohm": [str(min(column)) for column in zip(*lower)],
            "all_finite_nonnegative_khz": True}


def _bounds(p, left, right):
    """Translate to y = x-left then enclose by interval Horner on [0,width]."""
    _require(left <= right, "reversed interval")
    shifted = ()
    for a in reversed(p):
        shifted = _plus(_times(shifted, (left, 1)), (a,))
    width = right - left
    lo = hi = Q(0)
    for a in reversed(shifted):
        lo = a + min(0, lo)*width
        hi = a + max(0, hi)*width
    return lo, hi


def _sample(model, f):
    p, q, d = (_eval(t, f*f) for t in model)
    return p/d, f*q/d


def run(grid):
    """Replay the unspiked synthetic two-pole circuit and two hidden resonances."""
    terms = [(100, 500), (20, 100)]
    report = certify_debye(grid, (349, 351),
                           [((a-1, a+1), (c-1, c+1)) for a, c in terms])
    h, b = 541, Q(1, 10**6)
    for name, amp, start, index in (("negative_R", -1000, h, 0),
                                    ("negative_X", 200, h-b/2, 1)):
        model = _circuit(350, terms, (amp, b, h))
        for f in grid:
            # Direct sums keep the reference independent of the expansion.
            r = 350 + sum(Q(a*c*c, c*c+f*f) for a, c in terms)
            x = sum(Q(a*c*f, c*c+f*f) for a, c in terms)
            u, v = _sample(model, f)
            scale = amp*b*f / ((h*h-f*f)**2 + (b*f)**2)
            _require((u-r, v-x) == (scale*b*f, scale*(f*f-h*h)), "expansion error")
            _require(u > 0 and v > 0 and ((u-r)**2 + (v-x)**2)*10**14 <= r*r+x*x,
                     "discrete test should miss the resonance")
        p, _, d = model
        _require(_strict(d) and not _strict(model[index], 5**2, 1000**2),
                 "Sturm failed to detect the band violation")
        _require(_strict(p) == (index == 1), "unexpected positive-real classification")
        # Prove the failing sign on an entire unsampled subinterval.
        end = start + b/64
        lo, hi = start**2, end**2
        _require(_bounds(d, lo, hi)[0] > 0 and _bounds(model[index], lo, hi)[1] < 0,
                 "uncertified sign reversal")
        report[name] = {"interval_khz": [str(start), str(end)],
                        "positive_real": index == 1, "labels_passing": len(grid)}
    _require(not _strict((1, -2, 1)) and not _strict((0, 1)) and
             _strict((1, -2, 1), 2, 4), "repeated root or endpoint error")
    return report
