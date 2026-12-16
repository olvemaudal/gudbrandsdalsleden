#!/usr/bin/env python3
"""Decode braille-encoded data lines from browser screenshots.

Line layout (188 braille cells): seq_hi seq_lo ck_hi ck_lo + 184 data bytes
ck = (sum(data[k]*(k+1)) + seq + 4660) % 65536

Usage: python3 decode.py OUT.bin IMG [IMG...]
Prints per-image stats and the missing line numbers; writes payload when complete.
"""
import sys, os, json
import numpy as np
from PIL import Image

# grid parameters in image px for a 1920x992 viewport rendered at 1527x789
X0, ADV, DX, PITCH, DY = 39.25, 7.571375, 3.0377, 11.9296875, 2.8565
NC = 188
THR = 70.0
# bit order 0..7 -> (col, row)
POS = [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3)]
W = np.arange(1, 185)


def bilinear_rows(a, xs, y):
    x0 = np.floor(xs).astype(int); fx = xs - x0
    y0 = int(np.floor(y)); fy = y - y0
    if y0 < 0 or y0 + 1 >= a.shape[0]:
        return None
    r0 = a[y0]; r1 = a[y0 + 1]
    return (r0[x0] * (1 - fx) + r0[x0 + 1] * fx) * (1 - fy) + (r1[x0] * (1 - fx) + r1[x0 + 1] * fx) * fy


def decode_image(path):
    im = Image.open(path).convert("L")
    if im.size != (1527, 789):
        return None, "size %s" % (im.size,)
    a = 255.0 - np.asarray(im).astype(float)
    H = a.shape[0]
    j = np.arange(NC)
    xcol = [X0 + j * ADV + c * DX for c in (0, 1)]
    best = (-1, None, None)
    for y0 in np.arange(0.0, PITCH, 0.25):
        nrows = int((H - 2 - y0 - 3 * DY) // PITCH) + 1
        lines = {}
        for r in range(nrows):
            vals = np.zeros(NC, dtype=np.int64)
            ok = True
            for b, (c, k) in enumerate(POS):
                s = bilinear_rows(a, xcol[c], y0 + r * PITCH + k * DY)
                if s is None:
                    ok = False; break
                vals |= ((s > THR).astype(np.int64) << b)
            if not ok:
                continue
            seq = int(vals[0]) * 256 + int(vals[1]); ck = int(vals[2]) * 256 + int(vals[3])
            data = vals[4:]
            if (int((data * W).sum()) + seq + 1) % 65536 == ck:
                lines[seq] = bytes(int(v) for v in data)
        if len(lines) > best[0]:
            best = (len(lines), y0, lines)
    return best[2], "y0=%.2f" % best[1]


if __name__ == "__main__":
    out = sys.argv[1]
    allines = {}
    for p in sys.argv[2:]:
        lines, info = decode_image(p)
        if lines is None:
            print(os.path.basename(p)[-22:], "skipped", info); continue
        ks = sorted(lines)
        print(os.path.basename(p)[-22:], info, "lines", len(ks), ("%d..%d" % (ks[0], ks[-1])) if ks else "-")
        for k, v in lines.items():
            if k in allines and allines[k] != v:
                print("  CONFLICT at line", k)
            allines[k] = v
    if 0 not in allines:
        print("line 0 not seen yet; have", len(allines), "lines, min", min(allines) if allines else None)
        sys.exit(1)
    total = int(allines[0][:8].decode("ascii"))
    n = (total + 8 + 183) // 184
    missing = [i for i in range(n) if i not in allines]
    print("payload bytes", total, "lines needed", n, "have", len([i for i in range(n) if i in allines]), "missing", missing[:40], "..." if len(missing) > 40 else "")
    if not missing:
        stream = b"".join(allines[i] for i in range(n))
        payload = stream[8:8 + total]
        open(out, "wb").write(payload)
        txt = payload.decode("utf-8").rstrip(" ")
        rows = txt.split("\n")
        print("rows", len(rows), "header:", [r for r in rows if r.startswith("POINT(")])
