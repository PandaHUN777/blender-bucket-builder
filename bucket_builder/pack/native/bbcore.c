/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Compiled versions of the packer's hottest voxel steps (pack/voxel.py).
 * Each gives exactly the cells its NumPy original gives: the same
 * subdivision, the same rounding at cell boundaries, the same flood fill.
 * Loaded with ctypes (pack/native/__init__.py), so one library per platform
 * serves every Blender and Python version.  Build: tools/build_native.sh.
 * Compile without fused multiply-add (-ffp-contract=off): NumPy doesn't fuse.
 */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

#define EDGE 1e-7

API int bb_version(void) { return 3; }

/* ------------------------------------------------------------ subdivision */

typedef struct { double *p; int64_t n, cap; } Buf;

static int push(Buf *b, const double *t) {
    if (b->n == b->cap) {
        int64_t cap = b->cap ? b->cap * 2 : 4096;
        double *q = realloc(b->p, (size_t)cap * 9 * sizeof(double));
        if (!q) return 0;
        b->p = q; b->cap = cap;
    }
    memcpy(b->p + b->n * 9, t, 9 * sizeof(double));
    b->n++;
    return 1;
}

static double d2(const double *a, const double *b) {
    double x = b[0] - a[0], y = b[1] - a[1], z = b[2] - a[2];
    return x * x + y * y + z * z;
}

/* Triangles (n, 3, 3) cut in two across their longest edge (the first, on a
 * tie) until no edge is longer than h.  Returns the number of pieces and sets
 * *out (free it with bb_free); -1 when memory runs out or there would be more
 * than max_pieces. */
API int64_t bb_subdivide(const double *P, int64_t n, double h, int64_t max_pieces, double **out) {
    double h2 = h * h * (1.0 - 1e-12);
    Buf res = {0}, st = {0};
    *out = NULL;
    for (int64_t i = 0; i < n; i++) {
        if (!push(&st, P + i * 9)) goto fail;
        while (st.n) {
            double t[9];
            memcpy(t, st.p + (st.n - 1) * 9, sizeof t);
            st.n--;
            double e[3] = {d2(t, t + 3), d2(t + 3, t + 6), d2(t + 6, t)};
            int k = 0;
            if (e[1] > e[k]) k = 1;
            if (e[2] > e[k]) k = 2;
            if (!(e[k] > h2)) {
                if (!push(&res, t)) goto fail;
                if (max_pieces > 0 && res.n > max_pieces) goto fail;
                continue;
            }
            const double *a = t + 3 * k, *b = t + 3 * ((k + 1) % 3), *c = t + 3 * ((k + 2) % 3);
            double m[3] = {0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5 * (a[2] + b[2])};
            double t1[9], t2[9];
            memcpy(t1, a, 24); memcpy(t1 + 3, m, 24); memcpy(t1 + 6, c, 24);
            memcpy(t2, m, 24); memcpy(t2 + 3, b, 24); memcpy(t2 + 6, c, 24);
            if (!push(&st, t2) || !push(&st, t1)) goto fail;
        }
    }
    free(st.p);
    *out = res.p;
    return res.n;
fail:
    free(st.p);
    free(res.p);
    return -1;
}

API void bb_free(void *p) { free(p); }

/* ------------------------------------------------------------ marking */

