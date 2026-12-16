#!/usr/bin/env python3
"""Build the deliverables from WORKDIR/pois.json: CSV, GPX (waypoints) and XLSX (for the Sheet).

Usage: python3 -I build_outputs.py WORKDIR ORIGINAL_GPX OUTDIR OSM_TIMESTAMP
"""
import sys, os, re, json, csv, datetime
from collections import Counter, OrderedDict
from xml.sax.saxutils import escape

GROUP_ORDER = ["Sleep", "Groceries", "Eat & drink", "Fuel", "Water & toilets", "Shelter & rest", "Health",
               "Money & post", "Transport", "Gear & services", "Services", "Church & culture"]
FOOD_SHOP = {"Supermarket", "Convenience store", "General store", "Grocery store"}
SYM = {  # Garmin symbol names; None = omit
    "Sleep": "Lodging", "Eat & drink": "Restaurant", "Groceries": "Shopping Center", "Fuel": "Gas Station",
    "Health": "Medical Facility", "Money & post": "Bank", "Gear & services": "Shopping Center",
    "Services": "Information", "Shelter & rest": "Picnic Area", "Water & toilets": "Restroom",
}
SYM_TYPE = {"Camp site": "Campground", "Motorhome site": "Campground", "Lean-to shelter (gapahuk)": "Campground",
            "Pharmacy": "Pharmacy", "Chemist / drugstore": "Pharmacy", "Post office": "Post Office",
            "Police": "Police Station", "Drinking water": "Drinking Water", "Water tap": "Drinking Water",
            "Water point": "Drinking Water", "Bathing place": "Swimming Area", "Shower": "Shower",
            "Church": "Church", "Museum": "Museum", "Viewpoint": "Scenic Area", "Fast food": "Fast Food",
            "Bar": "Bar", "Pub": "Bar", "Convenience store": "Convenience Store", "Kiosk": "Convenience Store"}
COLS = [("km", "km from Oslo", 9), ("name", "Name", 34), ("group", "Category", 16), ("type", "Type", 24),
        ("off", "Off trail (m)", 11), ("side", "Side", 7), ("near", "Nearest place", 18),
        ("hours", "Opening hours", 34), ("phone", "Phone", 16), ("web", "Website", 30), ("notes", "Notes", 34),
        ("pilgrim", "pilegrimsleden.no page", 30), ("lat", "Lat", 10), ("lon", "Lon", 10), ("map", "Map link", 30),
        ("source", "Source", 22)]


def rows_of(P):
    for p in P:
        r = dict(p)
        r["km"] = round(p["km"], 1)
        r["off"] = int(round(p["off"]))
        r["side"] = "on trail" if p["off"] < 15 else ("left" if p["side"] == "L" else "right")
        r["lat"] = round(p["lat"], 5); r["lon"] = round(p["lon"], 5)
        r["map"] = p["osm"] or "https://www.openstreetmap.org/?mlat=%.5f&mlon=%.5f#map=17/%.5f/%.5f" % (p["lat"], p["lon"], p["lat"], p["lon"])
        r["pilgrim"] = p["pilgrim"] if p["pilgrim"].startswith("http") else ""
        yield r


def gaps(P, pred, total_km, n=3):
    ks = sorted(p["km"] for p in P if pred(p))
    pts = [0.0] + ks + [total_km]
    g = sorted(((b - a, a, b) for a, b in zip(pts, pts[1:])), reverse=True)[:n]
    return [(round(d, 1), round(a, 1), round(b, 1)) for d, a, b in g]


def nearest_name(P, km):
    c = [p for p in P if p.get("near") and abs(p["km"] - km) < 3]
    if not c:
        return ""
    return min(c, key=lambda p: abs(p["km"] - km))["near"]


