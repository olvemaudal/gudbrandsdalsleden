# HANDOVER_POI — how the POI list was built, how to verify it, how to extend it

Notes for an agent continuing the POI work on Gudbrandsdalsleden (Oslo → Trondheim).
Companion to `HANDOVER.md`, which covers the GPX/HTML files. Written 2026-12-16.

## 1. What exists

| File | Content |
| --- | --- |
| `gudbrandsdalsleden_poi.csv` | 2,822 POIs, one per row, ordered by km from Oslo. UTF-8, no BOM. **The single source of truth**: it holds everything, including the original data of the 552 waypoints in `oslo_trondheim.gpx`. |
| `csv_to_gpx.py` | Regenerates the POI GPX from the CSV: `python3 csv_to_gpx.py gudbrandsdalsleden_poi.csv gudbrandsdalsleden_poi.gpx`. Tested: the output is byte-identical to the GPX built by the pipeline. The 552 official waypoints come out exactly as they are in `oslo_trondheim.gpx`; the 2,270 new ones follow the same child order (`name, desc, link, sym, type`). |
| `poi_pipeline.zip` | The scripts that produced the CSV, plus the raw OpenStreetMap pull (see §3 and §8). |

The POI GPX is a derived file and need not be kept in the repo. Note that
`oslo_trondheim.html` embeds its own copy of the track and of the 552 official
POIs (`_track`, `_pois`); it does not read the CSV or any GPX at run time.

Counts by category: Sleep 306 · Groceries 308 · Eat & drink 358 · Fuel 132 ·
Water & toilets 234 · Shelter & rest 599 · Health 218 · Money & post 97 ·
Transport 110 · Gear & services 116 · Services 47 · Church & culture 297.

By source: OpenStreetMap only 2,270 · pilegrimsleden.no only 313 · both (merged) 239.

### CSV columns

| Column | Meaning |
| --- | --- |
| `km` | Distance along the trail (from Oslo) to the trail point nearest the POI, 1 decimal. |
| `name` | OSM `name`, else `brand`, else `operator`; empty for unnamed objects (1,000+ picnic tables, toilets etc.). |
| `category` | One of the 12 groups above. |
| `type` | Specific kind, e.g. `Supermarket`, `Fuel station (unmanned)`, `Pilgrim accommodation`. |
| `off_trail_m` | Straight-line metres from the trail. **Not walking distance.** |
| `side` | `left` / `right` when walking towards Trondheim; `on trail` if under 15 m. |
| `nearest_place` | Nearest OSM `place=*` node, weighted by kind (town within 4 km, village/suburb 2.5 km, hamlet 1.5 km). |
| `opening_hours` | Raw OSM `opening_hours` syntax. Present on 705 rows only. |
| `phone`, `website` | From OSM (`phone`/`contact:phone`, `website`/`contact:website`). 655 and 498 rows. |
| `notes` | Derived hints: `listed pilgrim accommodation`, `with shop`, `cuisine: …`, `fee`/`free`, `seasonal`, `also: …` (second role), `pilegrimsleden.no name: …` (when the two sources name it differently). |
| `pilegrimsleden_url` | The pilegrimsleden.no page, for the 552 official waypoints. |
| `lat`, `lon` | WGS84, 5 decimals. For areas/buildings: centroid. |
| `map_url` | OSM object URL (`…/node/123`), or a marker URL for pilegrimsleden-only rows. |
| `source` | `OpenStreetMap`, `pilegrimsleden.no`, or `OpenStreetMap + pilegrimsleden.no`. |
| `gpx_sym` | Garmin symbol name used in the GPX; empty where none fits. |
| `pilegrimsleden_name`, `_type`, `_desc`, `_lat`, `_lon` | Only for the 552 official waypoints: their original name, Norwegian type, description and coordinate strings, exactly as in `oslo_trondheim.gpx`. For merged rows these can differ from `name`, `type`, `lat`, `lon`, which then come from OpenStreetMap. |

**Stable keys** for matching rows across re-runs: the OSM object id in `map_url`
(for OSM rows) and `pilegrimsleden_url` (for official rows). Names are not unique.

## 2. Sources

1. **OpenStreetMap**, © OpenStreetMap contributors, ODbL. Read on 2026-12-15 at about
   21:45 UTC from Geofabrik's **Postpass** (`https://postpass.geofabrik.de/api/0.2/interpreter`),
   a public PostGIS mirror of OSM that is updated continuously. Table used:
   `postpass_pointpolygon` (`osm_type, osm_id, tags jsonb, geom`), so nodes and
   areas, not linear ways.
2. **pilegrimsleden.no**: only the 552 waypoints already in `oslo_trondheim.gpx`.
   The API in `HANDOVER.md` §6 was **not** called again.

Nothing else was used. Google, chain store locators, public registers etc. are
untouched (see §7).

