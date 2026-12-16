#!/usr/bin/env python3
"""Generate the Postpass data-pull URLs (one per trail chunk).

Usage: python3 mkdata.py /work/track.json TOL NCHUNKS OUTDIR
Each URL returns one JSON page: filler row + braille-encoded lines
(188 chars: 2 seq + 2 checksum + 184 data bytes).
"""
import sys, json, math, re, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from simplify import dp, to_xy, encode_polyline
from mkurl import enc

KEYS = ("name,amenity,shop,tourism,railway,leisure,man_made,place,brand,operator,opening_hours,phone,contact:phone,"
        "website,contact:website,cuisine,shelter_type,information,access,fee,automated,drinking_water,toilets,seasonal,"
        "email,contact:email,religion,station,dnt:classification")

A_AMEN = "fuel,pharmacy,hospital,clinic,doctors,atm,bank,bus_station,ferry_terminal"
A_SHOP = ("supermarket,convenience,general,kiosk,farm,deli,butcher,food,outdoor,sports,"
          "shoes,shoe_repair,laundry,mall,chemist,alcohol")
A_TOUR = "hotel,motel,hostel,guest_house,chalet,apartment,camp_site,caravan_site,alpine_hut,wilderness_hut"
P_PLACE = "city,town,village,hamlet,suburb,quarter"
B_AMEN = ("restaurant,cafe,fast_food,pub,bar,ice_cream,shelter,drinking_water,water_point,toilets,"
          "shower,dentist,post_office,library,police,taxi,place_of_worship,bbq")
B_SHOP = "bakery,pastry,variety_store,hardware,doityourself"
B_TOUR = "picnic_site,museum,attraction,viewpoint"
B_LEIS = "picnic_table,firepit,bathing_place,swimming_area"

SQL = """
WITH t AS (SELECT ST_LineFromEncodedPolyline($${POLY}$$) g),
c AS (SELECT DISTINCT ON (id) * FROM (SELECT id,j,q,
 CASE WHEN a=ANY($${{{A_AMEN}}}$$) OR s=ANY($${{{A_SHOP}}}$$) OR u=ANY($${{{A_TOUR}}}$$) OR j->>$$railway$$=ANY($${{station,halt}}$$) OR j->>$$information$$=ANY($${{office,visitor_centre}}$$) OR j->>$$place$$=ANY($${{{P_PLACE}}}$$) THEN 1
 WHEN a=ANY($${{{B_AMEN}}}$$) OR s=ANY($${{{B_SHOP}}}$$) OR u=ANY($${{{B_TOUR}}}$$) OR l=ANY($${{{B_LEIS}}}$$) OR j->>$$man_made$$=$$water_tap$$ OR j->>$$drinking_water$$=$$yes$$ THEN 2 END z
 FROM (SELECT p.osm_type||p.osm_id id, p.tags j, ST_Centroid(p.geom) q, p.tags->>$$amenity$$ a, p.tags->>$$shop$$ s, p.tags->>$$tourism$$ u, p.tags->>$$leisure$$ l
 FROM (SELECT ST_Subdivide(ST_Segmentize(g,0.05),5) g FROM t) s JOIN postpass_pointpolygon p ON p.geom && ST_Expand(s.g,{EX},{EY})) v) w WHERE z>0),
r AS (SELECT id||chr(9)||round(ST_Y(q)*1e5)||chr(9)||round(ST_X(q)*1e5)||chr(9)||(SELECT string_agg(o||$$=$$||(j->>k),chr(31) ORDER BY o) FROM unnest($${{{KEYS}}}$$::text[]) WITH ORDINALITY z(k,o) WHERE j?k) x
 FROM c,t WHERE ST_Distance(q::geography,g::geography) <= (CASE WHEN ST_Y(q) BETWEEN {LAT1} AND {LAT2} THEN $${{{RR}}}$$ ELSE $${{{RU}}}$$ END::int[])[z]
 UNION ALL SELECT ST_AsText(ST_EndPoint(g)) FROM t),
e AS (SELECT convert_to(lpad(octet_length(s)::text,8,$$0$$)||s||repeat($$ $$,183),$$UTF8$$) b FROM (SELECT string_agg(x,chr(10)) s FROM r) d),
m AS (SELECT string_agg(chr(i),$$$$ ORDER BY i) f, string_agg(chr(10240+i),$$$$ ORDER BY i) t FROM generate_series(1,255) i),
g AS MATERIALIZED (SELECT n, substring(b from n*184+1 for 184) pc FROM e, generate_series(0,length(b)/184-1) n)
SELECT t FROM (SELECT -1 n, repeat($$.$$,{FILL}) t UNION ALL
 SELECT n, chr(10240+n/256)||chr(10240+n%256)||chr(10240+c/256%256)||chr(10240+c%256)||translate(convert_from(pc,$$LATIN1$$),f,t) FROM g,m,LATERAL (SELECT sum(get_byte(pc,k)*(k+1))::int+n+1 c FROM generate_series(0,183) k) q) y ORDER BY n
"""


