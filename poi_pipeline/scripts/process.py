#!/usr/bin/env python3
"""Turn decoded Postpass payloads + pilegrimsleden.no waypoints into the final POI table.

Usage: python3 process.py WORKDIR
Reads  WORKDIR/track.json, pilegrim_wpts.json, data_chunks.json, osm_*.bin
Writes WORKDIR/pois.json (list of dicts, ordered by km)
"""
import sys, os, re, json, glob, math, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geo import Track, hav

URBAN_KM = (14.5, 636.5)          # before / after these chainages the city rules apply

# category -> (group, label, class)   class 1 = essentials (wide corridor), 2 = nice-to-have (narrow)
AMENITY = {
    "fuel": ("Fuel", "Fuel station", 1), "pharmacy": ("Health", "Pharmacy", 1), "hospital": ("Health", "Hospital", 1),
    "clinic": ("Health", "Clinic", 2), "doctors": ("Health", "Doctor", 2), "dentist": ("Health", "Dentist", 2),
    "atm": ("Money & post", "ATM", 1), "bank": ("Money & post", "Bank", 1),
    "bureau_de_change": ("Money & post", "Currency exchange", 2), "post_office": ("Money & post", "Post office", 2),
    "bus_station": ("Transport", "Bus station", 1), "ferry_terminal": ("Transport", "Ferry terminal", 1),
    "taxi": ("Transport", "Taxi", 2),
    "restaurant": ("Eat & drink", "Restaurant", 2), "cafe": ("Eat & drink", "Café", 2),
    "fast_food": ("Eat & drink", "Fast food", 2), "pub": ("Eat & drink", "Pub", 2), "bar": ("Eat & drink", "Bar", 2),
    "biergarten": ("Eat & drink", "Beer garden", 2), "food_court": ("Eat & drink", "Food court", 2),
    "ice_cream": ("Eat & drink", "Ice cream", 2),
    "shelter": ("Shelter & rest", "Shelter", 2), "bbq": ("Shelter & rest", "Barbecue / fire place", 3),
    "drinking_water": ("Water & toilets", "Drinking water", 2), "water_point": ("Water & toilets", "Water point", 2),
    "toilets": ("Water & toilets", "Toilets", 2), "shower": ("Water & toilets", "Shower", 2),
    "public_bath": ("Water & toilets", "Public bath", 2),
    "library": ("Services", "Library", 2), "police": ("Services", "Police", 2),
    "marketplace": ("Groceries", "Marketplace", 2),
    "place_of_worship": ("Church & culture", "Place of worship", 2), "monastery": ("Church & culture", "Monastery", 2),
}
SHOP = {
    "supermarket": ("Groceries", "Supermarket", 1), "convenience": ("Groceries", "Convenience store", 1),
    "general": ("Groceries", "General store", 1), "kiosk": ("Groceries", "Kiosk", 1),
    "greengrocer": ("Groceries", "Greengrocer", 1), "farm": ("Groceries", "Farm shop", 1),
    "deli": ("Groceries", "Delicatessen", 1), "butcher": ("Groceries", "Butcher", 1),
    "seafood": ("Groceries", "Fish shop", 1), "health_food": ("Groceries", "Health food", 1),
    "food": ("Groceries", "Food shop", 1), "alcohol": ("Groceries", "Wine & spirits (Vinmonopolet)", 1),
    "bakery": ("Eat & drink", "Bakery", 2), "pastry": ("Eat & drink", "Pastry shop", 2),
    "confectionery": ("Eat & drink", "Confectionery", 2),
    "outdoor": ("Gear & services", "Outdoor shop", 1), "sports": ("Gear & services", "Sports shop", 1),
    "shoes": ("Gear & services", "Shoe shop", 1), "shoe_repair": ("Gear & services", "Shoe repair", 1),
    "laundry": ("Gear & services", "Laundry", 1), "dry_cleaning": ("Gear & services", "Dry cleaning", 2),
    "mall": ("Gear & services", "Shopping centre", 1), "department_store": ("Gear & services", "Department store", 1),
    "chemist": ("Health", "Chemist / drugstore", 1), "variety_store": ("Gear & services", "Variety store", 2),
    "hardware": ("Gear & services", "Hardware store", 2), "doityourself": ("Gear & services", "DIY store", 2),
}
TOURISM = {
    "hotel": ("Sleep", "Hotel", 1), "motel": ("Sleep", "Motel", 1), "hostel": ("Sleep", "Hostel", 1),
    "guest_house": ("Sleep", "Guest house / B&B", 1), "chalet": ("Sleep", "Cabin for rent", 1),
    "apartment": ("Sleep", "Holiday apartment", 1), "camp_site": ("Sleep", "Camp site", 1),
    "caravan_site": ("Sleep", "Motorhome site", 1), "alpine_hut": ("Sleep", "Mountain hut", 1),
    "wilderness_hut": ("Sleep", "Wilderness hut", 1),
    "picnic_site": ("Shelter & rest", "Picnic site", 2), "museum": ("Church & culture", "Museum", 2),
    "attraction": ("Church & culture", "Attraction", 2), "viewpoint": ("Church & culture", "Viewpoint", 3),
}
LEISURE = {
    "picnic_table": ("Shelter & rest", "Picnic table", 3), "firepit": ("Shelter & rest", "Fire pit", 3),
    "bathing_place": ("Water & toilets", "Bathing place", 2), "swimming_area": ("Water & toilets", "Bathing place", 2),
    "sauna": ("Water & toilets", "Sauna", 2),
}
RADIUS = {False: {1: 2000.0, 2: 1000.0, 3: 250.0}, True: {1: 500.0, 2: 300.0, 3: 250.0}}   # urban? -> class -> metres
URBAN_WIDE = {"Sleep": 1500.0, "Transport": 1500.0}   # in the two cities, beds and stations keep a wide corridor
BAD_SHELTER = {"public_transport", "shopping_cart", "bicycle_parking", "smoking_shelter", "field_shelter", "sun_shelter"}

