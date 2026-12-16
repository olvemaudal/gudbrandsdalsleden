#!/usr/bin/env python3
"""Fit the braille dot grid on a calibration screenshot with known content and
report decode accuracy.  Known content: byte(r,c) = (r*131 + c*29 + (c*c*7 + r*r*3) % 256) % 256
for r in 0..63, c in 0..187.

Usage: python3 braille_fit.py image [first_visible_row]
"""
import sys, itertools
import numpy as np
from PIL import Image

NC = 188
# (col, row) -> bit ; braille dots 1,2,3,7 left column, 4,5,6,8 right column
BITS = {(0, 0): 0x01, (0, 1): 0x02, (0, 2): 0x04, (0, 3): 0x40,
        (1, 0): 0x08, (1, 1): 0x10, (1, 2): 0x20, (1, 3): 0x80}


def known(r, c):
    return (r * 131 + c * 29 + (c * c * 7 + r * r * 3) % 256) % 256


def bilinear(a, x, y):
    x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
    fx = x - x0; fy = y - y0
    x0 = np.clip(x0, 0, a.shape[1] - 2); y0 = np.clip(y0, 0, a.shape[0] - 2)
    return (a[y0, x0] * (1 - fx) * (1 - fy) + a[y0, x0 + 1] * fx * (1 - fy)
            + a[y0 + 1, x0] * (1 - fx) * fy + a[y0 + 1, x0 + 1] * fx * fy)


def sample(a, p, rows, ncols=NC):
    """Return array [len(rows), ncols, 8] of darkness samples, bit order 0..7."""
    X0, ADV, DX, Y0, PITCH, DY = p
    out = np.zeros((len(rows), ncols, 8))
    j = np.arange(ncols)
    for bi, ((c, k), bit) in enumerate(sorted(BITS.items(), key=lambda kv: kv[1])):
        xs = X0 + j * ADV + c * DX
        for ri, r in enumerate(rows):
            y = Y0 + r * PITCH + k * DY
            out[ri, :, bi] = bilinear(a, xs, np.full_like(xs, y))
    return out


def score(a, p, rows, truth):
    s = sample(a, p, rows)
    on = s[truth == 1].mean(); off = s[truth == 0].mean()
    return on - off, s


if __name__ == "__main__":
    im = Image.open(sys.argv[1]).convert("L")
    a = 255.0 - np.asarray(im).astype(float)
    r_first = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rows = list(range(r_first, 64))
    truth = np.zeros((len(rows), NC, 8), dtype=int)
    for ri, r in enumerate(rows):
        for c in range(NC):
            v = known(r, c)
            for b in range(8):
                truth[ri, c, b] = (v >> b) & 1
    sc = im.size[0] / 1920.0
    # initial guess (image px); Y0 is for row index 0 of the calibration block
    best = None
    # coarse search over X0, Y0 with nominal pitches
    for ADV in np.arange(9.40, 9.66, 0.02) * sc:
        for X0 in np.arange(36, 52, 0.5):
            p = (X0, ADV, 3.9 * sc, 0, 15 * sc, 3.57 * sc)
            # quick: only x fit using column energy -> evaluate later
            pass
    # brute-force coarse grid
    cands = []
    for Y0 in np.arange(0, 15 * sc, 0.5):
        for X0 in np.arange(36, 52, 0.5):
            p = (X0, 9.52 * sc, 3.9 * sc, Y0 - (r_first - 0) * 0, 15 * sc, 3.57 * sc)
            d, _ = score(a, p, rows[:12], truth[:12])
            cands.append((d, p))
    cands.sort(key=lambda t: -t[0])
    print("coarse best:", cands[:3])
    p = list(cands[0][1])
    # coordinate descent refinement
    steps = [0.25, 0.01, 0.1, 0.25, 0.01, 0.05]
    for it in range(6):
        for i in range(6):
            bestd, bestv = -1e9, p[i]
            for k in range(-8, 9):
                q = list(p); q[i] = p[i] + k * steps[i]
                d, _ = score(a, q, rows, truth)
                if d > bestd:
                    bestd, bestv = d, q[i]
            p[i] = bestv
        steps = [s * 0.6 for s in steps]
        print(it, ["%.4f" % v for v in p], "sep %.2f" % bestd)
    d, s = score(a, p, rows, truth)
    on = s[truth == 1]; off = s[truth == 0]
    print("on  mean %.1f min %.1f p1 %.1f" % (on.mean(), on.min(), np.percentile(on, 1)))
    print("off mean %.1f max %.1f p99 %.1f" % (off.mean(), off.max(), np.percentile(off, 99)))
    for thr in (60, 70, 80, 90, 100, 110):
        dec = (s > thr).astype(int)
        biterr = (dec != truth).sum()
        byteerr = ((dec != truth).any(axis=2)).sum()
        print("thr", thr, "bit errors", biterr, "byte errors", byteerr, "of", truth.shape[0] * NC)
    print("params (image px):", p, " in css px:", [v / sc for v in p])
