# SPDX-License-Identifier: GPL-3.0-or-later
"""Bucket Builder reel 1 (the build check): the edit -> out/check.mp4.

    demo/check/make.sh edit
    python3 demo/check/edit.py --still 12.5 /tmp/x.png
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lib"))
from compose import Caption, Edit, Frames, Still, FPS, hero_card, render, still  # noqa: E402
from PIL import Image  # noqa: E402

FR = os.path.join(ROOT, "cache", "check", "frames")
OUT = os.path.join(ROOT, "out", "check.mp4")
DATE = "December 2026"
T = 1.4                 # shots.py's STRETCH: caption times below are in unstretched seconds


def seg(name, **kw):
    return Frames(os.path.join(FR, name), **kw)


def card():
    """The first and the last frame of the video (PowerPoint shows one of them as its poster)."""
    im = Image.open(os.path.join(FR, "z_hero", "0000.png")).convert("RGB")
    return hero_card(im.crop((0, 100, 1692, 1052)), "Bucket Builder",
                     ["The live build check: collisions,", "clearance, build volume and density"],
                     "Calvin Young", [f"Made with Claude  ·  {DATE}"],
                     accent="info")


def cap(title, sub, accent, start, t0, **kw):
    return Caption(title, sub, accent, start, t0 * T, **kw)


EDIT = Edit(
    caption_x=20,
    clips=[
        Still(card, 3.0, name="title"),
        seg("a_intro", hold=0.6, fade_in=0.6),
        seg("a_old", hold=0.6),
        seg("a_new"),
        seg("b_volume"),
        seg("c_outside"),
        seg("d_collisions_on"),
        seg("e_collision"),
        seg("f_clearance"),
        seg("g_wallgap"),
        seg("h_problems"),
        seg("i_ignore"),
        seg("k_density"),
        seg("j_fix", hold=1.4),
        Still(card, 3.5, fade_in=1.0, name="end"),
    ],
    captions=[
        Caption("Manually packing a bucket", "Blender does not provide any tools out of the box", "neutral",
                "a_intro", 0.3),
        Caption("Old Workflow", "Export STLs and check for packing mistakes in Magics/Netfabb", "amber", "a_old", 0.0),
        Caption("New Workflow", "Visualize and validate the bucket directly in Blender", "info", "a_new", 0.0),
        cap("Monitor Build Volume", "Highlight parts that are not fully in bounds", "magenta", "b_volume", 0.6,
            end="c_outside"),
        cap("Detect Collisions", "Red inside the other part, orange within the clearance, live while you drag",
            "bad", "d_collisions_on", 0.4, end="e_collision"),
        cap("Clearance", "Closer than 3 mm: amber, with the gap measured", "amber", "f_clearance", 1.4),
        cap("Wall gap", "Too close to a side wall of the build volume", "amber", "g_wallgap", 1.2),
        cap("Every problem listed, worst first", "Next frames each one in turn", "info", "h_problems", 0.6),
        cap("Ignore what's meant to be", "The verdict counts what's left: 1 problem ignored", "neutral",
            "i_ignore", 0.8),
        # (k_density in real seconds: the popup opens at 2.0, the gear turns over from 5.6 to 8.7)
        Caption("Evaluate Density", "Highlight layers with high density, and sharp drop-offs in density", "amber",
                "k_density", 0.3, t1=8.6),
        Caption("One gear turned over", "Rotated 180\u00b0 about Y: the densest layer drops from 24 % to 18 %",
                "good", "k_density", 8.9),
        cap("Build OK", "A green checkmark indicates that all problems are resolved (or ignored)", "good",
            "j_fix", 1.6),
    ],
)

if __name__ == "__main__":
    if "--still" in sys.argv:
        k = sys.argv.index("--still")
        still(EDIT, int(float(sys.argv[k + 1]) * FPS), sys.argv[k + 2])
    else:
        render(EDIT, OUT, crf=int(os.environ.get("CRF", "20")))