## 3. How the list was built

Scripts are in `poi_pipeline.zip` (`scripts/`). In order:

1. `trail.py` — regex the GPX into `track.json` (15,801 points, cumulative
   haversine distance, 643.3 km) and `pilegrim_wpts.json` (552 waypoints).
2. **OSM pull** — one SQL query per half of the trail (§3.1). Result: 4,976
   distinct OSM objects, including 780 `place=*` nodes used only for `nearest_place`.
3. `process.py` — classify, filter by corridor, drop junk, de-duplicate, merge
   with the official waypoints, compute `km` / `off` / `side` / `nearest_place`.
   `geo.py` projects a point onto the full-resolution track.
4. `build_outputs.py` — write CSV, GPX (and an XLSX used for a spreadsheet import).
   The last six CSV columns (§1) were added afterwards from the GPX; `build_outputs.py`
   does not write them yet, so fold that in before the next full rebuild.

### 3.1 The OSM query

The trail is simplified (Douglas–Peucker, 300 m tolerance, 462 points), sent as
an encoded polyline, and used as a coarse spatial prefilter. Exact distances are
computed afterwards in Python against the full track, so the SQL only needs to
return a superset.

This is the tested query with the transport-specific encoding removed. The CTEs
`t` and `c` ran as shown; the final `SELECT` in this plain form was **not** run.

```sql
WITH t AS (SELECT ST_LineFromEncodedPolyline($$<encoded polyline, precision 5>$$) g),
c AS (SELECT DISTINCT ON (id) * FROM (
  SELECT id, j, q,
    CASE
    WHEN a = ANY($${fuel,pharmacy,hospital,clinic,doctors,atm,bank,bus_station,ferry_terminal}$$)
      OR s = ANY($${supermarket,convenience,general,kiosk,farm,deli,butcher,food,outdoor,sports,shoes,shoe_repair,laundry,mall,chemist,alcohol}$$)
      OR u = ANY($${hotel,motel,hostel,guest_house,chalet,apartment,camp_site,caravan_site,alpine_hut,wilderness_hut}$$)
      OR j->>'railway' = ANY($${station,halt}$$)
      OR j->>'information' = ANY($${office,visitor_centre}$$)
      OR j->>'place' = ANY($${city,town,village,hamlet,suburb,quarter}$$) THEN 1
    WHEN a = ANY($${restaurant,cafe,fast_food,pub,bar,ice_cream,shelter,drinking_water,water_point,toilets,shower,dentist,post_office,library,police,taxi,place_of_worship,bbq}$$)
      OR s = ANY($${bakery,pastry,variety_store,hardware,doityourself}$$)
      OR u = ANY($${picnic_site,museum,attraction,viewpoint}$$)
      OR l = ANY($${picnic_table,firepit,bathing_place,swimming_area}$$)
      OR j->>'man_made' = 'water_tap' OR j->>'drinking_water' = 'yes' THEN 2
    END z
  FROM (SELECT p.osm_type||p.osm_id id, p.tags j, ST_Centroid(p.geom) q,
               p.tags->>'amenity' a, p.tags->>'shop' s, p.tags->>'tourism' u, p.tags->>'leisure' l
        FROM (SELECT ST_Subdivide(ST_Segmentize(g, 0.05), 5) g FROM t) s
        JOIN postpass_pointpolygon p ON p.geom && ST_Expand(s.g, 0.047, 0.021)) v) w
  WHERE z > 0)
SELECT id, ST_Y(q) lat, ST_X(q) lon, j AS tags
FROM c, t
WHERE ST_Distance(q::geography, g::geography) <= 2320;
```

In the actual run the last filter was tighter: class 1 within 2,320 m and class 2
within 1,320 m outside the cities; 1,820 m and 620 m where latitude is below
59.966 or above 63.409. Only these 29 tag keys were returned, so nothing else
from OSM is in the files: `name, amenity, shop, tourism, railway, leisure,
man_made, place, brand, operator, opening_hours, phone, contact:phone, website,
contact:website, cuisine, shelter_type, information, access, fee, automated,
drinking_water, toilets, seasonal, email, contact:email, religion, station,
dnt:classification`.

Postpass specifics that cost time:

- Send `options[geojson]=false` to get plain JSON rows. GET and POST both work;
  the parameter is `data`. Example from its README:
  `curl -G …/interpreter --data-urlencode "data@query.sql"`.
- **Never filter with `tags ?| array[…]` in the join.** The planner then scans the
  22M-row tag index once per trail piece and the query never finishes. Filter
  with `tags->>'key' = …` as above.
- `…/api/0.2/explain?data=<SQL>` returns the plan and the queue (`quick`,
  `medium`, `slow`). Joins like this one land in `slow`, which is shared by all users.
- The data query for half the trail ran in a few seconds once written this way.

### 3.2 Classification

