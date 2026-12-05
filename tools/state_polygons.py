"""Australian state outlines from an `osmium export` of admin_level=4 boundaries.
Writes states.json (id -> name + exact outline, used to cut routing tiles) and
<id>-extract.geojson (outline buffered ~10 km, used to cut the map extract)."""
import json, sys
from shapely.geometry import shape, mapping
from shapely.ops import unary_union

STATES = {  # catalogue order
    "AU-QLD": ("qld", "Queensland"), "AU-NSW": ("nsw", "New South Wales"),
    "AU-ACT": ("act", "Australian Capital Territory"), "AU-VIC": ("vic", "Victoria"),
    "AU-TAS": ("tas", "Tasmania"), "AU-SA": ("sa", "South Australia"),
    "AU-WA": ("wa", "Western Australia"), "AU-NT": ("nt", "Northern Territory"),
}
src, outdir = sys.argv[1], sys.argv[2]
parts = {}
for f in json.load(open(src))["features"]:
    p, g = f.get("properties") or {}, f.get("geometry") or {}
    code = p.get("ISO3166-2")
    if code in STATES and p.get("boundary") == "administrative" and g.get("type") in ("Polygon", "MultiPolygon"):
        parts.setdefault(code, []).append(shape(g))
missing = set(STATES) - set(parts)
if missing:
    sys.exit(f"state outlines missing from {src}: {sorted(missing)}")
out = {}
for code, (sid, name) in STATES.items():
    g = unary_union(parts[code]).buffer(0)
    out[sid] = {"name": name, "geometry": mapping(g.simplify(0.002))}
    ext = g.simplify(0.01).buffer(0.1).simplify(0.01)
    with open(f"{outdir}/{sid}-extract.geojson", "w") as fh:
        json.dump({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": mapping(ext)}]}, fh)
    print(f"{sid}: {name}, outline bbox {[round(v, 2) for v in g.bounds]}")
with open(f"{outdir}/states.json", "w") as fh:
    json.dump(out, fh)
