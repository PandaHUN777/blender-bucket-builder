# SPDX-License-Identifier: GPL-3.0-or-later
"""Bucket Builder reel 2 (the packer): the edit -> out/pack.mp4.

    demo/pack/make.sh edit                       # the video
    demo/pack/make.sh edit --times               # where each clip starts
    demo/pack/make.sh edit --still 12.5 x.png    # one frame, with captions
    demo/pack/make.sh edit --stills DIR          # clean stills for a web page (no captions)

The numbers in the captions come from the capture (cache/pack/facts.json: the live pack and what the
build check found) and the packs' logs (make.sh pack).
"""
import dataclasses
import json
import math
import os
import re
import subprocess
import sys
from dataclasses import dataclass

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lib"))
from compose import Caption, Edit, Frames, Panel, Still, FPS, H, W, font, gradient, hero_card, render, still  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

CACHE = os.path.join(ROOT, "cache", "pack")
FR = os.path.join(CACHE, "frames")
OUT = os.path.join(ROOT, "out", "pack.mp4")
ADDON = os.path.join(CACHE, "addon", "current", "bucket_builder")
DATE = "December 2026"

F = json.load(open(os.path.join(CACHE, "facts.json")))
GAP, WALL, LIMIT = float(F["gap"]), float(F["wall"]), float(F["limit"])


def pack_log(name):
    t = open(os.path.join(CACHE, name + ".log")).read()
    return {"h": float(re.search(r"packed height\s+([\d.]+)", t).group(1)),
            "d": float(re.search(r"3D density\s+([\d.]+)", t).group(1)),
            "peak": float(re.search(r"peak ([\d.]+) %", t).group(1)),
            "s": float(re.search(r"pack ([\d.]+) s", t).group(1)),
            "n": int(re.search(r"placed\s+(\d+)", t).group(1))}


D0, KEEP, WED, CG, CB = (pack_log(n) for n in ("d0", "keep", "wedges", "chips/good", "chips/bad"))


def seg(name, **kw):
    return Frames(os.path.join(FR, name), **kw)


@dataclass
class Anim:
    """A generated animation: make(i) -> image for frame i (a module-level function, so it pickles)."""
    make: object
    seconds: float
    fade_in: float = 0.0
    name: str = "anim"

    @property
    def n(self):
        return int(round(self.seconds * FPS))

    def frame(self, i):
        return self.make(i)


def card():
    """The first and the last frame of the video (PowerPoint shows one of them as its poster)."""
    im = Image.open(os.path.join(FR, "z_hero", "0000.png")).convert("RGB")
    if im.size != (W, H):
        im = im.crop((0, 30, 1920, 1110))
    return hero_card(im, "Auto Packer", ["Nesting like shapes,", "even layers, exact gaps"], "Calvin Young",
                     [f"Bucket Builder for Blender  ·  Made with Claude  ·  {DATE}"])


# ------------------------------------------------------------------ the checklist (Build OK)

INK, MUTED, BAR, GOOD = (235, 237, 241), (165, 170, 178), (242, 165, 49), (92, 196, 120)
CL_X, CL_Y, CL_W, ROW = 30, 120, 640, 58


def checks():
    """Only what the build check really found (facts.json), in the order shown."""
    s, out = F.get("status", {}), []
    if s.get("collisions") == 0:
        out.append("No collisions")
    if s.get("clearance") == 0:
        out.append(f"No two parts closer than {GAP:g} mm")
    if s.get("near_wall") == 0:
        out.append(f"No part closer than {WALL:g} mm to a wall")
    if not (s.get("outside") or s.get("partly_out") or s.get("touching")):
        out.append("Every part inside the build volume")
    if F.get("mesh_issues") == 0:
        out.append("Every part a closed, manifold mesh")
    if F.get("dense_bands_live") == 0:
        out.append("Density even by height: no crowded layers")
    return out


