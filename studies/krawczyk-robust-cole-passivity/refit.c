/* Synthetic Hydra sweeps. Read 50 triples (kHz, R, X) per fit, X = -Im Z.
 * Output R0 Rinf fc_kHz alpha Td_ns for Cole or fixed-alpha Debye.
 * Two undelayed Debye poles give Rinf delta1 fc1_kHz delta2 fc2_kHz.
 * Requires only C11 and libm. All small linear solves are in double. */
#include <complex.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { N = 50, KEEP = 35, DIM = 5 };
typedef double complex Z;
typedef struct {
    Z z[N];
    double f[N], logf[N], weight[N];
    bool two, debye;
} Sweep;
typedef struct {
    /* log fc, alpha, Td/(100 ns) or log fc1, log fc2 */
    double p[3], r[3];
    Z a[N][3], error[N];
} Fit;

static double dot(Z x, Z y)
{
    return creal(x) * creal(y) + cimag(x) * cimag(y);
}

static void design(const Sweep *s, Fit *m)
{
    const double half_pi = 1.57079632679489661923;
    double a = m->p[1];
    Z power = cexp(a * (-m->p[0] + I * half_pi));
    double fc1 = exp(m->p[0]), fc2 = exp(m->p[1]);
    for (int i = 0; i < N; ++i) {
        if (s->two) {
            m->a[i][0] = 1;
            m->a[i][1] = fc1 / (fc1 + I * s->f[i]);
            m->a[i][2] = fc2 / (fc2 + I * s->f[i]);
        } else {
            Z delay = cexp(-I * (4e-4 * half_pi * s->f[i] * m->p[2]));
            m->a[i][0] = delay;
            m->a[i][1] = delay / (1 + power * exp(a * s->logf[i]));
        }
    }
}

/* Solve a symmetric positive definite system by Cholesky. Drop singular starts. */
static bool solve(int n, double h[DIM][DIM], double b[DIM])
{
    for (int i = 0; i < n; ++i) {
        for (int j = 0; j <= i; ++j) {
            double d = h[i][j];
            for (int k = 0; k < j; ++k) d -= h[i][k] * h[j][k];
            if (j == i) {
                if (!(d > 1e-14 * h[i][i])) return false;
                h[i][i] = sqrt(d);
            } else {
                h[i][j] = d / h[j][j];
                b[i] -= h[i][j] * b[j];
            }
        }
        b[i] /= h[i][i];
    }
    for (int i = n - 1; i >= 0; --i) {
        for (int j = i + 1; j < n; ++j) b[i] -= h[j][i] * b[j];
        b[i] /= h[i][i];
        if (!isfinite(b[i])) return false;
    }
    return true;
}

/* Fixed nonlinear parameters and weights. Project onto the real span of
 * the delayed constant and dispersion columns, keeping each complex pair. */
static double project(const Sweep *s, Fit *m, const double w[N])
{
    int n = s->two ? 3 : 2;
    double h[DIM][DIM] = {{0}}, b[DIM] = {0};
    for (int i = 0; i < N; ++i) {
        if (!w[i]) continue;
        for (int j = 0; j < n; ++j) {
            Z v = w[i] * m->a[i][j];
            b[j] += dot(v, s->z[i]);
            for (int k = 0; k <= j; ++k) h[j][k] += dot(v, m->a[i][k]);
        }
    }
    if (!solve(n, h, b)) return INFINITY;
    for (int j = 0; j < n; ++j) m->r[j] = b[j];
    double loss = 0;
    for (int i = 0; i < N; ++i) {
        Z e = s->z[i];
        for (int j = 0; j < n; ++j) e -= b[j] * m->a[i][j];
        m->error[i] = e;
        loss += w[i] * dot(e, e);
    }
    return loss;
}

/* Hard IRLS on squared complex residuals. Ranking whole frequencies prevents
 * a bad reactance from leaving its paired resistance in the fit. */