`process.py` holds the tables (`AMENITY`, `SHOP`, `TOURISM`, `LEISURE`): OSM
value → (category, type, class). An object with several roles (e.g. hotel with
restaurant) gets the lowest class number as its primary role; the rest go to
`notes` as `also: …`. Special cases:

- `amenity=place_of_worship` → `Church` when `religion` is christian or missing.
- `amenity=fuel` with `automated=yes` → `Fuel station (unmanned)`.
- `amenity=shelter` is labelled by `shelter_type` (`lean_to` → gapahuk).
- `railway=station|halt` → train / metro / light-rail by `station=*`.

### 3.3 Corridor (distance from the trail)

| Class | Outside the cities | Oslo (km 0–14.5) and Trondheim (km 636.5–end) |
| --- | --- | --- |
| 1: beds, food shops, fuel, pharmacy, hospital, bank/ATM, stations, gear shops, tourist info | 2,000 m | 500 m (beds and transport: 1,500 m) |
| 2: eating, water, toilets, shelters, doctors, dentist, post, library, police, churches, museums | 1,000 m | 300 m |
| 3: picnic tables, fire pits, BBQ, viewpoints | 250 m | 250 m |

All 552 official waypoints are kept regardless (the farthest is 2,984 m off).

### 3.4 Dropped

- 1,600 objects outside the corridor.
- `access=private|no` (5), bus and similar shelters (67).
- OSM-internal duplicates: same normalised name and type within 120 m (14).
- Never requested: bus stops, benches, parking, charging stations, linear features.

### 3.5 Merge with the official waypoints

One-to-one matching, best candidates first (`process.py`, section "merge"):

1. identical normalised name within 80 m (any category);
2. compatible category (`COMPAT` table) and one name contains the other, or
   ≥ 60 % token overlap, within 250 m;
3. for lodging, churches, museums, heritage: a shared distinctive word within
   80 m, or a near-identical word (edit distance 1 / same 6-letter stem) within 30 m;
4. compatible category within 40 m when the OSM object is unnamed or shares a word;
5. church to church within 25 m.

A matched pair becomes one row: OSM coordinates and details, plus the official
link. Unmatched official waypoints become rows of their own. `merge_audit.json`
in the zip lists every pair with its distance.

## 4. What was checked

- **Transfer integrity:** every one of the 2,192 data lines carried a checksum; all passed.
- **Outputs:** CSV re-parsed (2,822 rows, sorted by km); GPX well-formed, 2,822
  waypoints, child order correct, the 552 originals present verbatim.
- **Merge:** all 239 pairs listed; the 34 with differing names were read by hand.
  Two wrong ones were found and fixed by tightening the rules.
- **Spot checks:** Fokstugu km 405, Hjerkinn 429, Kongsvold 441, Ryphusan 463,
  Oppdal 490, Hamar cathedral ruins 156, Ringebu stave church 289, Nidaros 643.
- **One external check:** the 101 km without a food shop between Coop Prix Dovre
  (km 388.4) and Oppdal (km 489.8) agrees with pilegrimsleden.no's page for that shop.

**Not checked:** whether any individual place still exists, is open, or has the
stated hours. The GPX was not validated against the XSD (host unreachable); do
that first, as in `HANDOVER.md` §5.

## 5. Known gaps and quirks

- **OSM is incomplete for small businesses.** Share of official waypoints that had
  an OSM counterpart: food shops 24 of 28, transport 27 of 36, churches 36 of
  50, lodging 75 of 148, eating places 15 of 36, rest places 21 of 74. So
  expect roughly half of small lodgings and cafés that are on *neither* list to be missing.
- **13 minor OSM values were left out** to fit a URL length limit, although
  `process.py` knows them: `shop=greengrocer, seafood, health_food,
  department_store, confectionery, dry_cleaning`; `amenity=biergarten, food_court,
  bureau_de_change, marketplace, public_bath, monastery`; `leisure=sauna`.
  About 40 objects on the southern half. A new pull should include them.
- **`disused`, `fireplace`, `addr:city` were not pulled**, so the `disused=yes`
  filter and the `fireplace` note in `process.py` had no effect.
- **Lifecycle tags are not handled** (`disused:amenity=*`, `abandoned:*`,
  `opening_hours=closed`). Closed places may be present.
- **Areas use the centroid.** A large camp site or mall can be listed 100–300 m
  from its entrance.
- **Some places appear twice on purpose:** the official site lists e.g. Kongsvold
  and Ryphusan once as heritage and once as lodging; only one of them merges.
- **Odd OSM tagging passes through:** e.g. a guest house tagged `wilderness_hut`,
  Kingdom Halls as `Church`.
- **Opening hours are raw OSM strings**, on a quarter of rows, with no season logic.
  Mountain lodges (Fokstugu, Hjerkinn, Kongsvold…) are seasonal.
