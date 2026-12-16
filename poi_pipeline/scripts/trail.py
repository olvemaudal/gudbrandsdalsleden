#!/usr/bin/env python3
"""Parse the trail GPX: track points + waypoints. Shared helpers for geodesy.

Usage: python3 -I trail.py /path/to/oslo_trondheim.gpx /path/to/outdir
"""
import sys, re, json, math, os

R_EARTH = 6371008.8


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(a))


def parse_gpx(path):
    txt = open(path, encoding="utf-8").read()
    trk = []
    for m in re.finditer(r'<trkpt lat="([-0-9.]+)" lon="([-0-9.]+)">\s*(?:<ele>([-0-9.]+)</ele>)?', txt):
        trk.append((float(m.group(1)), float(m.group(2)), float(m.group(3)) if m.group(3) else None))
    wpts = []
    for m in re.finditer(r'<wpt lat="([-0-9.]+)" lon="([-0-9.]+)">(.*?)</wpt>', txt, re.S):
        body = m.group(3)

        def g(tag):
            mm = re.search(r"<%s>(.*?)</%s>" % (tag, tag), body, re.S)
            return unescape(mm.group(1).strip()) if mm else ""

        link = re.search(r'<link href="([^"]*)"', body)
        wpts.append({
            "lat": float(m.group(1)), "lon": float(m.group(2)),
            "name": g("name"), "desc": g("desc"), "sym": g("sym"), "type": g("type"),
            "link": unescape(link.group(1)) if link else "",
        })
    return trk, wpts


def unescape(s):
    return (s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
             .replace("&apos;", "'").replace("&amp;", "&"))


def cumulative(trk):
    cum = [0.0]
    for i in range(1, len(trk)):
        cum.append(cum[-1] + haversine(trk[i - 1][0], trk[i - 1][1], trk[i][0], trk[i][1]))
    return cum


if __name__ == "__main__":
    gpx, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    trk, wpts = parse_gpx(gpx)
    cum = cumulative(trk)
    print("trackpoints:", len(trk), "waypoints:", len(wpts))
    print("length km: %.2f" % (cum[-1] / 1000))
    print("start:", trk[0], "end:", trk[-1])
    lats = [p[0] for p in trk]; lons = [p[1] for p in trk]
    print("bbox:", min(lats), min(lons), max(lats), max(lons))
    seg = [cum[i] - cum[i - 1] for i in range(1, len(cum))]
    print("max seg m: %.1f  mean seg m: %.1f" % (max(seg), sum(seg) / len(seg)))
    big = [(i, round(s)) for i, s in enumerate(seg) if s > 500]
    print("segments > 500 m:", big[:20])
    from collections import Counter
    print(Counter(w["type"] for w in wpts).most_common())
    json.dump({"trk": trk, "cum": cum}, open(os.path.join(outdir, "track.json"), "w"))
    json.dump(wpts, open(os.path.join(outdir, "pilegrim_wpts.json"), "w"), ensure_ascii=False, indent=0)
