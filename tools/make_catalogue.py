"""Write packs.json for the app (OfflinePacks.kt reads releases/latest/download/packs.json)."""
import json, os, sys

REPO = "vinnyzuk/RideLink-packs"
outdir, tag, built, osm_date = sys.argv[1:5]
states = json.load(open(sys.argv[5]))
cat = {
    "built": built, "osm_date": osm_date, "release": tag,
    "attribution": "Map and routing data © OpenStreetMap contributors, available under the Open Database Licence (ODbL) https://www.openstreetmap.org/copyright",
    "states": [],
}
rows = []
for sid, s in states.items():
    entry = {"id": sid, "name": s["name"]}
    for key, fname in (("routing", f"{sid}-routing.zip"), ("map", f"{sid}-map.pmtiles"), ("search", f"{sid}-search.db")):
        p = os.path.join(outdir, fname)
        if os.path.exists(p):
            size = os.path.getsize(p)
            if size >= 2 * 1024**3:
                sys.exit(f"{fname} is {size} bytes, over GitHub's 2 GiB release-file limit")
            entry[key] = {"url": f"https://github.com/{REPO}/releases/download/{tag}/{fname}", "bytes": size, "version": built}
    cat["states"].append(entry)
    rows.append(f"{s['name']:<30} routing {entry.get('routing', {}).get('bytes', 0) / 1e6:8.1f} MB   map {entry.get('map', {}).get('bytes', 0) / 1e6:8.1f} MB   search {entry.get('search', {}).get('bytes', 0) / 1e6:7.1f} MB")
with open(os.path.join(outdir, "packs.json"), "w") as fh:
    json.dump(cat, fh, indent=1)
print("\n".join(rows))
