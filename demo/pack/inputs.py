# SPDX-License-Identifier: GPL-3.0-or-later
"""The packer's input for the wedge shot: 300 copies of one wedge.

    python3 demo/pack/inputs.py <cache dir>     # run from anywhere; make.sh pack does this
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "bucket_builder"))
from pack.meshio import write_3mf  # noqa: E402
from pack.synthetic import wedge  # noqa: E402


def row(meshes, step):
    out = []
    for i, m in enumerate(meshes):
        T = np.eye(4)
        T[:3, 3] = [(i % 15) * step, (i // 15) * step, 0]
        out.append((m, T, "part-%d" % (i + 1)))
    return out


if __name__ == "__main__":
    d = sys.argv[1]
    write_3mf(os.path.join(d, "wedges_in.3mf"), row([wedge()] * 300, 80))
    print("inputs written")