PILEGRIM = {   # pilegrimsleden.no type -> (group, label)
    "Overnatting": ("Sleep", "Pilgrim accommodation"), "Kulturminne": ("Church & culture", "Heritage site"),
    "Rasteplass": ("Shelter & rest", "Rest place"), "Kirke": ("Church & culture", "Church"),
    "Transport": ("Transport", "Transport"), "Spisested": ("Eat & drink", "Place to eat"),
    "Matbutikk": ("Groceries", "Grocery store"), "Gapahuk": ("Shelter & rest", "Lean-to shelter (gapahuk)"),
    "Museum": ("Church & culture", "Museum"), "Turistinformasjon": ("Services", "Tourist information"),
    "Sted": ("Church & culture", "Place"), "Naturområde": ("Church & culture", "Nature area"),
    "Handel og service": ("Gear & services", "Shop / service"), "Pilegrimssenter": ("Services", "Pilgrim centre"),
    "Aktivitet": ("Church & culture", "Activity"), "Skulptur eller kunst": ("Church & culture", "Art"),
    "Båt": ("Transport", "Boat"), "Nøkkelsted": ("Church & culture", "Key site"),
}


COMPAT = {
    "Overnatting": ("Sleep",), "Spisested": ("Eat & drink",), "Matbutikk": ("Groceries",),
    "Kirke": ("Church & culture",), "Transport": ("Transport",), "Båt": ("Transport",),
    "Museum": ("Church & culture",), "Gapahuk": ("Shelter & rest",),
    "Rasteplass": ("Shelter & rest", "Water & toilets"), "Turistinformasjon": ("Services", "Water & toilets"),
    "Handel og service": ("Gear & services", "Money & post", "Health", "Groceries"),
    "Pilegrimssenter": ("Services",),
    "Kulturminne": ("Church & culture",), "Sted": (), "Naturområde": ("Church & culture",),
    "Aktivitet": ("Church & culture",), "Skulptur eller kunst": ("Church & culture",), "Nøkkelsted": ("Church & culture",),
}


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("ø", "o").replace("æ", "ae").replace("å", "a")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def parse_payload(path, keys):
    txt = open(path, "rb").read().decode("utf-8").rstrip(" ")
    rows, hdr = [], None
    cur = None
    for line in txt.split("\n"):
        m = re.match(r"^([NWR])(\d+)\t(-?\d+)\t(-?\d+)\t(.*)$", line, re.S)
        if m:
            tags = {}
            for kv in m.group(5).split("\x1f"):
                o, _, v = kv.partition("=")
                if o.isdigit() and 1 <= int(o) <= len(keys):
                    tags[keys[int(o) - 1]] = v
            cur = {"osm": m.group(1) + m.group(2), "lat": int(m.group(3)) / 1e5, "lon": int(m.group(4)) / 1e5, "tags": tags}
            rows.append(cur)
        elif line.startswith("POINT("):
            hdr = line
        elif cur is not None and line.strip():
            # continuation of a value that contained a newline
            last = list(cur["tags"])[-1] if cur["tags"] else None
            if last:
                cur["tags"][last] += " " + line
    return rows, hdr