static void mark_one(uint8_t *grid, const int64_t *dims, const double *pmin, const double *pmax,
                     const double *nrm, const double *origin, double h) {
    int64_t lo[3], hi[3];
    for (int ax = 0; ax < 3; ax++) {
        double fmin = (pmin[ax] - origin[ax]) / h;
        double fmax = (pmax[ax] - origin[ax]) / h;
        if (!nrm) {
            lo[ax] = (int64_t)floor(fmin);
            hi[ax] = (int64_t)floor(fmax);
        } else {
            lo[ax] = (int64_t)floor(fmin + EDGE);
            int64_t hh = (int64_t)floor(fmax - EDGE);
            hi[ax] = hh > lo[ax] ? hh : lo[ax];
            double r = nearbyint(fmin);           /* (half to even, as np.rint) */
            if ((fmax - fmin < EDGE) && (fabs(fmin - r) < EDGE)) {
                if (nrm[ax] > 0) lo[ax] = hi[ax] = (int64_t)r - 1;
                else lo[ax] = hi[ax] = (int64_t)r;
            }
        }
        if (lo[ax] < 0) lo[ax] = 0;
        if (lo[ax] > dims[ax] - 1) lo[ax] = dims[ax] - 1;
        if (hi[ax] < 0) hi[ax] = 0;
        if (hi[ax] > dims[ax] - 1) hi[ax] = dims[ax] - 1;
    }
    /* a piece no wider than h touches at most two cells per axis; the
       NumPy version marks min(lo + d, hi) for d in 0, 1 */
    for (int dx = 0; dx < 2; dx++) {
        int64_t ix = lo[0] + dx < hi[0] ? lo[0] + dx : hi[0];
        for (int dy = 0; dy < 2; dy++) {
            int64_t iy = lo[1] + dy < hi[1] ? lo[1] + dy : hi[1];
            for (int dz = 0; dz < 2; dz++) {
                int64_t iz = lo[2] + dz < hi[2] ? lo[2] + dz : hi[2];
                grid[(ix * dims[1] + iy) * dims[2] + iz] = 1;
            }
        }
    }
}

/* _mark_boxes: boxes (n, 3) min and max, optional normals (n, 3). */
API void bb_mark_boxes(uint8_t *grid, const int64_t *dims, const double *pmin, const double *pmax,
                       const double *normals, int64_t n, const double *origin, double h) {
    for (int64_t i = 0; i < n; i++)
        mark_one(grid, dims, pmin + 3 * i, pmax + 3 * i, normals ? normals + 3 * i : NULL, origin, h);
}

/* _mark for triangles (n, 3, 3): their boxes and normals, then marked. */
API void bb_mark_tris(uint8_t *grid, const int64_t *dims, const double *P, int64_t n,
                      const double *origin, double h) {
    for (int64_t i = 0; i < n; i++) {
        const double *a = P + 9 * i, *b = a + 3, *c = a + 6;
        double mn[3], mx[3], u[3], v[3], nr[3];
        for (int ax = 0; ax < 3; ax++) {
            double lo = a[ax] < b[ax] ? a[ax] : b[ax];
            mn[ax] = lo < c[ax] ? lo : c[ax];
            double hi = a[ax] > b[ax] ? a[ax] : b[ax];
            mx[ax] = hi > c[ax] ? hi : c[ax];
            u[ax] = b[ax] - a[ax];
            v[ax] = c[ax] - a[ax];
        }
        nr[0] = u[1] * v[2] - u[2] * v[1];
        nr[1] = u[2] * v[0] - u[0] * v[2];
        nr[2] = u[0] * v[1] - u[1] * v[0];
        mark_one(grid, dims, mn, mx, nr, origin, h);
    }
}

/* _mark_boxes for a quarter turn of the pieces' frame: axis k of the result
   is axis axes[k] of the boxes, flipped when signs[k] < 0 (a box's min and
   max swap and change sign; so does its normal). */
API void bb_mark_boxes_turned(uint8_t *grid, const int64_t *dims, const double *pmin, const double *pmax,
                              const double *normals, int64_t n, const int64_t *axes, const double *signs,
                              const double *origin, double h) {
    for (int64_t i = 0; i < n; i++) {
        double mn[3], mx[3], nr[3];
        for (int k = 0; k < 3; k++) {
            double a = pmin[3 * i + axes[k]], b = pmax[3 * i + axes[k]];
            if (signs[k] < 0) { mn[k] = -b; mx[k] = -a; }
            else { mn[k] = a; mx[k] = b; }
            nr[k] = normals[3 * i + axes[k]] * signs[k];
        }
        mark_one(grid, dims, mn, mx, nr, origin, h);
    }
}

