#!/usr/bin/env python3
"""Geodesy helpers: project points onto the full-resolution track.

locate(lat, lon) -> (dist_m, chain_m, side) using a local equirectangular
projection per segment and a coarse spatial grid for speed.
"""
import json, math
from collections import defaultdict

R = 6371008.8


def hav(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


class Track:
    def __init__(self, path, cell_deg=0.02):
        d = json.load(open(path))
        self.pts = [(p[0], p[1]) for p in d["trk"]]
        self.ele = [p[2] for p in d["trk"]]
        self.cum = d["cum"]
        self.cell = cell_deg
        self.grid = defaultdict(list)
        for i in range(len(self.pts) - 1):
            a, b = self.pts[i], self.pts[i + 1]
            la0, la1 = sorted((a[0], b[0])); lo0, lo1 = sorted((a[1], b[1]))
            for gy in range(int(math.floor(la0 / cell_deg)), int(math.floor(la1 / cell_deg)) + 1):
                for gx in range(int(math.floor(lo0 / cell_deg)), int(math.floor(lo1 / cell_deg)) + 1):
                    self.grid[(gy, gx)].append(i)

    def _seg_dist(self, i, lat, lon):
        a, b = self.pts[i], self.pts[i + 1]
        k = math.cos(math.radians(lat))
        ax, ay = (a[1] - lon) * k, a[0] - lat
        bx, by = (b[1] - lon) * k, b[0] - lat
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / L2))
        px, py = ax + t * dx, ay + t * dy
        dist = math.hypot(px, py) * math.pi / 180 * R
        cross = dx * (-ay) - dy * (-ax)  # >0: point is left of direction of travel
        return dist, t, cross

    def locate(self, lat, lon, max_m=6000):
        """Nearest point on track. Returns (dist_m, chain_m, side 'L'/'R')."""
        gy, gx = int(math.floor(lat / self.cell)), int(math.floor(lon / self.cell))
        ry = int(math.ceil(max_m / 111320.0 / self.cell)) + 1
        rx = int(math.ceil(max_m / (111320.0 * max(0.2, math.cos(math.radians(lat)))) / self.cell)) + 1
        best = None
        seen = set()
        for y in range(gy - ry, gy + ry + 1):
            for x in range(gx - rx, gx + rx + 1):
                for i in self.grid.get((y, x), ()):
                    if i in seen:
                        continue
                    seen.add(i)
                    d, t, cr = self._seg_dist(i, lat, lon)
                    if best is None or d < best[0]:
                        best = (d, i, t, cr)
        if best is None:
            return None
        d, i, t, cr = best
        chain = self.cum[i] + t * (self.cum[i + 1] - self.cum[i])
        return d, chain, ("L" if cr > 0 else "R")

    def point_at(self, chain_m):
        import bisect
        i = max(0, min(len(self.cum) - 2, bisect.bisect_right(self.cum, chain_m) - 1))
        seg = self.cum[i + 1] - self.cum[i]
        t = 0 if seg == 0 else (chain_m - self.cum[i]) / seg
        a, b = self.pts[i], self.pts[i + 1]
        return a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
