"""Cut one Australia-wide Valhalla tile set into per-state zips.
A tile goes in every state whose outline (plus a small buffer) touches it, so border
tiles are byte-identical in both packs. Zip entries are tile paths relative to the
tile folder (e.g. 2/000/747/123.gph); the app unzips every state into one folder and
uses the entry list as that state's manifest for refcounted deletes."""
import json, os, sys, zipfile
from shapely.geometry import shape, box
from shapely.prepared import prep

SIZES = {0: 4.0, 1: 1.0, 2: 0.25}  # Valhalla hierarchy levels, degrees per tile
BUFFER = 0.05  # degrees (~5 km)

def tile_box(level, tid):
    s = SIZES[level]
    row, col = divmod(tid, int(360 / s))
    x, y = -180 + col * s, -90 + row * s
    return box(x, y, x + s, y + s)

tiles_dir, states_json, outdir = sys.argv[1:4]
states = json.load(open(states_json))
shapes = {sid: prep(shape(s["geometry"]).buffer(BUFFER)) for sid, s in states.items()}
members = {sid: [] for sid in states}
orphans, total = [], 0
for root, _, files in os.walk(tiles_dir):
    for f in files:
        if not f.endswith(".gph"):
            continue
        rel = os.path.relpath(os.path.join(root, f), tiles_dir).replace(os.sep, "/")
        parts = rel[:-4].split("/")
        level = int(parts[0])
        if level not in SIZES:
            continue
        total += 1
        b = tile_box(level, int("".join(parts[1:])))
        hit = [sid for sid, p in shapes.items() if p.intersects(b)]
        for sid in hit:
            members[sid].append(rel)
        if not hit:
            orphans.append(rel)
print(f"{total} tiles, {len(orphans)} outside every state (dropped): {orphans[:20]}")
for sid, rels in members.items():
    path = os.path.join(outdir, f"{sid}-routing.zip")
    with zipfile.ZipFile(path + ".part", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in sorted(rels):
            z.write(os.path.join(tiles_dir, rel), rel)
    os.replace(path + ".part", path)
    print(f"{sid}: {len(rels)} tiles, {os.path.getsize(path) / 1e6:.1f} MB zipped")