/* ------------------------------------------------------------ flood fill */

/* out = empty cells 6-connected to the grid's border through empty cells
   (blocked: 1 = solid).  A span fill: runs along z are filled whole, and
   only one seed per run of the neighbouring columns is pushed.  Returns 0,
   or -1 when memory runs out. */
API int bb_outside(const uint8_t *blocked, uint8_t *out, const int64_t *dims) {
    int64_t nx = dims[0], ny = dims[1], nz = dims[2];
    int64_t n = nx * ny * nz, top = 0, cap = 1 << 16;
    int64_t sx = ny * nz, sy = nz;
    memset(out, 0, (size_t)n);
    if (n == 0) return 0;
    int64_t *st = malloc(sizeof(int64_t) * (size_t)cap);
    if (!st) return -1;
#define FREE(i) (!blocked[i] && !out[i])
#define PUSH(i) do { if (top == cap) { int64_t *q = realloc(st, sizeof(int64_t) * (size_t)(cap * 2)); \
        if (!q) { free(st); return -1; } st = q; cap *= 2; } st[top++] = (i); } while (0)
    /* seeds: every free cell on the border (pushing all is simple; the span
       step skips cells already filled) */
    for (int64_t x = 0; x < nx; x++)
        for (int64_t y = 0; y < ny; y++) {
            int64_t col = x * sx + y * sy;
            if (x == 0 || x == nx - 1 || y == 0 || y == ny - 1) {
                for (int64_t z = 0; z < nz; z++) if (FREE(col + z)) PUSH(col + z);
            } else {
                if (FREE(col)) PUSH(col);
                if (nz > 1 && FREE(col + nz - 1)) PUSH(col + nz - 1);
            }
        }
    while (top) {
        int64_t i = st[--top];
        if (!FREE(i)) continue;
        int64_t z = i % nz, col = i - z;
        int64_t z0 = z, z1 = z;
        while (z0 > 0 && FREE(col + z0 - 1)) z0--;
        while (z1 < nz - 1 && FREE(col + z1 + 1)) z1++;
        memset(out + col + z0, 1, (size_t)(z1 - z0 + 1));
        int64_t r = col / nz, y = r % ny, x = r / ny;
        int64_t nb[4]; int nn = 0;
        if (x > 0) nb[nn++] = col - sx;
        if (x < nx - 1) nb[nn++] = col + sx;
        if (y > 0) nb[nn++] = col - sy;
        if (y < ny - 1) nb[nn++] = col + sy;
        for (int k = 0; k < nn; k++) {
            int in_run = 0;
            for (int64_t zz = z0; zz <= z1; zz++) {
                int f = FREE(nb[k] + zz);
                if (f && !in_run) PUSH(nb[k] + zz);
                in_run = f;
            }
        }
    }
#undef PUSH
#undef FREE
    free(st);
    return 0;
}


/* ------------------------------------------------------------ extreme points (pack/minbox.py) */

/* For each direction d[j] (n of them), the index of the point furthest along it and of the point
 * furthest against it: the first such point, as NumPy's argmax gives. The points are sorted into
 * cells (a counting sort); a cell's box bounds what its points reach along a direction, so a cell
 * is searched for a direction only if its box reaches the best point found so far: a few cells per
 * direction instead of every point (minbox._extreme_index_cells is the NumPy version). */