static double trim(const Fit *m, double w[N])
{
    double cost[N];
    int rank[N];
    for (int i = 0; i < N; ++i) {
        cost[i] = dot(m->error[i], m->error[i]);
        int j = i;
        while (j && cost[rank[j-1]] > cost[i]) {
            rank[j] = rank[j-1];
            --j;
        }
        rank[j] = i;
    }
    double score = 0;
    for (int j = 0; j < N; ++j) {
        w[rank[j]] = j < KEEP;
        if (j < KEEP) score += cost[rank[j]];
    }
    return score;
}

/* Sixteen disjoint interleaved triplets. Even 13 arbitrary bad frequencies
 * leave three intact triplets. This seeds the search, not a guarantee that
 * the least trimmed squares optimum has been found. */
static bool initial_weights(const Sweep *s, Fit *m, double w[N])
{
    double best = INFINITY;
    for (int i = 0; i < 16; ++i) {
        double mask[N] = {0};
        mask[i] = mask[i+16] = mask[i+32] = 1;
        if (!isfinite(project(s, m, mask))) continue;
        double score = trim(m, mask);
        if (score < best) {
            best = score;
            memcpy(w, mask, sizeof(mask));
        }
    }
    return isfinite(best);
}

/* The linear block is undamped. Eliminating it from these joint normal
 * equations projects the nonlinear derivatives off the linear subspace.
 * Re-solve the linear problem at each trial before accepting a step. */
static bool lm_step(const Sweep *s, const Fit *m, const double w[N],
                    double lambda, Fit *trial)
{
    int offset = s->two ? 3 : 2;
    double h[DIM][DIM] = {{0}}, b[DIM] = {0};
    for (int i = 0; i < N; ++i) {
        if (!w[i]) continue;
        Z d[DIM] = {m->a[i][0], m->a[i][1]};
        if (s->two) {
            d[2] = m->a[i][2];
            d[3] = m->r[1] * d[1] * (1 - d[1]);
            d[4] = m->r[2] * d[2] * (1 - d[2]);
        } else {
            Z v = m->r[1] * d[1] * (1 - d[1] / d[0]);
            d[2] = m->p[1] * v;
            d[3] = s->debye ? 0 : -(s->logf[i] - m->p[0] + I * 1.57079632679489661923) * v;
            d[4] = -I * 6.283185307179586e-4 * s->f[i] * (s->z[i] - m->error[i]);
        }
        for (int j = 0; j < DIM; ++j) {
            Z v = w[i] * d[j];
            b[j] += dot(v, m->error[i]);
            for (int k = 0; k <= j; ++k) h[j][k] += dot(v, d[k]);
        }
    }
    if (s->debye) h[3][3] = 1;
    for (int j = offset; j < DIM; ++j) h[j][j] *= 1 + lambda;
    if (!solve(DIM, h, b)) return false;
    for (int j = offset; j < DIM; ++j) {
        int k = j - offset;
        double lo = k == 0 || s->two ? 0 : k == 1 ? 0.3 : -1;
        double hi = k == 0 || s->two ? log(1000.) : 1;
        trial->p[k] = fmax(lo, fmin(hi, m->p[k] + b[j]));
    }
    return true;
}

static double optimise(const Sweep *s, Fit *m, double w[N], bool robust)
{
    design(s, m);
    if (robust && !initial_weights(s, m, w)) return INFINITY;
    double loss = project(s, m, w), lambda = 1e-3;
    /* The shallow low-frequency basin in the two-pole control converges slowly. */
    int budget = s->two ? 2000 : 50;
    for (int it = 0; it < budget && isfinite(loss); ++it) {
        Fit trial = {0};
        if (!lm_step(s, m, w, lambda, &trial)) break;
        design(s, &trial);
        double next = project(s, &trial, w);
        if (next < loss) {
            *m = trial;
            double old = loss;
            loss = next;
            if (robust) {
                trim(m, w);
                loss = project(s, m, w);
            }
            if (old - loss <= 1e-14 * old) break;
            lambda = fmax(1e-12, lambda / 4);
        } else {
            lambda *= 10;
            if (lambda > 1e10) break;
        }
    }
    return loss;
}

static bool physical(const Sweep *s, const Fit *m)
{
    return m->r[0] > 0 && m->r[1] > 0 && (!s->two || m->r[2] > 0);
}