def simplify(trk, tol):
    idx = [0]
    step = 400
    for a in range(0, len(trk) - 1, step):
        b = min(a + step, len(trk) - 1)
        lat0 = trk[(a + b) // 2][0]
        xy = [to_xy(p[0], p[1], lat0) for p in trk[a:b + 1]]
        k = dp(xy, tol)
        idx.extend(a + i for i in k[1:])
    return idx


def build_url(poly, p):
    sql = SQL.format(POLY="@@POLY@@", KEYS=KEYS, A_AMEN=A_AMEN, A_SHOP=A_SHOP, A_TOUR=A_TOUR, P_PLACE=P_PLACE,
                     B_AMEN=B_AMEN, B_SHOP=B_SHOP, B_TOUR=B_TOUR, B_LEIS=B_LEIS, **p)
    sql = re.sub(r"\s+", " ", sql).strip()
    sql = sql.replace("( ", "(").replace(" )", ")").replace(", ", ",").replace("[ ", "[")
    sql = sql.replace("@@POLY@@", poly)
    q = "options%5Bgeojson%5D=false&data=" + enc(sql)
    pq = "/api/0.2/interpreter?" + q
    return "https://postpass.geofabrik.de" + pq, len(pq) + 2 * pq.count("'"), sql


if __name__ == "__main__":
    track = json.load(open(sys.argv[1]))
    tol = float(sys.argv[2]); nch = int(sys.argv[3]); outdir = sys.argv[4]
    trk = track["trk"]; cum = track["cum"]
    idx = simplify(trk, tol)
    pts = [(trk[i][0], trk[i][1]) for i in idx]
    slack = int(tol) + 20
    params = dict(EX=0.047, EY=0.021, LAT1=None, LAT2=None, FILL=50000,
                  RU="%d,%d" % (1500 + slack, 300 + slack),
                  RR="%d,%d" % (2000 + slack, 1000 + slack))
    # urban zone latitude thresholds: lat at km 14.5 and km 636.5
    import bisect
    def lat_at(km):
        i = bisect.bisect_left(cum, km * 1000)
        return trk[i][0]
    params["LAT1"] = "%.3f" % lat_at(14.5)
    params["LAT2"] = "%.3f" % lat_at(636.5)
    print("tol", tol, "pts", len(pts), "lat thresholds", params["LAT1"], params["LAT2"], "slack", slack)
    if len(sys.argv) > 5 and sys.argv[5] == "test":
        tp = [p for p in pts if 61.55 < p[0] < 61.62][:4]
        q = dict(params); q["FILL"] = 1
        url, n, sql = build_url(encode_polyline(tp), q)
        print("TEST pts", tp, "len", n); open(os.path.join(outdir, "url_test.txt"), "w").write(url + "\n")
    per = math.ceil((len(pts) - 1) / nch)
    out = []
    for c in range(nch):
        a = c * per; b = min(a + per, len(pts) - 1)
        if a >= len(pts) - 1:
            break
        cp = pts[a:b + 1]
        poly = encode_polyline(cp)
        url, n, sql = build_url(poly, params)
        end = cp[-1]
        print("chunk", c, "pts", len(cp), "poly", len(poly), "path+query", n, "OK" if n <= 4096 else "TOO LONG",
              "end POINT(%.5f %.5f)" % (round(end[1], 5), round(end[0], 5)))
        open(os.path.join(outdir, "url_data_%d.txt" % c), "w").write(url + "\n")
        out.append({"chunk": c, "npts": len(cp), "end": end, "url_len": n})
    json.dump({"tol": tol, "params": params, "keys": KEYS.split(","), "chunks": out}, open(os.path.join(outdir, "data_chunks.json"), "w"))
    open(os.path.join(outdir, "data_sql_example.sql"), "w").write(sql)
