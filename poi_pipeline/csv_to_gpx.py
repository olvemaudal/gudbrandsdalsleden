#!/usr/bin/env python3
"""Regenerate the POI GPX from the POI CSV (the CSV is the single source of truth).

Usage: python3 csv_to_gpx.py gudbrandsdalsleden_poi.csv gudbrandsdalsleden_poi.gpx ["OSM data timestamp"]
"""
import sys, csv
from xml.sax.saxutils import escape

def main(src, dst, osm_ts="2026-12-15 21:45 UTC", day="2026-12-15"):
    rows = list(csv.DictReader(open(src, encoding="utf-8", newline="")))
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<gpx xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="http://www.topografix.com/GPX/1/1" '
           'xsi:schemaLocation="http://www.topografix.com/GPX/1/1 http://www.topografix.com/GPX/1/1/gpx.xsd" '
           'version="1.1" creator="gudbrandsdalsleden-poi">',
           "  <metadata>",
           "    <name>Gudbrandsdalsleden Oslo-Trondheim: points of interest</name>",
           "    <desc>%d waypoints ordered Oslo to Trondheim. Sources: OpenStreetMap (c) OpenStreetMap contributors, ODbL, "
           "as of %s; pilegrimsleden.no waypoints from the trail GPX.</desc>" % (len(rows), osm_ts),
           "    <time>%sT00:00:00Z</time>" % day,
           "  </metadata>"]
    for r in rows:
        if r["pilegrimsleden_lat"]:                      # an official waypoint: reproduce it exactly
            out.append('  <wpt lat="%s" lon="%s">' % (r["pilegrimsleden_lat"], r["pilegrimsleden_lon"]))
            out.append("    <name>%s</name>" % escape(r["pilegrimsleden_name"]))
            if r["pilegrimsleden_desc"]:
                out.append("    <desc>%s</desc>" % escape(r["pilegrimsleden_desc"]))
            out.append('    <link href="%s"><text>Les mer</text></link>' % escape(r["pilegrimsleden_url"], {'"': "&quot;"}))
            if r["gpx_sym"]:
                out.append("    <sym>%s</sym>" % r["gpx_sym"])
            out.append("    <type>%s</type>" % escape(r["pilegrimsleden_type"]))
            out.append("  </wpt>")
            continue
        side = r["side"]
        bits = [r["type"], "km %.1f" % float(r["km"]),
                "on the trail" if side == "on trail" else "%s m %s of trail" % (r["off_trail_m"], side)]
        bits += [r[k] for k in ("opening_hours", "phone", "notes") if r[k]]
        link = r["website"] or r["map_url"]
        out.append('  <wpt lat="%.5f" lon="%.5f">' % (float(r["lat"]), float(r["lon"])))
        out.append("    <name>%s</name>" % escape(r["name"] or r["type"]))
        out.append("    <desc>%s</desc>" % escape("; ".join(bits)))
        if link.startswith("http"):
            out.append('    <link href="%s"><text>%s</text></link>' % (escape(link, {'"': "&quot;"}), "Website" if r["website"] else "OpenStreetMap"))
        if r["gpx_sym"]:
            out.append("    <sym>%s</sym>" % r["gpx_sym"])
        out.append("    <type>%s</type>" % escape(r["type"]))
        out.append("  </wpt>")
    out.append("</gpx>")
    open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("wrote", dst, len(rows), "waypoints")

if __name__ == "__main__":
    main(*sys.argv[1:4])