static void extremes_side(const double *xs, const double *ys, const double *zs, const int64_t *orig,
                          const int64_t *cstart, const double *cbox, int64_t nc, const double *d, int64_t n,
                          double sign, int64_t *out) {
    for (int64_t j = 0; j < n; j++) {
        const double dx = sign * d[3 * j], dy = sign * d[3 * j + 1], dz = sign * d[3 * j + 2];
        const double ax = fabs(dx), ay = fabs(dy), az = fabs(dz);
        /* a first point: the one of each cell nearest its far side's middle is not known, so take
         * each cell's first point, and the best of those */
        double best = -INFINITY;
        int64_t bi = 0;
        for (int64_t c = 0; c < nc; c++) {
            int64_t k = cstart[c];
            double v = dx * xs[k] + dy * ys[k] + dz * zs[k];
            if (v > best || (v == best && orig[k] < bi)) { best = v; bi = orig[k]; }
        }
        for (int64_t c = 0; c < nc; c++) {
            const double *b = cbox + 6 * c;   /* center, half size */
            double up = dx * b[0] + dy * b[1] + dz * b[2] + (ax * b[3] + ay * b[4] + az * b[5]);
            if (up < best - 1e-9 * (fabs(best) + 1.0)) continue;
            for (int64_t k = cstart[c]; k < cstart[c + 1]; k++) {
                double v = dx * xs[k] + dy * ys[k] + dz * zs[k];
                if (v > best || (v == best && orig[k] < bi)) { best = v; bi = orig[k]; }
            }
        }
        out[j] = bi;
    }
}

API void bb_extremes(const double *p, int64_t m, const double *d, int64_t n, int64_t *hi, int64_t *lo) {
    if (m <= 0) return;
    double mn[3] = {INFINITY, INFINITY, INFINITY}, mx[3] = {-INFINITY, -INFINITY, -INFINITY};
    for (int64_t i = 0; i < m; i++)
        for (int a = 0; a < 3; a++) {
            double v = p[3 * i + a];
            if (v < mn[a]) mn[a] = v;
            if (v > mx[a]) mx[a] = v;
        }
    int64_t res = (int64_t)cbrt((double)m / 64.0);
    if (res < 1) res = 1;
    if (res > 96) res = 96;
    double sc[3];
    for (int a = 0; a < 3; a++) sc[a] = mx[a] > mn[a] ? res / (mx[a] - mn[a]) : 0.0;
    int64_t ncell = res * res * res;
    int64_t *cid = (int64_t *)malloc(sizeof(int64_t) * m);
    int64_t *cnt = (int64_t *)calloc(ncell + 1, sizeof(int64_t));
    int64_t *orig = (int64_t *)malloc(sizeof(int64_t) * m);
    double *x = (double *)malloc(sizeof(double) * m * 3);
    int64_t *cstart = (int64_t *)malloc(sizeof(int64_t) * (ncell + 1));
    double *cbox = (double *)malloc(sizeof(double) * 6 * ncell);
    if (!cid || !cnt || !orig || !x || !cstart || !cbox) goto done;
    for (int64_t i = 0; i < m; i++) {
        int64_t q[3];
        for (int a = 0; a < 3; a++) {
            q[a] = (int64_t)((p[3 * i + a] - mn[a]) * sc[a]);
            if (q[a] >= res) q[a] = res - 1;
            if (q[a] < 0) q[a] = 0;
        }
        cid[i] = (q[0] * res + q[1]) * res + q[2];
        cnt[cid[i] + 1]++;
    }
    for (int64_t c = 0; c < ncell; c++) cnt[c + 1] += cnt[c];
    /* occupied cells, in order; points placed by cell keeping their order (stable) */
    int64_t nc = 0;
    int64_t *pos = (int64_t *)malloc(sizeof(int64_t) * ncell);
    if (!pos) goto done;
    for (int64_t c = 0; c < ncell; c++) {
        pos[c] = cnt[c];
        if (cnt[c + 1] > cnt[c]) cstart[nc++] = cnt[c];
    }
    cstart[nc] = m;
    double *xs = x, *ys = x + m, *zs = x + 2 * m;
    for (int64_t i = 0; i < m; i++) {
        int64_t k = pos[cid[i]]++;
        xs[k] = p[3 * i]; ys[k] = p[3 * i + 1]; zs[k] = p[3 * i + 2];
        orig[k] = i;
    }
    free(pos);
    for (int64_t c = 0; c < nc; c++) {
        double lo3[3] = {INFINITY, INFINITY, INFINITY}, hi3[3] = {-INFINITY, -INFINITY, -INFINITY};
        for (int64_t k = cstart[c]; k < cstart[c + 1]; k++) {
            double v[3] = {xs[k], ys[k], zs[k]};
            for (int a = 0; a < 3; a++) {
                if (v[a] < lo3[a]) lo3[a] = v[a];
                if (v[a] > hi3[a]) hi3[a] = v[a];
            }
        }
        for (int a = 0; a < 3; a++) {
            cbox[6 * c + a] = 0.5 * (lo3[a] + hi3[a]);
            cbox[6 * c + 3 + a] = 0.5 * (hi3[a] - lo3[a]);
        }
    }
    extremes_side(xs, ys, zs, orig, cstart, cbox, nc, d, n, 1.0, hi);
    extremes_side(xs, ys, zs, orig, cstart, cbox, nc, d, n, -1.0, lo);
done:
    free(cid); free(cnt); free(orig); free(x); free(cstart); free(cbox);
}