def classify(t):
    """Return list of (group, label, class) for every matching role, most important first."""
    out = []
    a, s, u, l = t.get("amenity"), t.get("shop"), t.get("tourism"), t.get("leisure")
    if u in TOURISM: out.append(TOURISM[u])
    if a in AMENITY: out.append(AMENITY[a])
    if s in SHOP: out.append(SHOP[s])
    if l in LEISURE: out.append(LEISURE[l])
    if t.get("railway") in ("station", "halt"):
        st = t.get("station")
        out.append(("Transport", {"subway": "Metro station", "light_rail": "Light-rail station"}.get(st, "Train station"), 1))
    if t.get("information") in ("office", "visitor_centre"):
        out.append(("Services", "Tourist information", 1))
    if t.get("man_made") == "water_tap":
        out.append(("Water & toilets", "Water tap", 2))
    if not out and t.get("drinking_water") == "yes":
        out.append(("Water & toilets", "Drinking water", 2))
    out.sort(key=lambda x: x[2])
    return out



def clean_phone(p):
    p = (p or "").split(";")[0].strip()
    return re.sub(r"\s+", " ", p)


def clean_web(w):
    w = (w or "").split(";")[0].strip()
    if w and not re.match(r"^https?://", w):
        w = "https://" + w
    return w