static bool robust_fit(const Sweep *s, Fit *best)
{
    const double starts[][3] = {{25, .65, 0}, {100, .85, 0}, {50, .75, .75},
                                {100, .75, -.5}, {300, .85, .5}};
    const double pairs[][2] = {{5, 200}, {20, 100}, {40, 400}, {100, 700}};
    double score = INFINITY, w[N];
    for (size_t i = 0; i < (s->two ? sizeof pairs / sizeof *pairs : sizeof starts / sizeof *starts); ++i) {
        Fit m = {0};
        if (s->two) {
            m.p[0] = log(pairs[i][0]);
            m.p[1] = log(pairs[i][1]);
        } else {
            m.p[0] = log(starts[i][0]);
            m.p[1] = s->debye ? 1 : starts[i][1];
            m.p[2] = starts[i][2];
        }
        double loss = optimise(s, &m, w, true);
        if (loss < score && physical(s, &m)) {
            *best = m;
            score = loss;
        }
    }
    if (!isfinite(score)) return false;

    /* Restore consistent points for efficiency, then polish with the
     * pilot's relative weights (uniform weights for two-pole SSE). */
    for (int pass = 0; pass < 2; ++pass) {
        double limit = fmax(25 * score / KEEP, 1e-16);
        for (int i = 0; i < N; ++i)
            w[i] = dot(best->error[i], best->error[i]) <= limit ? s->weight[i] : 0;
        Fit polished = *best;
        if (!isfinite(optimise(s, &polished, w, false)) || !physical(s, &polished)) break;
        *best = polished;
        score = trim(best, w);
    }
    return true;
}

static bool parse_number(const char *token, double *value)
{
    char *end;
    *value = strtod(token, &end);
    return end != token && !*end && isfinite(*value);
}

int main(int argc, char **argv)
{
    if (argc < 2) return 2;
    Sweep s = {0};
    bool ols = !strcmp(argv[1], "ols") || !strcmp(argv[1], "double-ols");
    s.two = !strcmp(argv[1], "double") || !strcmp(argv[1], "double-ols");
    s.debye = !strcmp(argv[1], "debye");
    if (!ols && !s.two && !s.debye && strcmp(argv[1], "robust")) return 2;
    double fc = 50, fc2 = 200;
    if (argc != 2 && !(s.two && ols && argc == 4 && parse_number(argv[2], &fc)
                         && parse_number(argv[3], &fc2) && 1 <= fc && fc < fc2 && fc2 <= 1000))
        return 2;
    for (;;) {
        for (int i = 0; i < N; ++i) {
            double row[3];
            for (int j = 0; j < 3; ++j) {
                char token[128];
                int rc = scanf("%127s", token);
                if (rc == EOF && !i && !j && !ferror(stdin)) return 0;
                if (rc != 1 || strlen(token) == 127 || !parse_number(token, row+j)) return 2;
            }
            if (row[0] < 5 || row[0] > 1000 || (i && row[0] <= s.f[i-1])
                || row[1] < 1e-6 || row[1] > 1e9 || fabs(row[2]) > 1e9) return 2;
            s.f[i] = row[0];
            s.logf[i] = log(row[0]);
            s.z[i] = row[1] - I * fabs(row[2]);
            s.weight[i] = s.two ? 1 : 1 / dot(s.z[i], s.z[i]);
        }
        Fit m = {0};
        if (ols) {
            m.p[0] = log(fc);
            m.p[1] = s.two ? log(fc2) : .7;
            if (!isfinite(optimise(&s, &m, s.weight, false))) return 3;
        } else if (!robust_fit(&s, &m)) return 3;
        if (s.two) {
            int j = m.p[0] < m.p[1] ? 0 : 1;
            printf("%.17g %.17g %.17g %.17g %.17g\n", m.r[0], m.r[j+1], exp(m.p[j]),
                   m.r[2-j], exp(m.p[1-j]));
        } else {
            printf("%.17g %.17g %.17g %.17g %.17g\n", m.r[0] + m.r[1], m.r[0],
                   exp(m.p[0]), m.p[1], 100 * m.p[2]);
        }
    }
}