/* ------------------------------------------------------------ convex hull (pack/minbox.py) */

/* minbox._hull_core's incremental hull, step for step: the same faces in the same order, so the
 * same hull to the last bit. init: the first tetrahedron's points; ins: a point inside it. Writes
 * the faces still alive (in the order they were made) and their unit normals; returns how many,
 * or -1 if out of memory or outcap is too small. */
typedef struct { int64_t *F; double *N, *C; uint8_t *alive; int64_t n, cap; } Hull;

static int hull_add(Hull *h, const double *P, const double *ins, int64_t a, int64_t b, int64_t c) {
    const double *pa = P + 3 * a, *pb = P + 3 * b, *pc = P + 3 * c;
    double u0 = pb[0] - pa[0], u1 = pb[1] - pa[1], u2 = pb[2] - pa[2];
    double v0 = pc[0] - pa[0], v1 = pc[1] - pa[1], v2 = pc[2] - pa[2];
    double n0 = u1 * v2 - u2 * v1, n1 = u2 * v0 - u0 * v2, n2 = u0 * v1 - u1 * v0;
    if (n0 * (pa[0] - ins[0]) + n1 * (pa[1] - ins[1]) + n2 * (pa[2] - ins[2]) < 0.0) {
        int64_t t = b; b = c; c = t;
        n0 = -n0; n1 = -n1; n2 = -n2;
    }
    double ln = sqrt(n0 * n0 + n1 * n1 + n2 * n2);
    if (ln > 0) { n0 = n0 / ln; n1 = n1 / ln; n2 = n2 / ln; }
    if (h->n == h->cap) {
        int64_t cap = h->cap * 2;
        int64_t *F = (int64_t *)realloc(h->F, sizeof(int64_t) * 3 * cap);
        if (!F) return 0;
        h->F = F;
        double *N = (double *)realloc(h->N, sizeof(double) * 3 * cap);
        if (!N) return 0;
        h->N = N;
        double *C = (double *)realloc(h->C, sizeof(double) * cap);
        if (!C) return 0;
        h->C = C;
        uint8_t *al = (uint8_t *)realloc(h->alive, cap);
        if (!al) return 0;
        h->alive = al;
        h->cap = cap;
    }
    int64_t j = h->n++;
    h->F[3 * j] = a; h->F[3 * j + 1] = b; h->F[3 * j + 2] = c;
    h->N[3 * j] = n0; h->N[3 * j + 1] = n1; h->N[3 * j + 2] = n2;
    h->C[j] = n0 * pa[0] + n1 * pa[1] + n2 * pa[2];
    h->alive[j] = 1;
    return 1;
}