def build(wd):
    T = Track(os.path.join(wd, "track.json"))
    meta = json.load(open(os.path.join(wd, "data_chunks.json")))
    keys = meta["keys"]
    raw = {}
    for f in sorted(glob.glob(os.path.join(wd, "osm_*.bin"))):
        rows, hdr = parse_payload(f, keys)
        print(os.path.basename(f), "rows", len(rows), "header", hdr)
        for r in rows:
            raw[r["osm"]] = r
    print("unique OSM objects:", len(raw))

    places, pois, dropped = [], [], {}
    for r in raw.values():
        t = r["tags"]
        loc = T.locate(r["lat"], r["lon"], max_m=6000)
        if loc is None:
            dropped["far"] = dropped.get("far", 0) + 1
            continue
        dist, chain, side = loc
        if t.get("place") in ("city", "town", "village", "hamlet", "suburb", "quarter") and t.get("name"):
            places.append({"name": t["name"], "kind": t["place"], "lat": r["lat"], "lon": r["lon"]})
        roles = classify(t)
        if not roles:
            continue
        urban = chain < URBAN_KM[0] * 1000 or chain > URBAN_KM[1] * 1000
        cls = roles[0][2]
        lim = RADIUS[urban][cls]
        if urban and cls == 1:
            lim = URBAN_WIDE.get(roles[0][0], lim)
        if dist > lim:
            dropped["outside corridor"] = dropped.get("outside corridor", 0) + 1
            continue
        if t.get("access") in ("private", "no") or t.get("disused") == "yes":
            dropped["private/disused"] = dropped.get("private/disused", 0) + 1
            continue
        if t.get("amenity") == "shelter" and t.get("shelter_type") in BAD_SHELTER:
            dropped["bus shelter"] = dropped.get("bus shelter", 0) + 1
            continue
        group, label, _ = roles[0]
        notes = []
        if t.get("amenity") == "place_of_worship":
            rel = t.get("religion", "")
            label = "Church" if rel in ("christian", "") else "Place of worship (%s)" % rel
        if t.get("amenity") == "fuel":
            if t.get("automated") == "yes":
                label = "Fuel station (unmanned)"
            if t.get("shop") in ("convenience", "kiosk", "yes"):
                notes.append("with shop")
        if t.get("amenity") == "shelter" and t.get("shelter_type"):
            st = t["shelter_type"]
            label = {"lean_to": "Lean-to shelter (gapahuk)", "basic_hut": "Basic hut", "picnic_shelter": "Picnic shelter",
                     "weather_shelter": "Weather shelter", "rock_shelter": "Rock shelter", "gazebo": "Gazebo / pavilion"}.get(st, "Shelter (%s)" % st)
        if t.get("tourism") in ("alpine_hut", "wilderness_hut") and t.get("dnt:classification"):
            notes.append("DNT " + t["dnt:classification"].replace("_", " "))
        for extra in roles[1:]:
            if extra[1] != label:
                notes.append("also: " + extra[1].lower())
        if t.get("cuisine"):
            notes.append("cuisine: " + t["cuisine"].replace(";", ", ").replace("_", " "))
        if t.get("fee") in ("yes", "no"):
            notes.append("fee" if t["fee"] == "yes" else "free")
        if t.get("access") in ("customers", "permissive"):
            notes.append("access: " + t["access"])
        if t.get("seasonal") and t["seasonal"] != "no":
            notes.append("seasonal" if t["seasonal"] == "yes" else "season: " + t["seasonal"])
        if t.get("drinking_water") == "yes" and group != "Water & toilets":
            notes.append("drinking water")
        if t.get("toilets") == "yes" and label != "Toilets":
            notes.append("toilets")
        if t.get("fireplace") == "yes":
            notes.append("fireplace")
        name = t.get("name") or t.get("brand") or t.get("operator") or ""
        if t.get("name") and t.get("brand") and norm(t["brand"]) not in norm(t["name"]) and group in ("Fuel", "Groceries"):
            name = "%s (%s)" % (t["name"], t["brand"])
        ot, oid = r["osm"][0], r["osm"][1:]
        pois.append({
            "km": chain / 1000.0, "name": name, "group": group, "type": label, "off": dist, "side": side,
            "hours": t.get("opening_hours", ""), "phone": clean_phone(t.get("phone") or t.get("contact:phone")),
            "web": clean_web(t.get("website") or t.get("contact:website")),
            "email": t.get("email") or t.get("contact:email") or "",
            "notes": "; ".join(notes), "lat": r["lat"], "lon": r["lon"], "source": "OpenStreetMap",
            "osm": "https://www.openstreetmap.org/%s/%s" % ({"N": "node", "W": "way", "R": "relation"}[ot], oid),
            "pilgrim": "", "desc": "", "city": t.get("addr:city", ""), "urban": urban,
        })
    # drop OSM-internal duplicates: same name and type within 120 m (node + building outline etc.)
    pois.sort(key=lambda p: -(len(p["hours"]) + len(p["phone"]) + len(p["web"]) + len(p["notes"])))
    seen, uniq = {}, []
    for p in pois:
        key = (norm(p["name"]), p["type"])
        if p["name"] and any(hav(p["lat"], p["lon"], q["lat"], q["lon"]) < 120 for q in seen.get(key, ())):
            dropped["duplicate"] = dropped.get("duplicate", 0) + 1
            continue
        seen.setdefault(key, []).append(p)
        uniq.append(p)
    pois = uniq
    print("OSM POIs kept:", len(pois), "dropped:", dropped, "places:", len(places))

    # ---- merge the official pilegrimsleden.no waypoints
    W = json.load(open(os.path.join(wd, "pilegrim_wpts.json")))
    # spatial index of OSM pois
    grid = {}
    for i, p in enumerate(pois):
        grid.setdefault((int(p["lat"] * 200), int(p["lon"] * 100)), []).append(i)
    merged = added = 0
    audit = []
    GENERIC = {"kirke", "kyrkje", "kapell", "gard", "gaard", "camping", "hotel", "hotell", "stasjon", "station",
               "pilegrimsherberge", "herberge", "gjestehus", "rasteplass", "cafe", "kafe", "restaurant", "museum",
               "pilegrim", "pilegrimssenter", "sentrum", "senter", "overnatting", "gjestegard"}

    def lev1(x, y):
        if abs(len(x) - len(y)) > 1:
            return False
        if len(x) > len(y):
            x, y = y, x
        i = 0
        while i < len(x) and x[i] == y[i]:
            i += 1
        return x[i:] == y[i + 1:] if len(x) < len(y) else x[i + 1:] == y[i + 1:]

    def type_ok(w, p):
        if p["group"] not in COMPAT.get(w["type"], ()):
            return False
        if w["type"] == "Kirke":
            return p["type"].startswith(("Church", "Place of worship"))
        if w["type"] == "Museum":
            return p["type"] in ("Museum", "Attraction")
        return True

    cands = []
    for wi, w in enumerate(W):
        nw = norm(w["name"]); tw = set(nw.split())
        ky, kx = int(w["lat"] * 200), int(w["lon"] * 100)
        for y in (ky - 1, ky, ky + 1):
            for x in (kx - 1, kx, kx + 1):
                for i in grid.get((y, x), ()):
                    p = pois[i]
                    d = hav(w["lat"], w["lon"], p["lat"], p["lon"])
                    if d > 250:
                        continue
                    npn = norm(p["name"]); tp = set(npn.split())
                    common = tw & tp
                    sim = len(common) / max(1, min(len(tw), len(tp)))
                    contained = bool(npn) and len(min(npn, nw, key=len)) >= 5 and (npn in nw or nw in npn)
                    strong = bool(npn) and (contained or (sim >= 0.6 and any(len(c) > 3 for c in common)))
                    compat = type_ok(w, p)
                    same = bool(npn) and npn == nw
                    dw = [t for t in tw if len(t) >= 5 and t not in GENERIC]
                    dp_ = [t for t in tp if len(t) >= 5 and t not in GENERIC]
                    exact_tok = any(t in dp_ for t in dw)
                    fuzzy_tok = any((a[:6] == b[:6] and len(a) >= 6 and len(b) >= 6) or (len(a) >= 7 and lev1(a, b))
                                    for a in dw for b in dp_)
                    tokrule = w["type"] in ("Overnatting", "Kirke", "Museum", "Kulturminne")
                    rank = None
                    if same and d <= 80:
                        rank = 0
                    elif compat and strong:
                        rank = 1
                    elif compat and tokrule and d <= 80 and exact_tok:
                        rank = 2
                    elif compat and tokrule and d <= 30 and fuzzy_tok:
                        rank = 3
                    elif compat and d <= 40 and (not npn or sim > 0):
                        rank = 4
                    elif compat and w["type"] == "Kirke" and d <= 25:
                        rank = 5
                    if rank is not None:
                        cands.append((rank, d, wi, i))
    cands.sort()
    used_w, used_p = {}, set()
    for rank, d, wi, i in cands:
        if wi in used_w or i in used_p:
            continue
        used_w[wi] = i; used_p.add(i)
    for wi, w in enumerate(W):
        g, lab = PILEGRIM.get(w["type"], ("Church & culture", w["type"]))
        if wi in used_w:
            p = pois[used_w[wi]]
            merged += 1
            audit.append((w["type"], w["name"], p["name"], p["type"], round(hav(w["lat"], w["lon"], p["lat"], p["lon"]))))
            p["pilgrim"] = w["link"] or "yes"
            p["wpt"] = [wi]
            p["source"] = "OpenStreetMap + pilegrimsleden.no"
            if w["type"] == "Overnatting" and p["group"] == "Sleep":
                p["notes"] = ("listed pilgrim accommodation; " + p["notes"]).rstrip("; ")
            if not p["name"]:
                p["name"] = w["name"]
            elif norm(p["name"]) != norm(w["name"]):
                p["notes"] = (p["notes"] + "; " if p["notes"] else "") + "pilegrimsleden.no name: " + w["name"]
            continue
        loc = T.locate(w["lat"], w["lon"], max_m=8000)
        dist, chain, side = loc
        pois.append({"km": chain / 1000.0, "name": w["name"], "group": g, "type": lab, "off": dist, "side": side,
                     "hours": "", "phone": "", "web": "", "email": "", "notes": "", "lat": w["lat"], "lon": w["lon"],
                     "source": "pilegrimsleden.no", "osm": "", "pilgrim": w["link"] or "yes", "desc": w["desc"],
                     "city": "", "wpt": [wi], "wtype": w["type"],
                     "urban": chain < URBAN_KM[0] * 1000 or chain > URBAN_KM[1] * 1000})
        added += 1
    print("pilegrimsleden.no waypoints: merged into OSM rows", merged, "added as own rows", added)
    json.dump(audit, open(os.path.join(wd, "merge_audit.json"), "w"), ensure_ascii=False)

    # ---- nearest named place
    pg = {}
    for i, pl in enumerate(places):
        pg.setdefault((int(pl["lat"] * 20), int(pl["lon"] * 10)), []).append(i)
    rank = {"city": 0, "town": 0, "suburb": 1, "quarter": 1, "village": 1, "hamlet": 2}
    for p in pois:
        best = None
        ky, kx = int(p["lat"] * 20), int(p["lon"] * 10)
        for y in (ky - 1, ky, ky + 1):
            for x in (kx - 1, kx, kx + 1):
                for i in pg.get((y, x), ()):
                    pl = places[i]
                    d = hav(p["lat"], p["lon"], pl["lat"], pl["lon"])
                    lim = {0: 4000, 1: 2500, 2: 1500}[rank[pl["kind"]]]
                    if d <= lim:
                        sc = d / lim
                        if best is None or sc < best[0]:
                            best = (sc, pl["name"])
        p["near"] = best[1] if best else (p["city"].title() if p["city"] else "")
    pois.sort(key=lambda p: (round(p["km"], 1), p["off"]))
    json.dump(pois, open(os.path.join(wd, "pois.json"), "w"), ensure_ascii=False)
    json.dump(places, open(os.path.join(wd, "places.json"), "w"), ensure_ascii=False)
    from collections import Counter
    print(len(pois), "POIs total")
    for k, v in Counter(p["group"] for p in pois).most_common():
        print("  %-18s %d" % (k, v))
    return pois


if __name__ == "__main__":
    build(sys.argv[1])
