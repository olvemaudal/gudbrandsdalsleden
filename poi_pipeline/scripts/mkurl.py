#!/usr/bin/env python3
"""Build a Postpass GET URL from an SQL file.

Usage: python3 mkurl.py query.sql [simp.json] > url.txt
 - collapses whitespace in the SQL
 - substitutes {POLY} with the full encoded polyline from simp.json
 - percent-encodes conservatively; space -> '+'
"""
import sys, re, json

SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.~()*,'/:@?=!$")


def enc(s):
    out = []
    for ch in s:
        if ch == " ":
            out.append("+")
        elif ch in SAFE:
            out.append(ch)
        else:
            out.append("".join("%%%02X" % b for b in ch.encode("utf-8")))
    return "".join(out)


def build(sql, poly=None, geojson=False):
    sql = re.sub(r"--[^\n]*", "", sql)
    sql = re.sub(r"\s+", " ", sql).strip()
    if poly is not None:
        sql = sql.replace("{POLY}", poly)
    base = "https://postpass.geofabrik.de/api/0.2/interpreter?"
    if not geojson:
        base += "options%5Bgeojson%5D=false&"
    return base + "data=" + enc(sql), sql


if __name__ == "__main__":
    sql = open(sys.argv[1], encoding="utf-8").read()
    poly = None
    if len(sys.argv) > 2:
        poly = json.load(open(sys.argv[2]))["full"]
    url, flat = build(sql, poly)
    sys.stderr.write("sql chars %d, url chars %d\n" % (len(flat), len(url)))
    print(url)
