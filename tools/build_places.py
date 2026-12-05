"""Per-state offline place search index for RideLink (read by the app with Android's built-in SQLite).
Input: an `osmium export -f geojsonseq` of the state's search-relevant objects, states.json, state id.
Output (agreed with the app):
  places(id INTEGER PRIMARY KEY, name, kind, lat, lon, detail, rank)   rank: lower = more important
  places_fts USING fts4(name, detail, content="places"), docid = places.id
  kind: town | suburb | locality | street | address | poi:<key>=<value>
Query: SELECT p.* FROM places_fts f JOIN places p ON p.id=f.docid WHERE places_fts MATCH 'ruthven* toow*' ORDER BY p.rank
Tokenizer is FTS4's default "simple" (ASCII case-folding), which every Android SQLite build has."""
import json, math, os, sqlite3, sys
from shapely.geometry import shape, Point
from shapely.prepared import prep

src, states_json, sid, out_db = sys.argv[1:5]
drop_addresses = os.environ.get("DROP_ADDRESSES") == "1"
STATE_CODE = {"qld": "QLD", "nsw": "NSW", "act": "ACT", "vic": "VIC", "tas": "TAS", "sa": "SA", "wa": "WA", "nt": "NT"}
states = {k: prep(shape(v["geometry"])) for k, v in json.load(open(states_json)).items()}
order = [sid] + [k for k in states if k != sid]

def state_of(lon, lat):
    p = Point(lon, lat)
    for k in order:
        if states[k].contains(p):
            return STATE_CODE[k]
    return STATE_CODE[sid]

PLACE = {"city": ("town", 0), "town": ("town", 1), "village": ("locality", 2), "suburb": ("suburb", 3),
         "quarter": ("suburb", 3), "hamlet": ("locality", 4), "locality": ("locality", 4),
         "neighbourhood": ("locality", 4), "island": ("locality", 4)}
ABBR = {"Street": "St", "Road": "Rd", "Avenue": "Ave", "Drive": "Dr", "Court": "Ct", "Place": "Pl",
        "Crescent": "Cres", "Highway": "Hwy", "Parade": "Pde", "Terrace": "Tce", "Lane": "Ln", "Close": "Cl",
        "Boulevard": "Blvd", "Circuit": "Cct", "Grove": "Gr", "Esplanade": "Esp", "Square": "Sq", "Way": "Way"}

def short_street(name):
    head, _, last = name.rpartition(" ")
    return f"{head} {ABBR[last]}" if head and last in ABBR else name
FOOD = {"restaurant", "cafe", "fast_food", "pub", "bar", "food_court", "biergarten", "ice_cream"}
ATTRACTION = {"attraction", "viewpoint", "museum", "gallery", "zoo", "theme_park", "aquarium", "information"}

def poi_kind(t):
    for key in ("amenity", "tourism", "shop", "leisure"):
        if key in t:
            v = t[key]
            important = v in ("fuel", "charging_station", "camp_site", "caravan_site") or v in ATTRACTION
            return f"poi:{key}={v}", 5 if important else 6
    return "poi", 6

def point_of(geom):
    g = shape(geom)
    if g.geom_type in ("LineString", "MultiLineString"):
        p = g.interpolate(0.5, normalized=True)
    else:
        p = g.representative_point() if g.geom_type != "Point" else g
    return p.x, p.y

# Pass 1: places (also the lookup for "which suburb is this in").
features = []
places, grid = [], {}
with open(src) as fh:
    for line in fh:
        line = line.strip().lstrip("\x1e")
        if not line:
            continue
        f = json.loads(line)
        t = f.get("properties") or {}
        try:
            lon, lat = point_of(f["geometry"])
        except Exception:
            continue
        features.append((t, lon, lat, f["geometry"]["type"]))
        if t.get("place") in PLACE and t.get("name"):
            kind, _ = PLACE[t["place"]]
            places.append((lon, lat, t["name"], kind))
            grid.setdefault((int(lon * 10), int(lat * 10)), []).append(len(places) - 1)
            
def locality(lon, lat):
    cx, cy, best, bd = int(lon * 10), int(lat * 10), None, 1e9
    for r in range(0, 6):  # search outwards up to ~50 km
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if max(abs(dx), abs(dy)) != r:
                    continue
                for i in grid.get((cx + dx, cy + dy), ()):
                    px, py, name, kind = places[i]
                    d = ((px - lon) * math.cos(math.radians(lat))) ** 2 + (py - lat) ** 2
                    if d < bd:
                        bd, best = d, name
        if best is not None and r >= 1:
            break
    return best

rows, streets = [], {}
for t, lon, lat, gtype in features:
    name = t.get("name")
    st = state_of(lon, lat)
    if t.get("place") in PLACE and name:
        kind, rank = PLACE[t["place"]]
        rows.append((name, st, kind, lat, lon, rank))
        continue
    sub = t.get("addr:suburb") or t.get("addr:city") or locality(lon, lat)
    ctx = f"{sub}, {st}" if sub else st
    if "highway" in t and gtype in ("LineString", "MultiLineString"):
        if name:
            streets.setdefault((name, ctx), []).append((lon, lat))
        continue
    if name and any(k in t for k in ("amenity", "tourism", "shop", "leisure")):
        kind, rank = poi_kind(t)
        street = t.get("addr:street")
        rows.append((name, f"{short_street(street)}, {ctx}" if street else ctx, kind, lat, lon, rank))
        continue
    if not drop_addresses and t.get("addr:housenumber") and t.get("addr:street"):
        rows.append((f"{t['addr:housenumber']} {short_street(t['addr:street'])}", ctx, "address", lat, lon, 8))
for (name, ctx), pts in streets.items():
    lon, lat = pts[len(pts) // 2]
    rows.append((name, ctx, "street", lat, lon, 7))

if os.path.exists(out_db):
    os.remove(out_db)
db = sqlite3.connect(out_db)
rows.sort(key=lambda r: (r[5], r[0]))
db.execute("CREATE TABLE places(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, detail TEXT, rank INTEGER NOT NULL)")
db.executemany("INSERT INTO places(name, kind, lat, lon, detail, rank) VALUES (?,?,?,?,?,?)",
               ((n, k, round(la, 6), round(lo, 6), d, r) for n, d, k, la, lo, r in rows))
db.execute('CREATE VIRTUAL TABLE places_fts USING fts4(name, detail, content="places")')
db.execute("INSERT INTO places_fts(docid, name, detail) SELECT id, name, detail FROM places")
db.execute("INSERT INTO places_fts(places_fts) VALUES('optimize')")
db.commit()
db.execute("VACUUM")
db.close()
counts = {}
for r in rows:
    k = r[2].split("=")[0]
    counts[k] = counts.get(k, 0) + 1
print(f"{sid}: {len(rows)} rows {counts}, {os.path.getsize(out_db) / 1e6:.1f} MB")