def cl_box():
    n = len(checks())
    h = 96 + n * ROW + 120
    im = Image.new("RGBA", (CL_W, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, CL_W - 1, h - 1), 18, fill=(17, 18, 21, 228))
    d.text((30, 24), "Build check", font=font("bold", 36), fill=INK)
    d.line((30, 96 + n * ROW + 10, CL_W - 30, 96 + n * ROW + 10), fill=(70, 74, 82), width=2)
    return im


def _tick(d, x, y, r=17):
    d.ellipse((x, y, x + 2 * r, y + 2 * r), fill=GOOD)
    d.line((x + 0.5 * r, y + 1.05 * r, x + 0.88 * r, y + 1.45 * r, x + 1.55 * r, y + 0.6 * r), fill=(17, 18, 21), width=5)


def cl_item(k):
    im = Image.new("RGBA", (CL_W - 40, ROW), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    _tick(d, 10, 10)
    d.text((62, 9), checks()[k], font=font("regular", 31), fill=INK)
    return im


def cl_time():
    im = Image.new("RGBA", (CL_W - 40, 110), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((10, 6), f"Packed in {float(F['seconds']):.0f} s", font=font("bold", 54), fill=(255, 196, 92))
    d.text((12, 72), f"{F['placed']} of {F['total']} parts, {float(F['height']):.0f} mm high", font=font("regular", 26), fill=MUTED)
    return im


def _item_panels():
    out = [Panel(cl_box, "d_result", 0.4, "d_result", None, x=CL_X, y=CL_Y)]
    for k in range(len(checks())):
        out.append(Panel(_bind(cl_item, k), "d_result", 1.0 + 0.75 * k, "d_result", None, x=CL_X + 20, y=CL_Y + 96 + k * ROW, fade=0.2))
    out.append(Panel(cl_time, "d_result", 1.3 + 0.75 * len(checks()), "d_result", None, x=CL_X + 20,
                     y=CL_Y + 96 + len(checks()) * ROW + 22, fade=0.3))
    return out


@dataclass
class _bind:
    fn: object
    k: int

    def __call__(self):
        return self.fn(self.k)


# ------------------------------------------------------------------ density: kept low vs staggered

def profile(name):
    """Density of each 1 mm layer, from the packer's own report."""
    path = os.path.join(CACHE, name + ".profile")
    src = os.path.join(CACHE, name + ".3mf")
    if not os.path.exists(path) or os.path.getmtime(path) < os.path.getmtime(src):
        t = subprocess.run([sys.executable, "-m", "pack", "report", src, "--volume", "380", "284", "380", "--profile"],
                           cwd=ADDON, capture_output=True, text=True).stdout
        rows = re.findall(r"^\s+([\d.]+)\s+([\d.]+) %", t, re.M)
        with open(path, "w") as f:
            json.dump([[float(a), float(b)] for a, b in rows], f)
    return json.load(open(path))


def peak(name):
    return max(v for _z, v in profile(name))


def _layers(d, x, y, w, h, rows, title, note, top, scale=50.0):
    d.text((x, y), title, font=font("bold", 25), fill=INK)
    y0 = y + 40
    d.line((x, y0, x, y0 + h), fill=(90, 94, 102), width=1)         # the baseline: 0 %
    u = h / top
    for z, v in rows:
        if z >= top:
            continue
        yy = y0 + h - (z + 1) * u
        d.rounded_rectangle((x, yy + 0.5, x + max(1.0, w * v / scale), yy + u - 0.5), 1, fill=BAR)
    d.text((x, y0 + h + 8), note, font=font("regular", 22), fill=MUTED)


def panel_density():
    """Small multiples on one scale: the same parts and limit, kept low and staggered."""
    w, h = 430, 560
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 16, fill=(17, 18, 21, 232))
    d.text((22, 16), "Density of each 1 mm layer", font=font("bold", 26), fill=INK)
    d.text((22, 50), f"same parts, {LIMIT:g} % limit, same scale", font=font("regular", 20), fill=MUTED)
    keep, live = profile("keep"), profile("live")
    top = max(max(z for z, _ in keep), max(z for z, _ in live)) + 2
    ch = 340
    _layers(d, 22, 92, 170, ch, keep, "Kept low", f"busiest {peak('keep'):.0f} %", top)
    _layers(d, 232, 92, 170, ch, live, "Staggered", f"busiest {peak('live'):.0f} %", top)
    return im


# ------------------------------------------------------------------ how the FFT finds room

U = 11                                   # pixels per 4 mm cell


def fit_map():
    """One gear, every place it could stand on the floor among the parts already there (the live layout's
    lowest parts): a real correlation of their voxel grids by FFT, as the packer does (4 mm cells)."""
    path = os.path.join(CACHE, "fit_map2.npz")
    if not os.path.exists(path) or os.path.getmtime(path) < os.path.getmtime(os.path.join(CACHE, "live.3mf")):
        code = r"""
import sys, numpy as np
from pack import meshio, voxel
h, gap = 4.0, 3.0
items = meshio.read(sys.argv[1]).items
n = (95, 71, 24)
taken = np.zeros(n, bool)
placed = [i for i in items if np.asarray(i.matrix)[2, 3] < 30][::2]
for it in placed:
    M = np.asarray(it.matrix)
    pg = voxel.voxelize(it.mesh.verts, it.mesh.tris, M[:3, :3], h, gap)
    o = np.floor((np.asarray(pg.origin) + M[:3, 3]) / h).astype(int)
    idx = np.argwhere(pg.solid) + o
    idx = idx[(idx >= 0).all(1) & (idx < n).all(1)]
    taken[tuple(idx.T)] = True
gear = next(i for i in items if i.name.startswith('part-002#'))      # a mid-size gear
pg = voxel.voxelize(gear.mesh.verts, gear.mesh.tris, np.eye(3), h, gap)
k = pg.kernel[:, :, :n[2]]
s = [a + b for a, b in zip(n, k.shape)]
# overlap[d] = sum over x of taken[x + d] * kernel[x]: every offset d at once
o = np.fft.irfftn(np.fft.rfftn(taken.astype(float), s) * np.conj(np.fft.rfftn(k.astype(float), s)), s)
ov = np.rint(o[:n[0] - k.shape[0] + 1, :n[1] - k.shape[1] + 1, 0]).astype(int)
np.savez(sys.argv[2], overlap=ov, taken=taken[:, :, :k.shape[2]].any(2), foot=k.any(2), solid=pg.solid.any(2)[:k.shape[0], :k.shape[1]])
"""
        subprocess.run([sys.executable, "-c", code, os.path.join(CACHE, "live.3mf"), path], cwd=ADDON, check=True)
    return np.load(path)


_FFT = {}


def _fft_data():
    if not _FFT:
        m = fit_map()
        ov, taken, foot = m["overlap"], m["taken"], m["foot"]
        free = np.argwhere(ov == 0)
        best = tuple(min(free, key=lambda p: (p[1], p[0])))            # (shown: the one furthest back)
        busy = np.unravel_index(np.argmax(ov), ov.shape)
        mid = tuple(free[len(free) // 2]) if len(free) else best
        _FFT.update(ov=ov, taken=taken, foot=foot, best=best, path=[(2, ov.shape[1] - 2), busy, (busy[0] // 2 + 3, 4), mid])
        bw, bh = taken.shape[0] * U, taken.shape[1] * U
        _FFT["origin"] = ((W - bw) // 2, 110)
        base = gradient().copy()
        d = ImageDraw.Draw(base)
        x0, y0 = _FFT["origin"]
        d.rectangle((x0, y0, x0 + bw, y0 + bh), fill=(44, 47, 54))
        _FFT["empty"] = base.copy()
        for i, j in np.argwhere(taken):
            _cell(d, i, j, (205, 208, 214))
        d.rectangle((x0, y0, x0 + bw, y0 + bh), outline=(120, 170, 230), width=2)
        _FFT["base"] = base
        # every offset coloured by its overlap: one image, all at once
        heat = base.copy()
        dh = ImageDraw.Draw(heat)
        kx, ky = foot.shape
        vmax = math.log1p(max(1, int(ov.max())))
        for i in range(ov.shape[0]):
            for j in range(ov.shape[1]):
                v = int(ov[i, j])
                if v == 0:
                    c = (86, 176, 104)
                else:
                    t = math.log1p(v) / vmax
                    c = (int(150 + 100 * t), int(110 - 80 * t + 60 * (1 - t)), int(60 - 30 * t))
                _cell(dh, i + kx // 2, j + ky // 2, c)
        _FFT["heat"] = heat
        only = base.copy()
        do = ImageDraw.Draw(only)
        for i, j in np.argwhere(ov == 0):
            _cell(do, i + kx // 2, j + ky // 2, (86, 176, 104))
        for i, j in np.argwhere(taken):
            _cell(do, i, j, (205, 208, 214))
        _FFT["fits"] = only
    return _FFT


def _cell(d, i, j, c, inset=1):
    x0, y0 = _FFT["origin"]
    bh = _FFT["taken"].shape[1] * U
    d.rectangle((x0 + i * U, y0 + bh - (j + 1) * U, x0 + (i + 1) * U - inset, y0 + bh - j * U - inset), fill=c)


def _stencil(im, off, fill, outline):
    """The part's footprint (grown by the gap) with its corner at offset `off`."""
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for a, b in np.argwhere(_FFT["foot"]):
        _cell(d, off[0] + a, off[1] + b, fill, inset=0)
    out = Image.alpha_composite(im.convert("RGBA"), lay)
    x0, y0 = _FFT["origin"]
    bh = _FFT["taken"].shape[1] * U
    kx, ky = _FFT["foot"].shape
    ImageDraw.Draw(out).rectangle((x0 + off[0] * U, y0 + bh - (off[1] + ky) * U, x0 + (off[0] + kx) * U, y0 + bh - off[1] * U),
                                  outline=outline, width=3)
    return out


def _label(im, text, color, xy):
    d = ImageDraw.Draw(im)
    f = font("bold", 34)
    w = f.getlength(text)
    x, y = xy
    d.rounded_rectangle((x - 14, y - 8, x + w + 14, y + 46), 10, fill=(17, 18, 21, 235))
    d.text((x, y), text, font=f, fill=color)


def _legend(im, items):
    d = ImageDraw.Draw(im)
    x, y = _FFT["origin"][0], _FFT["origin"][1] - 50
    for text, c in items:
        d.rectangle((x, y + 8, x + 22, y + 30), fill=c)
        d.text((x + 32, y + 2), text, font=font("regular", 26), fill=INK)
        x += 60 + font("regular", 26).getlength(text)


FFT_SECONDS = 15.0


def fft_frame(i):
    D = _fft_data()
    t = i / FPS
    ov, kx, ky = D["ov"], *D["foot"].shape
    x0, y0 = D["origin"]
    bh = D["taken"].shape[1] * U
    if t < 6.0:                                          # the stencil slides over the map, reading its overlap
        im = D["base"].copy()
        u = min(1.0, max(0.0, (t - 0.8) / 4.8))
        pts = D["path"]
        seg_ = min(len(pts) - 2, int(u * (len(pts) - 1)))
        f = u * (len(pts) - 1) - seg_
        f = f * f * (3 - 2 * f)
        a, b = pts[seg_], pts[seg_ + 1]
        off = (int(round(a[0] + (b[0] - a[0]) * f)), int(round(a[1] + (b[1] - a[1]) * f)))
        off = (min(max(off[0], 0), ov.shape[0] - 1), min(max(off[1], 0), ov.shape[1] - 1))
        v = int(ov[off])
        bad = v > 0
        im = _stencil(im, off, (240, 120, 70, 110) if bad else (86, 176, 104, 140), (255, 150, 90) if bad else (120, 220, 140))
        _label(im, f"overlap: {v} cells" if bad else "overlap: 0  fits", (255, 170, 120) if bad else (140, 230, 160),
               (x0 + (off[0] + kx) * U + 16, y0 + bh - (off[1] + ky) * U))
        _legend(im, [("parts already placed (voxels)", (205, 208, 214)), ("the next part, as a stencil", (240, 140, 80))])
        return im.convert("RGB")
    if t < 9.5:                                          # all offsets at once
        a = min(1.0, (t - 6.0) / 0.6)
        im = Image.blend(D["base"], D["heat"], a)
        im = im.convert("RGBA")
        _legend(im, [("overlap > 0: collides", (230, 70, 40)), ("overlap 0: fits", (86, 176, 104))])
        return im.convert("RGB")
    a = min(1.0, (t - 9.5) / 0.6)                        # only the fits, then the one taken
    im = Image.blend(D["heat"], D["fits"], a).convert("RGBA")
    if t > 11.0:
        im = _stencil(im, D["best"], (86, 176, 104, 220), (255, 255, 255))
        _label(im, "taken", (255, 255, 255), (x0 + (D["best"][0] + kx) * U + 16, y0 + bh - (D["best"][1] + ky) * U))
    _legend(im, [("fits", (86, 176, 104)), ("parts already placed", (205, 208, 214))])
    return im.convert("RGB")


# ------------------------------------------------------------------ the timeline

S = F.get("status", {})
DENSE_SHOWN = F.get("dense_bands_d0", 0) > 0
CUT = DENSE_SHOWN and F.get("crosscut")

def build():
    return Edit(
        caption_x=20,
        clips=[
            Still(card, 3.0, name="title"),
            seg("a_pile", hold=3.2, fade_in=0.6),
            seg("b_settings"),
            seg("c_packing", fit=8.0, hold=0.8),
            seg("d_result"),
            seg("d2_voxels", fade_in=0.4),
            Anim(fft_frame, FFT_SECONDS, fade_in=0.4, name="fft"),
            seg("d3_exact", fade_in=0.4),
            seg("f_density"),
            seg("f2_dense"),
            seg("g_clear"),
            seg("k_stack"),
            seg("k_hand"),
            seg("k_scatter"),
            seg("k_bad"),
            seg("k_undo"),
            seg("k_pair"),
            seg("k_good"),
            seg("w_pair", fade_in=0.3),
            seg("w_fill"),
            Still(card, 3.5, fade_in=1.0, name="end"),
        ],
        captions=[
            Caption(f"{F['total']} parts to print", "Unpacked, in front of an empty HP MJF 5600 build volume",
                    "magenta", "a_pile", 0.5),
            Caption("Hard limits: never broken", f"{GAP:g} mm between parts, {WALL:g} mm from the walls, {LIMIT:g} % density at most",
                    "info", "b_settings", 0.2, "b_settings", 3.3),
            Caption("Goals: what it optimizes", "Within those limits: big parts first, then as low and as even as it can",
                    "info", "b_settings", 3.5),
            Caption("Pack", f"Live, sped up {float(F['seconds']) / 8.0:.0f}x. It runs in the background: 8 processes on this workstation",
                    "neutral", "c_packing", 0.0, "c_packing", 5.6),
            Caption(f"{F['placed']} of {F['total']} parts placed", "Parts move in as the packer places them, then it spreads them out",
                    "amber", "c_packing", 5.8),
            Caption("Build OK", f"{float(F['height']):.0f} mm high, {float(F['density']):.1f} % dense", "good", "d_result", 0.3),
            Caption("How it searches: voxels", "Every part becomes a grid (shown at 2 mm); open cavities stay empty for others to nest in",
                    "info", "d2_voxels", 1.0, "d2_voxels", 9.3),
            Caption("Grown by the gap", f"If two grown parts share no cell, they really are at least {GAP:g} mm apart", "info",
                    "d2_voxels", 9.5),
            Caption("Finding room: a stencil over a map", "The new part and the parts already placed are voxel grids (4 mm cells here)",
                    "info", "fft", 0.3, "fft", 5.8),
            Caption("One FFT scores every position at once", "For every offset: how many cells the part would share with what's there",
                    "info", "fft", 6.0, "fft", 9.4),
            Caption("Zero overlap means it fits", "The packer scores these spots, lowest first, and takes the best",
                    "good", "fft", 9.6),
            Caption("Then the real meshes", "A collision engine moves parts to the exact gap and checks every pair", "good",
                    "d3_exact", 0.3),
            Caption(f"{LIMIT:g} % density limit", f"{float(F['height']):.0f} mm high: parts staggered so that no layer gets crowded",
                    "good", "f_density", 0.6, "f_density", 4.8),
            Caption("Kept low vs staggered", f"Same parts and limit: the busiest layer is {peak('keep'):.0f} % kept low, {peak('live'):.0f} % staggered",
                    "good", "f_density", 5.0),
            Caption("No density limit", f"As tight as it goes: {D0['h']:.0f} mm high, {D0['d']:.0f} % dense", "bad",
                    "f2_dense", 0.8, "f2_dense", 4.6),
            *([Caption("Dense layers highlighted", "Evaluate Density marks the crowded layers" + ("; Crosscut cuts through the densest" if CUT else ""),
                       "amber", "f2_dense", 4.8)] if DENSE_SHOWN else []),
            Caption("100 saddle chips (“Pringles”)", "Like shapes that nest, the hard case for a packer", "amber", "k_stack", 0.4),
            Caption("This is how you'd pack them by hand", "The stack split in half, laid on their sides in two rows", "info", "k_hand", 0.6),
            Caption("Mixed up in the staging area", "Every chip turned at random", "neutral", "k_scatter", 0.4),
            Caption("This is how most packers handle it", f"Simulated: chips kept as they lie, dropped in. {CB['n']} of 100 fit, {CB['h']:.0f} mm high",
                    "bad", "k_bad", 0.5, "k_undo", None),
            Caption("Bucket Builder recognizes similar shapes and how they nest", "Every chip is a unique mesh, not one part repeated",
                    "good", "k_pair", 0.4),
            Caption("The same result as packing by hand", f"{CG['n']} of 100 chips, {CG['h']:.0f} mm high, no collisions",
                    "good", "k_good", 0.6),
            Caption("Wedges nest another way", "The packer finds that one turned 180° nests against the other", "info", "w_pair", 0.6),
            Caption(f"{WED['n']} wedges, nested in pairs", "One color each way up", "amber", "w_fill", 0.6),
        ],
        panels=[
            *_item_panels(),
            Panel(panel_density, "f_density", 4.8, "f_density", None, x=20, y=120),
        ],
    )


def stills(d):
    """Clean frames for a web page: no captions."""
    EDIT = build()
    clean = dataclasses.replace(EDIT, captions=[])
    starts, _ = EDIT.layout()
    at = {c.name: (s, c.n) for c, s in zip(EDIT.clips, starts)}
    picks = {"autopacker-build-check.png": ("d_result", -15), "density-side-by-side.png": ("f_density", -15),
             "autopacker-chips-nested.png": ("k_good", -15), "autopacker-fft.png": ("fft", int(13.0 * FPS))}
    for name, (clip, k) in picks.items():
        s, n = at[clip]
        still(clean, s + (k if k >= 0 else n + k), os.path.join(d, name))
        print("wrote", name)


if __name__ == "__main__":
    EDIT = build()
    if "--still" in sys.argv:
        k = sys.argv.index("--still")
        still(EDIT, int(float(sys.argv[k + 1]) * FPS), sys.argv[k + 2])
    elif "--stills" in sys.argv:
        stills(sys.argv[sys.argv.index("--stills") + 1])
    elif "--times" in sys.argv:
        s, n = EDIT.layout()
        for c, t in zip(EDIT.clips, s):
            print(f"{t / FPS:7.1f} s  {c.name}  ({c.n / FPS:.1f} s)")
        print(f"{n / FPS:7.1f} s  total")
    else:
        render(EDIT, OUT, crf=int(os.environ.get("CRF", "25")))