API int64_t bb_hull(const double *P, int64_t m, const int64_t *init, const double *ins, double eps,
                    int64_t *outF, double *outN, int64_t outcap) {
    Hull h = {0};
    h.cap = 256;
    h.F = (int64_t *)malloc(sizeof(int64_t) * 3 * h.cap);
    h.N = (double *)malloc(sizeof(double) * 3 * h.cap);
    h.C = (double *)malloc(sizeof(double) * h.cap);
    h.alive = (uint8_t *)malloc(h.cap);
    int64_t ecap = 64, *seen = NULL, *ea = NULL, *eb = NULL;
    uint8_t *el = NULL;
    int64_t scap = 64, res = -1;
    seen = (int64_t *)malloc(sizeof(int64_t) * scap);
    ea = (int64_t *)malloc(sizeof(int64_t) * ecap);
    eb = (int64_t *)malloc(sizeof(int64_t) * ecap);
    el = (uint8_t *)malloc(ecap);
    if (!h.F || !h.N || !h.C || !h.alive || !seen || !ea || !eb || !el) goto done;
    const int64_t i0 = init[0], i1 = init[1], i2 = init[2], i3 = init[3];
    if (!hull_add(&h, P, ins, i0, i1, i2) || !hull_add(&h, P, ins, i0, i1, i3) ||
        !hull_add(&h, P, ins, i0, i2, i3) || !hull_add(&h, P, ins, i1, i2, i3)) goto done;
    for (int64_t p = 0; p < m; p++) {
        if (p == i0 || p == i1 || p == i2 || p == i3) continue;
        const double q0 = P[3 * p], q1 = P[3 * p + 1], q2 = P[3 * p + 2];
        int64_t ns = 0, nf = h.n;
        for (int64_t j = 0; j < nf; j++) {
            if (h.alive[j] && (h.N[3 * j] * q0 + h.N[3 * j + 1] * q1 + h.N[3 * j + 2] * q2) - h.C[j] > eps) {
                if (ns == scap) {
                    scap *= 2;
                    int64_t *t = (int64_t *)realloc(seen, sizeof(int64_t) * scap);
                    if (!t) goto done;
                    seen = t;
                }
                seen[ns++] = j;
            }
        }
        if (!ns) continue;
        if (3 * ns > ecap) {
            ecap = 3 * ns * 2;
            int64_t *ta = (int64_t *)realloc(ea, sizeof(int64_t) * ecap);
            if (!ta) goto done;
            ea = ta;
            int64_t *tb = (int64_t *)realloc(eb, sizeof(int64_t) * ecap);
            if (!tb) goto done;
            eb = tb;
            uint8_t *tl = (uint8_t *)realloc(el, ecap);
            if (!tl) goto done;
            el = tl;
        }
        int64_t ne = 0;
        for (int64_t s = 0; s < ns; s++) {
            const int64_t *f = h.F + 3 * seen[s];
            int64_t e[3][2] = {{f[0], f[1]}, {f[1], f[2]}, {f[2], f[0]}};
            for (int k = 0; k < 3; k++) {
                int64_t r = -1;
                for (int64_t t = 0; t < ne; t++)
                    if (el[t] && ea[t] == e[k][1] && eb[t] == e[k][0]) { r = t; break; }
                if (r >= 0) el[r] = 0;
                else { ea[ne] = e[k][0]; eb[ne] = e[k][1]; el[ne] = 1; ne++; }
            }
        }
        for (int64_t s = 0; s < ns; s++) h.alive[seen[s]] = 0;
        for (int64_t t = 0; t < ne; t++)
            if (el[t] && !hull_add(&h, P, ins, ea[t], eb[t], p)) goto done;
    }
    res = 0;
    for (int64_t j = 0; j < h.n; j++) {
        if (!h.alive[j]) continue;
        if (res == outcap) { res = -1; goto done; }
        memcpy(outF + 3 * res, h.F + 3 * j, sizeof(int64_t) * 3);
        memcpy(outN + 3 * res, h.N + 3 * j, sizeof(double) * 3);
        res++;
    }
done:
    free(h.F); free(h.N); free(h.C); free(h.alive); free(seen); free(ea); free(eb); free(el);
    return res;
}