- `nearest_place` is a nearest-node guess, not an address or municipality.

## 6. How to verify POIs

Add columns rather than editing in place, e.g. `verified` (date), `verified_by`
(source URL), `status` (`ok`, `closed`, `moved`, `seasonal`, `unknown`), `season`.
Keep the 552 official waypoints in the GPX untouched.

Suggested order, by what hurts a walker most if wrong:

1. **Lodging on thin stretches** — Dovrefjell (km 388–490) and the three longest
   gaps without a bed: km 583–602, 441–456, 40–53. Check existence, season, phone.
   The regional pilgrim centres publish annual accommodation lists with opening
   periods (pilegrimsleden.no, "Regionale pilegrimssenter"); a 2023 Dovre–Trondheim
   list exists as PDF.
2. **Food shops** (308 rows). Longest gaps without one: Dovre–Oppdal 101 km,
   Oppdal–Berkåk 34 km, Berkåk–Fossmoan 31 km. Chain store locators give
   authoritative hours and closures (Coop, Kiwi, Rema 1000, Spar/Joker/Meny, Bunnpris, Extra).
3. **Official waypoints with no OSM match** (313 rows): they have no hours, phone
   or website. The pilegrimsleden.no page in `pilegrimsleden_url` has them.
4. **Eating places** in rural stretches; then water, toilets, shelters.
5. Oslo and Trondheim last: dense, easy to replace, low risk.

Per POI: open `map_url` (OSM shows last edit date; an object untouched for many
years is a risk flag), then the place's own website, then a second source.
A cheap bulk signal: re-run the pull and diff by OSM id — objects that vanished
or changed tags since 2026-12-15 are worth a look.

## 7. How to find more

Not tried here, so treat endpoints as unverified until tested:

- **pilegrimsleden.no API** (`HANDOVER.md` §6): about 822 POIs for the route; the
  552 in the GPX are a distance-filtered subset and may be stale.
- **OSM, wider:** the 13 values above; `natural=spring`; `amenity=bench`;
  `tourism=camp_pitch`; `highway=bus_stop` (bail-out points, thousands);
  `amenity=charging_station` (phone charging is a stretch); all tags instead of
  29 (`addr:*`, `capacity`, `wheelchair`, `internet_access`, `description`).
  **Overpass API** with `around:<m>,<lat,lon,…>` on a polyline is the usual tool;
  its public servers were down or unreachable when this was built.
- **Public registers:** Brønnøysund Enhetsregisteret (businesses by industry code
  and address, needs geocoding), Mattilsynet's "smilefjes" inspections (every
  serving place, with address), Entur (public-transport stops), Statens vegvesen
  NVDB (roadside rest areas and toilets), DNT/UT.no (cabins).
- **Tourism sites:** visitnorway.no listings, municipal and pilgrim-centre brochures.
- **Google Places and similar:** good for existence and hours, but their terms
  restrict storing results; check before writing them into these files.

New POIs should go through the same steps: project onto the track (`geo.py`),
apply the corridor in §3.3, de-duplicate against existing rows by OSM id / URL /
name-and-distance, then regenerate CSV and GPX together so they never diverge.

## 8. Re-running, and what the zip contains

- `scripts/trail.py, geo.py, process.py, build_outputs.py` — the pipeline.
- `scripts/mkdata.py, mkurl.py, simplify.py, decode.py, braille_fit.py` —
  **only needed without network access.** The build sandbox could not reach OSM
  from the shell, so results were rendered in a browser as braille-encoded bytes
  and decoded from screenshots. With normal HTTP access, ignore these.
- `work/osm_0.bin, osm_1.bin` — the raw pull (UTF-8 text: `id <TAB> lat×1e5 <TAB>
  lon×1e5 <TAB> n=value␟n=value…`, where `n` indexes the 29 keys in
  `work/data_chunks.json`). `work/merge_audit.json`, `work/pilegrim_wpts.json`.

To reproduce the delivered files from the raw pull:

```bash
python3 scripts/trail.py oslo_trondheim.gpx work/
python3 scripts/process.py work/
python3 scripts/build_outputs.py work/ oslo_trondheim.gpx out/ "2026-12-15 21:45 UTC"
```

`process.py` reads `work/osm_*.bin`. For a fresh pull, the simplest change is to
make it read a JSON list of `{osm: "N123", lat, lon, tags: {...}}` produced by the
query in §3.1; nothing downstream depends on the old format. `build_outputs.py`
needs `openpyxl` only for the XLSX part.

## 9. Licence and attribution

- OSM-derived rows are under the ODbL: keep "© OpenStreetMap contributors"
  with the data, and read the licence terms before publishing a derived database.
- Descriptions in the 552 original waypoints are pilegrimsleden.no's text.
- Be gentle with Postpass and Overpass: they are free shared services.