if __name__ == "__main__":
    wd, orig_gpx, outdir, osm_ts = sys.argv[1:5]
    os.makedirs(outdir, exist_ok=True)
    P = json.load(open(os.path.join(wd, "pois.json")))
    track = json.load(open(os.path.join(wd, "track.json")))
    total_km = track["cum"][-1] / 1000.0
    R = list(rows_of(P))
    today = datetime.date(2026, 12, 15).isoformat()

    # ---------------- CSV
    with open(os.path.join(outdir, "gudbrandsdalsleden_poi.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["km", "name", "category", "type", "off_trail_m", "side", "nearest_place", "opening_hours", "phone",
                    "website", "notes", "pilegrimsleden_url", "lat", "lon", "map_url", "source"])
        for r in R:
            w.writerow([r[k] for k, _, _ in COLS])

    # ---------------- GPX: the user's own waypoints verbatim + new ones
    txt = open(orig_gpx, encoding="utf-8").read()
    blocks = re.findall(r"<wpt [^>]*>.*?</wpt>", txt, re.S)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<gpx xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="http://www.topografix.com/GPX/1/1" '
           'xsi:schemaLocation="http://www.topografix.com/GPX/1/1 http://www.topografix.com/GPX/1/1/gpx.xsd" '
           'version="1.1" creator="gudbrandsdalsleden-poi">',
           "  <metadata>",
           "    <name>Gudbrandsdalsleden Oslo-Trondheim: points of interest</name>",
           "    <desc>%d waypoints ordered Oslo to Trondheim. Sources: OpenStreetMap (c) OpenStreetMap contributors, ODbL, "
           "as of %s; pilegrimsleden.no waypoints from the trail GPX.</desc>" % (len(P), osm_ts),
           "    <time>%sT00:00:00Z</time>" % today,
           "  </metadata>"]
    n_orig = n_new = 0
    for p, r in zip(P, R):
        if p.get("wpt"):
            out.append("  " + blocks[p["wpt"][0]])
            n_orig += 1
            continue
        bits = [p["type"], "km %.1f" % r["km"],
                "on the trail" if r["side"] == "on trail" else "%d m %s of trail" % (r["off"], r["side"])]
        for k in ("hours", "phone", "notes"):
            if p[k]:
                bits.append(p[k])
        link = p["web"] or p["osm"]
        sym = SYM_TYPE.get(p["type"], SYM.get(p["group"]))
        if p["type"] in ("Train station", "Metro station", "Bus station", "Ferry terminal", "Taxi", "Attraction",
                         "Place of worship (sikh)", "Place of worship (buddhist)", "Place of worship (jewish)"):
            sym = None
        if p["group"] == "Church & culture" and p["type"] not in SYM_TYPE:
            sym = None
        out.append('  <wpt lat="%.5f" lon="%.5f">' % (p["lat"], p["lon"]))
        out.append("    <name>%s</name>" % escape(p["name"] or p["type"]))
        out.append("    <desc>%s</desc>" % escape("; ".join(bits)))
        if link.startswith("http"):
            out.append('    <link href="%s"><text>%s</text></link>' % (escape(link, {'"': "&quot;"}), "Website" if p["web"] else "OpenStreetMap"))
        if sym:
            out.append("    <sym>%s</sym>" % sym)
        out.append("    <type>%s</type>" % escape(p["type"]))
        out.append("  </wpt>")
        n_new += 1
    out.append("</gpx>")
    open(os.path.join(outdir, "gudbrandsdalsleden_poi.gpx"), "w", encoding="utf-8").write("\n".join(out) + "\n")

    # ---------------- stats
    cnt = Counter(p["group"] for p in P)
    food = lambda p: p["group"] == "Groceries" and p["type"] in FOOD_SHOP
    bed = lambda p: p["group"] == "Sleep" and p["type"] != "Motorhome site"
    g_food = gaps(P, food, total_km); g_bed = gaps(P, bed, total_km)
    stats = {"total": len(P), "by_group": OrderedDict((g, cnt[g]) for g in GROUP_ORDER), "gpx_original": n_orig,
             "gpx_new": n_new, "food_gaps": [(d, a, nearest_name(P, a), b, nearest_name(P, b)) for d, a, b in g_food],
             "bed_gaps": [(d, a, nearest_name(P, a), b, nearest_name(P, b)) for d, a, b in g_bed],
             "sources": Counter(p["source"] for p in P), "total_km": round(total_km, 1)}
    json.dump(stats, open(os.path.join(wd, "stats.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False))

    # ---------------- XLSX for the Sheet import
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active; ws.title = "POIs"
    ws.append([h for _, h, _ in COLS])
    for c in ws[1]:
        c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="E8EEF4"); c.alignment = Alignment(vertical="center")
    for r in R:
        vals = [r[k] for k, _, _ in COLS]
        if not vals[1]:
            vals[1] = "(%s)" % r["type"].lower()
        ws.append(vals)
    for i, (k, _, wdt) in enumerate(COLS, 1):
        ws.column_dimensions[get_column_letter(i)].width = wdt
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, str):
                c.data_type = "s"
        row[0].number_format = "0.0"; row[4].number_format = "0"
        row[12].number_format = "0.00000"; row[13].number_format = "0.00000"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(COLS)), len(R) + 1)

    ab = wb.create_sheet("About")
    A = []
    A.append(("Gudbrandsdalsleden Oslo-Trondheim: points of interest for pilgrims", None))
    A.append(("Built %s from the trail in github.com/olvemaudal/gudbrandsdalsleden (oslo_trondheim.gpx, %.1f km)." % (today, total_km), None))
    A.append(("", None))
    A.append(("Category", "POIs"))
    for g in GROUP_ORDER:
        A.append((g, cnt[g]))
    A.append(("Total", len(P)))
    A.append(("", None))
    A.append(("Longest stretches without a food shop (supermarket, convenience or general store)", None))
    for d, a, na, b, nb in stats["food_gaps"]:
        A.append(("km %.1f%s to km %.1f%s" % (a, " (" + na + ")" if na else "", b, " (" + nb + ")" if nb else ""), "%.1f km" % d))
    A.append(("Longest stretches without a listed place to sleep", None))
    for d, a, na, b, nb in stats["bed_gaps"]:
        A.append(("km %.1f%s to km %.1f%s" % (a, " (" + na + ")" if na else "", b, " (" + nb + ")" if nb else ""), "%.1f km" % d))
    A.append(("", None))
    A.append(("Sources", None))
    A.append(("OpenStreetMap, (c) OpenStreetMap contributors, ODbL. Read from Geofabrik's Postpass database, data as of %s." % osm_ts, None))
    A.append(("pilegrimsleden.no: the 552 waypoints already in the trail GPX, merged with the matching OpenStreetMap entry where there is one.", None))
    A.append(("", None))
    A.append(("What is included", None))
    A.append(("Outside the two cities: within 2 km of the trail for beds, food shops, fuel, pharmacies, banks, stations and gear shops; within 1 km for places to eat, water, toilets, shelters, doctors, post, churches and museums; within 250 m for picnic tables, fire pits and viewpoints.", None))
    A.append(("In Oslo (first 14.5 km) and Trondheim (last 7 km): beds and stations within 1.5 km, shops, fuel, pharmacies and banks within 500 m, everything else within 300 m.", None))
    A.append(("All 552 pilegrimsleden.no waypoints are kept whatever their distance (up to 3 km).", None))
    A.append(("Left out: bus stops, anything mapped as private or disused, bus shelters.", None))
    A.append(("", None))
    A.append(("How to read the columns", None))
    A.append(("km from Oslo: distance along the trail to the point nearest the place. Off trail: straight-line metres from that point, not walking distance. Side: left or right when walking towards Trondheim.", None))
    A.append(("Opening hours, phone numbers and websites are as volunteers entered them in OpenStreetMap; many are missing and some are out of date. Check before relying on a place, above all mountain lodges and anything seasonal.", None))
    A.append(("Unnamed places show their type in brackets in the Name column.", None))
    for a, b in A:
        ab.append([a, b] if b is not None else [a])
    ab.column_dimensions["A"].width = 110; ab.column_dimensions["B"].width = 12
    ab["A1"].font = Font(bold=True, size=13)
    for row in ab.iter_rows():
        row[0].alignment = Alignment(wrap_text=True, vertical="top")
        if row[0].value in ("Category", "Sources", "What is included", "How to read the columns", "Total") or str(row[0].value).startswith("Longest stretches"):
            for c in row:
                c.font = Font(bold=True)
        if isinstance(row[0].value, str):
            row[0].data_type = "s"
    wb.save(os.path.join(outdir, "gudbrandsdalsleden_poi.xlsx"))
    print("wrote", os.listdir(outdir), "gpx orig/new", n_orig, n_new)
