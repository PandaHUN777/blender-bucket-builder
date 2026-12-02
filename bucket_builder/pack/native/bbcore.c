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

API int bb_version(void) { return 4; }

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
 * fine cells grouped in coarse blocks of 4 x 4 x 4 (a counting sort); a box bounds what its points
 * reach along a direction, so per direction only the blocks, then the cells in them, that reach the
 * best point known are searched (2026-12-01: the blocks, and a first point from nearby directions,
 * made it about twice as fast). minbox._extreme_index_cells is the NumPy version. */
static void extremes_side(const double *xs, const double *ys, const double *zs, const int64_t *orig,
                          const int64_t *where, const int64_t *cstart, const double *cbox, int64_t nc,
                          const int64_t *bstart, const double *bbox, int64_t nb,
                          const double *d, int64_t n, double sign, int64_t *out) {
    for (int64_t j = 0; j < n; j++) {
        const double dx = sign * d[3 * j], dy = sign * d[3 * j + 1], dz = sign * d[3 * j + 2];
        const double ax = fabs(dx), ay = fabs(dy), az = fabs(dz);
        /* a first point: the best of the points already found for directions close to this one
         * (on a Fibonacci sphere, those a Fibonacci number of steps back), else of each cell's
         * first point. Only where the search starts: the point found is the same. */
        double best = -INFINITY;
        int64_t bi = 0;
        if (j >= 8) {
            static const int64_t back[] = {1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233};
            for (int b = 0; b < 12 && back[b] <= j; b++) {
                int64_t k = where[out[j - back[b]]];
                double v = dx * xs[k] + dy * ys[k] + dz * zs[k];
                if (v > best || (v == best && orig[k] < bi)) { best = v; bi = orig[k]; }
            }
        } else {
            for (int64_t c = 0; c < nc; c++) {
                int64_t k = cstart[c];
                double v = dx * xs[k] + dy * ys[k] + dz * zs[k];
                if (v > best || (v == best && orig[k] < bi)) { best = v; bi = orig[k]; }
            }
        }
        for (int64_t q = 0; q < nb; q++) {
            const double *b = bbox + 6 * q;
            double up = dx * b[0] + dy * b[1] + dz * b[2] + (ax * b[3] + ay * b[4] + az * b[5]);
            if (up < best - 1e-9 * (fabs(best) + 1.0)) continue;
            for (int64_t c = bstart[q]; c < bstart[q + 1]; c++) {
                const double *cb = cbox + 6 * c;   /* center, half size */
                double cu = dx * cb[0] + dy * cb[1] + dz * cb[2] + (ax * cb[3] + ay * cb[4] + az * cb[5]);
                if (cu < best - 1e-9 * (fabs(best) + 1.0)) continue;
                for (int64_t k = cstart[c]; k < cstart[c + 1]; k++) {
                    double v = dx * xs[k] + dy * ys[k] + dz * zs[k];
                    if (v > best || (v == best && orig[k] < bi)) { best = v; bi = orig[k]; }
                }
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
    /* blocks per side (rb), each 4 x 4 x 4 cells: about 8 points per cell of a full cube's grid,
     * which for a surface is a few dozen points per occupied cell */
    int64_t rb = (int64_t)cbrt((double)m / 512.0);
    if (rb < 1) rb = 1;
    if (rb > 24) rb = 24;
    const int64_t res = 4 * rb;
    double sc[3];
    for (int a = 0; a < 3; a++) sc[a] = mx[a] > mn[a] ? res / (mx[a] - mn[a]) : 0.0;
    int64_t ncell = res * res * res;
    int64_t *cid = (int64_t *)malloc(sizeof(int64_t) * m);
    int64_t *cnt = (int64_t *)calloc(ncell + 1, sizeof(int64_t));
    int64_t *orig = (int64_t *)malloc(sizeof(int64_t) * m);
    double *x = (double *)malloc(sizeof(double) * m * 3);
    int64_t *cstart = (int64_t *)malloc(sizeof(int64_t) * (ncell + 1));
    double *cbox = (double *)malloc(sizeof(double) * 6 * ncell);
    int64_t *cblock = (int64_t *)malloc(sizeof(int64_t) * ncell);
    int64_t *bstart = (int64_t *)malloc(sizeof(int64_t) * (ncell + 1));
    double *bbox = (double *)malloc(sizeof(double) * 6 * ncell);
    int64_t *where = (int64_t *)malloc(sizeof(int64_t) * m);   /* a point's place in the sorted order */
    int64_t *pos = (int64_t *)malloc(sizeof(int64_t) * ncell);
    if (!cid || !cnt || !orig || !x || !cstart || !cbox || !cblock || !bstart || !bbox || !where || !pos) goto done;
    for (int64_t i = 0; i < m; i++) {
        int64_t q[3];
        for (int a = 0; a < 3; a++) {
            q[a] = (int64_t)((p[3 * i + a] - mn[a]) * sc[a]);
            if (q[a] >= res) q[a] = res - 1;
            if (q[a] < 0) q[a] = 0;
        }
        /* block-major: the cells of one block next to each other */
        int64_t blk = ((q[0] >> 2) * rb + (q[1] >> 2)) * rb + (q[2] >> 2);
        cid[i] = blk * 64 + ((q[0] & 3) * 4 + (q[1] & 3)) * 4 + (q[2] & 3);
        cnt[cid[i] + 1]++;
    }
    for (int64_t c = 0; c < ncell; c++) cnt[c + 1] += cnt[c];
    /* occupied cells, in order; points placed by cell keeping their order (stable) */
    int64_t nc = 0;
    for (int64_t c = 0; c < ncell; c++) {
        pos[c] = cnt[c];
        if (cnt[c + 1] > cnt[c]) { cblock[nc] = c >> 6; cstart[nc++] = cnt[c]; }
    }
    cstart[nc] = m;
    double *xs = x, *ys = x + m, *zs = x + 2 * m;
    for (int64_t i = 0; i < m; i++) {
        int64_t k = pos[cid[i]]++;
        xs[k] = p[3 * i]; ys[k] = p[3 * i + 1]; zs[k] = p[3 * i + 2];
        orig[k] = i;
    }
    int64_t nb = 0;
    double blo[3], bhi[3];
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
        if (c == 0 || cblock[c] != cblock[c - 1]) {          /* a new block */
            if (c) for (int a = 0; a < 3; a++) {
                bbox[6 * (nb - 1) + a] = 0.5 * (blo[a] + bhi[a]);
                bbox[6 * (nb - 1) + 3 + a] = 0.5 * (bhi[a] - blo[a]);
            }
            bstart[nb++] = c;
            for (int a = 0; a < 3; a++) { blo[a] = lo3[a]; bhi[a] = hi3[a]; }
        } else {
            for (int a = 0; a < 3; a++) {
                if (lo3[a] < blo[a]) blo[a] = lo3[a];
                if (hi3[a] > bhi[a]) bhi[a] = hi3[a];
            }
        }
    }
    for (int a = 0; a < 3; a++) {
        bbox[6 * (nb - 1) + a] = 0.5 * (blo[a] + bhi[a]);
        bbox[6 * (nb - 1) + 3 + a] = 0.5 * (bhi[a] - blo[a]);
    }
    bstart[nb] = nc;
    for (int64_t k = 0; k < m; k++) where[orig[k]] = k;
    extremes_side(xs, ys, zs, orig, where, cstart, cbox, nc, bstart, bbox, nb, d, n, 1.0, hi);
    extremes_side(xs, ys, zs, orig, where, cstart, cbox, nc, bstart, bbox, nb, d, n, -1.0, lo);
done:
    free(cid); free(cnt); free(orig); free(x); free(cstart); free(cbox); free(cblock); free(bstart);
    free(bbox); free(where); free(pos);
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

/* ------------------------------------------------------------ quickhull (pack/minbox.py) */

typedef struct {
    int64_t *v, *nb, *head;      /* per face: 3 vertices (counter-clockwise from outside), 3 neighbors
                                    (across edge i = v[i] -> v[i+1]), first outside point */
    double *n, *c;               /* unit outward normal, offset */
    uint8_t *alive, *mark;
    int64_t count, cap;
} QH;

static int qh_grow(QH *h) {
    if (h->count < h->cap) return 1;
    int64_t cap = h->cap * 2;
    void *p;
#define GROW(f, T, k) p = realloc(h->f, sizeof(T) * (k) * cap); if (!p) return 0; h->f = (T *)p;
    GROW(v, int64_t, 3) GROW(nb, int64_t, 3) GROW(head, int64_t, 1)
    GROW(n, double, 3) GROW(c, double, 1) GROW(alive, uint8_t, 1) GROW(mark, uint8_t, 1)
#undef GROW
    h->cap = cap;
    return 1;
}

static int64_t qh_face(QH *h, const double *P, int64_t a, int64_t b, int64_t c) {
    if (!qh_grow(h)) return -1;
    int64_t j = h->count++;
    const double *pa = P + 3 * a, *pb = P + 3 * b, *pc = P + 3 * c;
    double u0 = pb[0] - pa[0], u1 = pb[1] - pa[1], u2 = pb[2] - pa[2];
    double v0 = pc[0] - pa[0], v1 = pc[1] - pa[1], v2 = pc[2] - pa[2];
    double n0 = u1 * v2 - u2 * v1, n1 = u2 * v0 - u0 * v2, n2 = u0 * v1 - u1 * v0;
    double ln = sqrt(n0 * n0 + n1 * n1 + n2 * n2);
    if (ln > 0) { n0 /= ln; n1 /= ln; n2 /= ln; }
    h->v[3 * j] = a; h->v[3 * j + 1] = b; h->v[3 * j + 2] = c;
    h->nb[3 * j] = h->nb[3 * j + 1] = h->nb[3 * j + 2] = -1;
    h->n[3 * j] = n0; h->n[3 * j + 1] = n1; h->n[3 * j + 2] = n2;
    h->c[j] = n0 * pa[0] + n1 * pa[1] + n2 * pa[2];
    h->head[j] = -1; h->alive[j] = 1; h->mark[j] = 0;
    return j;
}

static double qh_dist(const QH *h, int64_t f, const double *q) {
    return h->n[3 * f] * q[0] + h->n[3 * f + 1] * q[1] + h->n[3 * f + 2] * q[2] - h->c[f];
}

/* The convex hull of P (m points), from a first tetrahedron init (4 indices) and a point inside it,
 * with points within eps of a face counted as on it. Writes the faces (vertex triples, counter-
 * clockwise from outside) and unit outward normals; returns how many, or -1 (out of memory, outcap
 * too small, or a broken hull). Quickhull: each face keeps the points outside it; the furthest point
 * of the first face with any is added, the faces it sees found by walking neighbors, and their
 * points handed to the new faces. */
API int64_t bb_quickhull(const double *P, int64_t m, const int64_t *init, const double *ins, double eps,
                         int64_t *outF, double *outN, int64_t outcap) {
    QH h = {0};
    int64_t res = -1;
    h.cap = 64;
    h.v = malloc(sizeof(int64_t) * 3 * h.cap); h.nb = malloc(sizeof(int64_t) * 3 * h.cap);
    h.head = malloc(sizeof(int64_t) * h.cap); h.n = malloc(sizeof(double) * 3 * h.cap);
    h.c = malloc(sizeof(double) * h.cap); h.alive = malloc(h.cap); h.mark = malloc(h.cap);
    int64_t *nextp = malloc(sizeof(int64_t) * (m > 0 ? m : 1));
    int64_t scap = 64, hcap = 64, vcap = 64;
    int64_t *stack = malloc(sizeof(int64_t) * scap);
    int64_t *hor = malloc(sizeof(int64_t) * 2 * hcap);     /* horizon: (visible face, edge) */
    int64_t *vis = malloc(sizeof(int64_t) * vcap);
    if (!h.v || !h.nb || !h.head || !h.n || !h.c || !h.alive || !h.mark || !nextp || !stack || !hor || !vis) goto done;
    {
        int64_t i0 = init[0], i1 = init[1], i2 = init[2], i3 = init[3];
        /* orient the first face away from the inside point */
        const double *a = P + 3 * i0, *b = P + 3 * i1, *c = P + 3 * i2;
        double u[3] = {b[0] - a[0], b[1] - a[1], b[2] - a[2]}, w[3] = {c[0] - a[0], c[1] - a[1], c[2] - a[2]};
        double nn[3] = {u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]};
        if (nn[0] * (a[0] - ins[0]) + nn[1] * (a[1] - ins[1]) + nn[2] * (a[2] - ins[2]) < 0) {
            int64_t t = i1; i1 = i2; i2 = t;
        }
        /* faces: (0 1 2) and the three around apex 3, each counter-clockwise from outside */
        if (qh_face(&h, P, i0, i1, i2) < 0 || qh_face(&h, P, i1, i0, i3) < 0 ||
            qh_face(&h, P, i2, i1, i3) < 0 || qh_face(&h, P, i0, i2, i3) < 0) goto done;
        /* neighbors: face 0 edges (0-1, 1-2, 2-0) border faces 1, 2, 3 */
        /* set by matching edges (only 4 faces) */
        for (int64_t f = 0; f < 4; f++)
            for (int e = 0; e < 3; e++) {
                int64_t ea = h.v[3 * f + e], eb = h.v[3 * f + (e + 1) % 3];
                for (int64_t g = 0; g < 4; g++)
                    for (int k = 0; k < 3; k++)
                        if (h.v[3 * g + k] == eb && h.v[3 * g + (k + 1) % 3] == ea) h.nb[3 * f + e] = g;
            }
        for (int64_t f = 0; f < 12; f++) if (h.nb[f] < 0) goto done;
        /* every other point to the first face it is outside */
        for (int64_t p = 0; p < m; p++) {
            if (p == i0 || p == i1 || p == i2 || p == i3) continue;
            for (int64_t f = 0; f < 4; f++)
                if (qh_dist(&h, f, P + 3 * p) > eps) { nextp[p] = h.head[f]; h.head[f] = p; break; }
        }
    }
    for (int64_t cur = 0; cur < h.count; cur++) {
        if (!h.alive[cur] || h.head[cur] < 0) continue;
        /* the furthest outside point */
        int64_t p = -1;
        double best = -1.0;
        for (int64_t q = h.head[cur]; q >= 0; q = nextp[q]) {
            double d = qh_dist(&h, cur, P + 3 * q);
            if (d > best) { best = d; p = q; }
        }
        const double *pp = P + 3 * p;
        /* the faces p sees (connected, from cur) and the horizon edges around them */
        int64_t nv = 0, nh = 0, ns = 0;
        h.mark[cur] = 1;
        vis[nv++] = cur;
        stack[ns++] = cur;
        while (ns) {
            int64_t f = stack[--ns];
            for (int e = 0; e < 3; e++) {
                int64_t g = h.nb[3 * f + e];
                if (h.mark[g]) continue;
                if (qh_dist(&h, g, pp) > eps) {
                    h.mark[g] = 1;
                    if (nv == vcap) { vcap *= 2; int64_t *t = realloc(vis, sizeof(int64_t) * vcap); if (!t) goto done; vis = t; }
                    vis[nv++] = g;
                    if (ns == scap) { scap *= 2; int64_t *t = realloc(stack, sizeof(int64_t) * scap); if (!t) goto done; stack = t; }
                    stack[ns++] = g;
                } else {
                    if (nh == hcap) { hcap *= 2; int64_t *t = realloc(hor, sizeof(int64_t) * 2 * hcap); if (!t) goto done; hor = t; }
                    hor[2 * nh] = f; hor[2 * nh + 1] = e; nh++;
                }
            }
        }
        /* chain the horizon: each edge a -> b followed by the one that starts at b */
        for (int64_t k = 0; k + 1 < nh; k++) {
            int64_t f = hor[2 * k], e = hor[2 * k + 1];
            int64_t b = h.v[3 * f + (e + 1) % 3], found = -1;
            for (int64_t t = k + 1; t < nh; t++)
                if (h.v[3 * hor[2 * t] + hor[2 * t + 1]] == b) { found = t; break; }
            if (found < 0) goto done;
            int64_t tf = hor[2 * (k + 1)], te = hor[2 * (k + 1) + 1];
            hor[2 * (k + 1)] = hor[2 * found]; hor[2 * (k + 1) + 1] = hor[2 * found + 1];
            hor[2 * found] = tf; hor[2 * found + 1] = te;
        }
        if (nh < 3 || h.v[3 * hor[0] + hor[1]] != h.v[3 * hor[2 * (nh - 1)] + (hor[2 * (nh - 1) + 1] + 1) % 3])
            goto done;
        /* new faces (a, b, p) on the horizon */
        int64_t first = h.count;
        for (int64_t k = 0; k < nh; k++) {
            int64_t f = hor[2 * k], e = hor[2 * k + 1];
            int64_t a = h.v[3 * f + e], b = h.v[3 * f + (e + 1) % 3], g = h.nb[3 * f + e];
            int64_t nf = qh_face(&h, P, a, b, p);
            if (nf < 0) goto done;
            h.nb[3 * nf] = g;
            for (int q = 0; q < 3; q++) if (h.nb[3 * g + q] == f) h.nb[3 * g + q] = nf;
        }
        for (int64_t k = 0; k < nh; k++) {
            int64_t nf = first + k;
            h.nb[3 * nf + 1] = first + (k + 1) % nh;        /* b -> p: the next new face */
            h.nb[3 * nf + 2] = first + (k + nh - 1) % nh;   /* p -> a: the previous one */
        }
        /* the seen faces' points go to the first new face they are outside */
        for (int64_t k = 0; k < nv; k++) {
            int64_t f = vis[k];
            h.alive[f] = 0;
            int64_t q = h.head[f];
            while (q >= 0) {
                int64_t nq = nextp[q];
                if (q != p)
                    for (int64_t t = first; t < h.count; t++)
                        if (qh_dist(&h, t, P + 3 * q) > eps) { nextp[q] = h.head[t]; h.head[t] = q; break; }
                q = nq;
            }
            h.head[f] = -1;
        }
    }
    res = 0;
    for (int64_t j = 0; j < h.count; j++) {
        if (!h.alive[j]) continue;
        if (res == outcap) { res = -1; goto done; }
        memcpy(outF + 3 * res, h.v + 3 * j, sizeof(int64_t) * 3);
        memcpy(outN + 3 * res, h.n + 3 * j, sizeof(double) * 3);
        res++;
    }
done:
    free(h.v); free(h.nb); free(h.head); free(h.n); free(h.c); free(h.alive); free(h.mark);
    free(nextp); free(stack); free(hor); free(vis);
    return res;
}

/* ------------------------------------------------------------ smallest boxes (pack/minbox.py) */

static double cross2(const double *o, const double *a, const double *b) {
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
}
/* The smallest rectangle around 2-D points pts (n x 2, sorted in place): its area, and in cs the
 * direction (c, s) of its first side. Monotone chain hull, then rotating calipers (exact). */
static double min_rect(double *pts, int64_t n, double *hull, double *cs) {
    /* shell sort by (x, y): a few hundred points, no comparator calls */
    static const int64_t gaps[] = {701, 301, 132, 57, 23, 10, 4, 1};
    for (int g = 0; g < 8; g++) {
        int64_t gap = gaps[g];
        for (int64_t i = gap; i < n; i++) {
            double x = pts[2 * i], y = pts[2 * i + 1];
            int64_t j = i;
            while (j >= gap && (pts[2 * (j - gap)] > x || (pts[2 * (j - gap)] == x && pts[2 * (j - gap) + 1] > y))) {
                pts[2 * j] = pts[2 * (j - gap)]; pts[2 * j + 1] = pts[2 * (j - gap) + 1];
                j -= gap;
            }
            pts[2 * j] = x; pts[2 * j + 1] = y;
        }
    }
    int64_t h = 0;
    for (int64_t i = 0; i < n; i++) {
        while (h >= 2 && cross2(hull + 2 * (h - 2), hull + 2 * (h - 1), pts + 2 * i) <= 0) h--;
        hull[2 * h] = pts[2 * i]; hull[2 * h + 1] = pts[2 * i + 1]; h++;
    }
    for (int64_t i = n - 2, t = h + 1; i >= 0; i--) {
        while (h >= t && cross2(hull + 2 * (h - 2), hull + 2 * (h - 1), pts + 2 * i) <= 0) h--;
        hull[2 * h] = pts[2 * i]; hull[2 * h + 1] = pts[2 * i + 1]; h++;
    }
    h--;                                   /* last = first */
    if (h < 3) { cs[0] = 1; cs[1] = 0; return 0.0; }
    double best = INFINITY;
    int64_t r = 0, u = 0, l = 0;
    for (int64_t i = 0; i < h; i++) {
        const double ax = hull[2 * i], ay = hull[2 * i + 1];
        const int64_t i1 = i + 1 < h ? i + 1 : 0;
        double ex = hull[2 * i1] - ax, ey = hull[2 * i1 + 1] - ay, len = sqrt(ex * ex + ey * ey);
        if (len <= 0) continue;
        ex /= len; ey /= len;
#define DE(j) (hull[2 * (j)] * ex + hull[2 * (j) + 1] * ey)
#define DN(j) (-hull[2 * (j)] * ey + hull[2 * (j) + 1] * ex)
#define NX(j) ((j) + 1 < h ? (j) + 1 : 0)
        if (i == 0) {
            for (int64_t j = 1; j < h; j++) {
                if (DE(j) > DE(r)) r = j;
                if (DN(j) > DN(u)) u = j;
                if (DE(j) < DE(l)) l = j;
            }
        } else {
            for (int64_t c = 0; c < h && DE(NX(r)) > DE(r); c++) r = NX(r);
            for (int64_t c = 0; c < h && DN(NX(u)) > DN(u); c++) u = NX(u);
            for (int64_t c = 0; c < h && DE(NX(l)) < DE(l); c++) l = NX(l);
        }
        double area = (DE(r) - DE(l)) * (DN(u) - DN(i));
#undef DE
#undef DN
#undef NX
        if (area < best) { best = area; cs[0] = ex; cs[1] = ey; }
    }
    return best;
}

/* For each direction, in the order given: the smallest box with a side across it around a convex
 * hull (vertices hv, k; edges ev and the two faces of each, ef, ne; unit face normals nrm, f). The
 * shadow's outline is made of the hull edges between faces turned toward and away from the
 * direction, so only their vertices are measured. Writes frames (rows u, v, d) and volumes (infinite
 * for directions skipped by the bound) in the order given, and returns how many it measured. */
static const double *box_key;
static int cmp_key(const void *a, const void *b) {
    double x = box_key[*(const int64_t *)a], y = box_key[*(const int64_t *)b];
    if (x < y) return -1;
    if (x > y) return 1;
    return *(const int64_t *)a < *(const int64_t *)b ? -1 : 1;    /* stable */
}

API int64_t bb_box_dirs(const double *hv, int64_t k, const int64_t *ev, const int64_t *ef, int64_t ne,
                        const double *nrm, const double *farea, int64_t f, const double *dirs, int64_t nd,
                        double tol, double *frames, double *vols) {
    double bestv = INFINITY;
    int64_t jj = 0;
    double *s = (double *)malloc(sizeof(double) * f);
    int64_t *stamp = (int64_t *)malloc(sizeof(int64_t) * k);
    double *pts = (double *)malloc(sizeof(double) * 2 * k);
    double *hull = (double *)malloc(sizeof(double) * 2 * (2 * k + 2));
    double *bound = (double *)malloc(sizeof(double) * (nd ? nd : 1));
    int64_t *order = (int64_t *)malloc(sizeof(int64_t) * (nd ? nd : 1));
    if (!s || !stamp || !pts || !hull || !bound || !order) {
        free(s); free(stamp); free(pts); free(hull); free(bound); free(order);
        return -1;
    }
    for (int64_t i = 0; i < k; i++) stamp[i] = -1;
    /* a box across d is at least the hull's width along d times the area of its shadow (half the
     * sum of |n . d| times face area): directions are measured from the lowest bound up, and the
     * rest skipped once their bound passes the best box (the same box as measuring them all) */
    for (int64_t j = 0; j < nd; j++) {
        const double *d = dirs + 3 * j;
        double lo = INFINITY, hi = -INFINITY, sh = 0.0;
        for (int64_t i = 0; i < k; i++) {
            double w = hv[3 * i] * d[0] + hv[3 * i + 1] * d[1] + hv[3 * i + 2] * d[2];
            if (w < lo) lo = w;
            if (w > hi) hi = w;
        }
        for (int64_t t = 0; t < f; t++)
            sh += fabs(nrm[3 * t] * d[0] + nrm[3 * t + 1] * d[1] + nrm[3 * t + 2] * d[2]) * farea[t];
        bound[j] = (hi - lo) * 0.5 * sh;
        order[j] = j;
        vols[j] = INFINITY;
    }
    box_key = bound;
    qsort(order, nd, sizeof(int64_t), cmp_key);
    for (; jj < nd; jj++) {
        const int64_t j = order[jj];
        if (bound[j] > bestv * (1.0 + 1e-9)) break;
        const double *d = dirs + 3 * j;
        double a[3] = {1, 0, 0};
        if (!(fabs(d[0]) < 0.9)) { a[0] = 0; a[1] = 1; }
        double U[3] = {a[1] * d[2] - a[2] * d[1], a[2] * d[0] - a[0] * d[2], a[0] * d[1] - a[1] * d[0]};
        double ln = sqrt(U[0] * U[0] + U[1] * U[1] + U[2] * U[2]);
        U[0] /= ln; U[1] /= ln; U[2] /= ln;
        double V[3] = {d[1] * U[2] - d[2] * U[1], d[2] * U[0] - d[0] * U[2], d[0] * U[1] - d[1] * U[0]};
        for (int64_t t = 0; t < f; t++) s[t] = nrm[3 * t] * d[0] + nrm[3 * t + 1] * d[1] + nrm[3 * t + 2] * d[2];
        int64_t n = 0;
        for (int64_t e = 0; e < ne; e++) {
            if ((s[ef[2 * e]] > tol) == (s[ef[2 * e + 1]] > tol)) continue;
            for (int q = 0; q < 2; q++) {
                int64_t v = ev[2 * e + q];
                if (stamp[v] == jj) continue;
                stamp[v] = jj;
                const double *p = hv + 3 * v;
                pts[2 * n] = p[0] * U[0] + p[1] * U[1] + p[2] * U[2];
                pts[2 * n + 1] = p[0] * V[0] + p[1] * V[1] + p[2] * V[2];
                n++;
            }
        }
        double lo = INFINITY, hi = -INFINITY;
        for (int64_t i = 0; i < k; i++) {
            double w = hv[3 * i] * d[0] + hv[3 * i + 1] * d[1] + hv[3 * i + 2] * d[2];
            if (w < lo) lo = w;
            if (w > hi) hi = w;
        }
        double cs[2] = {1, 0};
        double area = n >= 3 ? min_rect(pts, n, hull, cs) : 0.0;
        double *F = frames + 9 * j;
        for (int c = 0; c < 3; c++) {
            F[c] = cs[0] * U[c] + cs[1] * V[c];
            F[3 + c] = -cs[1] * U[c] + cs[0] * V[c];
            F[6 + c] = d[c];
        }
        vols[j] = area * (hi - lo);
        if (vols[j] < bestv) bestv = vols[j];
    }
    free(s); free(stamp); free(pts); free(hull); free(bound); free(order);
    return jj;
}

/* The boxes of the points P (m) in nf frames (rows u, v, w each): writes each frame's extents
 * (nf x 3). One pass over the points (minbox measures its best few boxes on every point). */
API void bb_box_extents(const double *P, int64_t m, const double *F, int64_t nf, double *ext) {
    double lo[48], hi[48];
    if (nf > 16) nf = 16;
    for (int64_t r = 0; r < 3 * nf; r++) { lo[r] = INFINITY; hi[r] = -INFINITY; }
    for (int64_t i = 0; i < m; i++) {
        const double x = P[3 * i], y = P[3 * i + 1], z = P[3 * i + 2];
        for (int64_t r = 0; r < 3 * nf; r++) {
            double w = F[3 * r] * x + F[3 * r + 1] * y + F[3 * r + 2] * z;
            if (w < lo[r]) lo[r] = w;
            if (w > hi[r]) hi[r] = w;
        }
    }
    for (int64_t r = 0; r < 3 * nf; r++) ext[r] = hi[r] - lo[r];
}
