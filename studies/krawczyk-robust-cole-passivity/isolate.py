"""Independent rational checker. No solver, numeric libraries or floating point."""
from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import combinations_with_replacement


def require(test, message):
    if not test:
        raise ArithmeticError(message)


@dataclass(frozen=True, slots=True)
class Box:
    lo: Q
    hi: Q

    def __post_init__(self):
        require(type(self.lo) in (int, Q) and type(self.hi) in (int, Q), "inexact interval")
        require(self.lo <= self.hi, "inverted interval")

    def __neg__(self):
        return Box(-self.hi, -self.lo)

    def __add__(self, b):
        if isinstance(b, Box):
            return Box(self.lo + b.lo, self.hi + b.hi)
        return Box(self.lo + b, self.hi + b)

    __radd__ = __add__

    def __sub__(self, b):
        return self + (-b)

    def __rsub__(self, b):
        return -self + b

    def __mul__(self, b):
        if isinstance(b, Box):
            p = self.lo*b.lo, self.hi*b.lo, self.lo*b.hi, self.hi*b.hi
        else:
            p = self.lo*b, self.hi*b
        return Box(min(p), max(p))

    __rmul__ = __mul__

    def __rtruediv__(self, a):
        require(self.lo > 0 or self.hi < 0, "division across zero")
        return Box(Q(1)/self.hi, Q(1)/self.lo) * a

    def __truediv__(self, b):
        return self * (Q(1)/b)

    def norm(self):
        return max(abs(self.lo), abs(self.hi))

    def rounded(self):
        # Bound denominator growth across the 50 different rational functions.
        d = 10**42
        return Box(Q(self.lo*d//1, d), Q(-((-self.hi)*d//1), d))


@dataclass(slots=True)
class Jet:
    """Value, gradient and upper triangle of the Hessian, over Q or boxes."""
    v: object
    g: tuple
    h: tuple

    def __add__(self, b):
        if not isinstance(b, Jet):
            return Jet(self.v+b, self.g, self.h)
        return Jet(self.v+b.v, tuple(x+y for x, y in zip(self.g, b.g)),
                   tuple(x+y for x, y in zip(self.h, b.h)))

    __radd__ = __add__

    def __neg__(self):
        return self * -1

    def __sub__(self, b):
        return self + (-b)

    def __rsub__(self, b):
        return -self + b

    def __mul__(self, b):
        if not isinstance(b, Jet):
            return Jet(self.v*b, tuple(x*b for x in self.g), tuple(x*b for x in self.h))
        g = tuple(x*b.v + y*self.v for x, y in zip(self.g, b.g))
        ij = combinations_with_replacement(range(len(g)), 2)
        h = tuple(x*b.v + y*self.v + self.g[i]*b.g[j] + self.g[j]*b.g[i]
                  for x, y, (i, j) in zip(self.h, b.h, ij))
        return Jet(self.v*b.v, g, h)

    __rmul__ = __mul__

    def reciprocal(self):
        inv = Q(1)/self.v
        slope = -inv*inv
        ij = combinations_with_replacement(range(len(self.g)), 2)
        return Jet(inv, tuple(slope*x for x in self.g),
                   tuple(slope*(x - 2*inv*self.g[i]*self.g[j]) for x, (i, j) in zip(self.h, ij)))


def response(kind, p, f):
    """Return real part and positive reactance. Frequency in kHz, t = 50/fc."""
    if kind == "debye":
        r, x = p[0], 0
        for a, t in zip(p[1::2], p[2::2]):
            u = t*Q(f, 50)
            w = a*(1 + u*u).reciprocal()
            r, x = r+w, x+w*u
        return r, x

    # [2/2] Pade for z**alpha at z=1, z=j*u. Evaluate 1/(1+P/Q)
    # as 1/2 + 3 alpha (1+u^2)/(D+j E), then [1/1] delay.
    r0, ri, t, alpha, delay_ns = p
    u = t*Q(f, 50)
    aa, uu = alpha*alpha, u*u
    d, e = (4+2*aa)*(1-uu), (16-4*aa)*u
    v = (r0-ri)*3*alpha*(1+uu)*(d*d + e*e).reciprocal()
    r, x = (r0+ri)*Q(1, 2) + v*d, v*e
    y = delay_ns*Q(355*f, 113*10**6)
    den = (1+y*y).reciprocal()
    c, s = (1-y*y)*den, 2*y*den
    return r*c-x*s, x*c+r*s


def normal(kind, point, data):
    """Differentiate half the unweighted complex sum of squares twice."""
    n = len(point)
    ij = list(combinations_with_replacement(range(n), 2))
    p = [Jet(v, tuple(int(i == j) for j in range(n)), (0,)*len(ij))
         for i, v in enumerate(point)]
    total = [0]*(1+n+len(ij))
    for f, r, x in data:
        a, b = response(kind, p, f)
        a, b = a-r, b-x
        loss = (a*a + b*b)*Q(1, 2)
        for k, v in enumerate((loss.v, *loss.g, *loss.h)):
            total[k] += v.rounded() if isinstance(v, Box) else v
    h = [[0]*n for _ in range(n)]
    for (i, j), v in zip(ij, total[n+1:]):
        h[i][j] = h[j][i] = v
    return total[0], total[1:n+1], h


def inertia(h):
    """Symmetric elimination by congruence. Refuse ambiguous interval pivots."""
    a = [row[:] for row in h]
    pos = neg = 0
    for i in range(len(a)):
        d = a[i][i]
        if d == 0 and all(x == 0 for x in a[i][i:]):
            continue
        sign = d if isinstance(d, Box) else Box(d, d)
        require(sign.lo > 0 or sign.hi < 0, "unresolved inertia")
        pos += int(sign.lo > 0)
        neg += int(sign.hi < 0)
        for j in range(i+1, len(a)):
            factor = a[j][i]/d
            for k in range(i+1, len(a)):
                a[j][k] -= factor*a[i][k]
    return neg, len(a)-neg-pos, pos


def inverse(h):
    n = len(h)
    m = [row + [Q(i == j) for j in range(n)] for i, row in enumerate(h)]
    for i in range(n):
        k = max(range(i, n), key=lambda j: abs(m[j][i]))
        require(m[k][i] != 0, "singular centre")
        m[i], m[k] = m[k], m[i]
        m[i] = [x/m[i][i] for x in m[i]]
        for j in range(n):
            if j != i:
                m[j] = [x-m[j][i]*y for x, y in zip(m[j], m[i])]
    return [row[n:] for row in m]


def dot(x, y):
    return sum(u*v for u, v in zip(x, y))


def isolate(kind, centre, data, radius=Q(1, 10**13)):
    require(kind in ("cole", "debye") and len(centre) in ((5,) if kind == "cole" else (3, 5)),
            "unknown model")
    require(all(type(v) is Q for v in centre) and type(radius) is Q and radius > 0, "rational box")
    require(len(data) == 50 and all(type(x) in (int, Q) for row in data for x in row), "rational data")
    box = [Box(v-radius, v+radius) for v in centre]
    _, gradient, h0 = normal(kind, centre, data)
    # Inverting a rounded rational matrix only supplies a preconditioner.
    # Its quality is checked by the contraction bound below.
    pre = inverse([[round(x, 36) for x in row] for row in h0])
    loss, _, h = normal(kind, box, data)
    # Bound each coordinate of K(X)-centre, normalised by the common
    # radius. Strict inclusion also bounds the infinity norm of I-C H.
    ratios = []
    for i, row in enumerate(pre):
        norm = sum((int(i == j)-dot(row, col)).norm() for j, col in enumerate(zip(*h)))
        ratios.append(abs(dot(row, gradient))/radius + norm)
    require(max(ratios) < 1, "no strict Krawczyk inclusion")
    return box, loss, inertia(h), max(ratios)
