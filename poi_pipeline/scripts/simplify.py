#!/usr/bin/env python3
"""Simplify the track (Douglas-Peucker in a local metric projection) and emit
Google encoded polylines (precision 5), whole and split into chunks.

Usage: python3 simplify.py /work/track.json TOL_M NCHUNKS OUTPREFIX
"""
import sys, json, math, hashlib

sys.setrecursionlimit(100000)


def enc_val(v):
    v = ~(v << 1) if v < 0 else (v << 1)
    out = []
    while v >= 0x20:
        out.append(chr((0x20 | (v & 0x1F)) + 63))
        v >>= 5
    out.append(chr(v + 63))
    return "".join(out)


def encode_polyline(pts, prec=5):
    f = 10 ** prec
    out = []
    plat = plon = 0
    for lat, lon in pts:
        ilat, ilon = int(round(lat * f)), int(round(lon * f))
        out.append(enc_val(ilat - plat))
        out.append(enc_val(ilon - plon))
        plat, plon = ilat, ilon
    return "".join(out)


def decode_polyline(s, prec=5):
    f = 10 ** prec
    pts = []
    i = lat = lon = 0
    while i < len(s):
        for k in range(2):
            shift = res = 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                res |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            d = ~(res >> 1) if res & 1 else (res >> 1)
            if k == 0:
                lat += d
            else:
                lon += d
        pts.append((lat / f, lon / f))
    return pts


def to_xy(lat, lon, lat0):
    return (math.radians(lon) * 6371008.8 * math.cos(math.radians(lat0)), math.radians(lat) * 6371008.8)


def dp(pts_xy, tol):
    n = len(pts_xy)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        ax, ay = pts_xy[a]
        bx, by = pts_xy[b]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        md, mi = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts_xy[i]
            if L2 == 0:
                d = math.hypot(px - ax, py - ay)
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
                d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d > md:
                md, mi = d, i
        if md > tol:
            keep[mi] = True
            stack.append((a, mi))
            stack.append((mi, b))
    return [i for i in range(n) if keep[i]]


if __name__ == "__main__":
    track = json.load(open(sys.argv[1]))
    tol = float(sys.argv[2])
    nchunks = int(sys.argv[3])
    outprefix = sys.argv[4]
    trk = track["trk"]
    # DP with a locally-correct projection: do it in pieces of similar latitude
    idx = [0]
    step = 400
    for a in range(0, len(trk) - 1, step):
        b = min(a + step, len(trk) - 1)
        lat0 = trk[(a + b) // 2][0]
        xy = [to_xy(p[0], p[1], lat0) for p in trk[a:b + 1]]
        k = dp(xy, tol)
        idx.extend(a + i for i in k[1:])
    pts = [(trk[i][0], trk[i][1]) for i in idx]
    full = encode_polyline(pts)
    assert all(abs(a[0] - b[0]) < 1e-5 and abs(a[1] - b[1]) < 1e-5 for a, b in zip(pts, decode_polyline(full)))
    print("tol", tol, "points", len(pts), "polyline chars", len(full))
    special = sum(full.count(c) for c in "\\`^{}|[]?")
    print("special chars needing escape (rough):", special, " backslashes:", full.count("\\"))
    # chunk with 1-point overlap
    per = math.ceil((len(pts) - 1) / nchunks)
    chunks = []
    for c in range(nchunks):
        a = c * per
        b = min(a + per, len(pts) - 1)
        if a >= len(pts) - 1:
            break
        cp = pts[a:b + 1]
        s = encode_polyline(cp)
        chunks.append({"i": c, "npts": len(cp), "poly": s, "md5": hashlib.md5(s.encode()).hexdigest(),
                       "first": cp[0], "last": cp[-1]})
    json.dump({"tol": tol, "pts": pts, "full": full, "chunks": chunks}, open(outprefix + ".json", "w"))
    for ch in chunks:
        print(ch["i"], ch["npts"], len(ch["poly"]), ch["md5"])
