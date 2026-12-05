#!/usr/bin/env bash
# Build RideLink offline packs for every Australian state from one Geofabrik extract.
# Needs: docker, curl, ~40 GB free disk, 16 GB RAM is comfortable. Re-runnable: finished steps are skipped.
# Output: $WORK/out/{<state>-routing.zip,<state>-map.pmtiles,packs.json}
set -euo pipefail
TOOLS=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-$HOME/ridelink-packs-build}
VALHALLA_IMAGE=${VALHALLA_IMAGE:-ghcr.io/valhalla/valhalla:latest}
PLANETILER_IMAGE=${PLANETILER_IMAGE:-ghcr.io/onthegomap/planetiler:latest}
PLANETILER_HEAP=${PLANETILER_HEAP:-6g}
JOBS=${JOBS:-$(nproc)}
BUILT=${BUILT:-$(date +%Y-%m-%d)}
TAG=${TAG:-v${BUILT//-/.}}
STATES="qld nsw act vic tas sa wa nt"
U="$(id -u):$(id -g)"
mkdir -p "$WORK"/{data,valhalla,maps,out}
cd "$WORK"
log() { echo "== $(date +%H:%M:%S) $*"; }
tools() { docker run --rm -u "$U" -v "$WORK":/w -v "$TOOLS":/t:ro ridelink-pack-tools "$@"; }

log "1/6 Australia extract"
if [ ! -s data/australia.osm.pbf ]; then
  curl -fL --retry 5 -o data/australia.osm.pbf.part https://download.geofabrik.de/australia-oceania/australia-latest.osm.pbf
  curl -fsSL https://download.geofabrik.de/australia-oceania/australia-latest.osm.pbf.md5 | awk '{print $1"  data/australia.osm.pbf.part"}' | md5sum -c -
  mv data/australia.osm.pbf.part data/australia.osm.pbf
fi
docker build -q -t ridelink-pack-tools "$TOOLS" >/dev/null
OSM_DATE=$(tools osmium fileinfo -g header.option.osmosis_replication_timestamp /w/data/australia.osm.pbf || true)
log "OSM data as of ${OSM_DATE:-unknown}"

log "2/6 State outlines"
if [ ! -s data/states.json ]; then
  tools sh -c 'osmium tags-filter -O /w/data/australia.osm.pbf r/admin_level=4 -o /w/data/states.osm.pbf \
    && osmium export -O /w/data/states.osm.pbf -o /w/data/states.geojson \
    && python3 -I /t/state_polygons.py /w/data/states.geojson /w/data'
fi

log "3/6 Valhalla tiles (Australia-wide, one build)"
if [ ! -f valhalla/.done ]; then
  rm -rf valhalla/tiles
  docker run --rm -u "$U" -v "$WORK":/w -w /w/valhalla --entrypoint bash "$VALHALLA_IMAGE" -c "
    set -e
    valhalla_build_config --mjolnir-tile-dir /w/valhalla/tiles --mjolnir-admin /w/valhalla/admins.sqlite \
      --mjolnir-concurrency $JOBS > valhalla.json
    valhalla_build_admins -c valhalla.json /w/data/australia.osm.pbf
    valhalla_build_tiles -c valhalla.json /w/data/australia.osm.pbf"
  touch valhalla/.done
fi

log "4/6 Per-state routing zips"
ls out/*-routing.zip >/dev/null 2>&1 || tools python3 -I /t/cut_routing.py /w/valhalla/tiles /w/data/states.json /w/out

log "Route checks (motorcycle): Brisbane->Toowoomba on the QLD pack alone, Brisbane->Byron Bay on QLD+NSW"
rm -rf valhalla/check && mkdir -p valhalla/check/qld valhalla/check/qldnsw
tools sh -c 'cd /w/valhalla/check && python3 -I -m zipfile -e /w/out/qld-routing.zip qld \
  && python3 -I -m zipfile -e /w/out/qld-routing.zip qldnsw && python3 -I -m zipfile -e /w/out/nsw-routing.zip qldnsw'
docker run --rm -u "$U" -v "$WORK":/w -w /w/valhalla/check --entrypoint bash "$VALHALLA_IMAGE" -c '
  set -e
  route() { valhalla_build_config --mjolnir-tile-dir /w/valhalla/check/$1 > $1.json
    valhalla_service $1.json route "{\"locations\":[{\"lat\":-27.4698,\"lon\":153.0251},{\"lat\":$2,\"lon\":$3}],\"costing\":\"motorcycle\",\"units\":\"kilometers\",\"language\":\"en-AU\"}" \
      | python3 -c "import json,sys; t=json.load(sys.stdin)[\"trip\"][\"summary\"]; print(\"  $1 -> $4:\", round(t[\"length\"],1), \"km,\", round(t[\"time\"]/60), \"min\")"; }
  route qld -27.5598 151.9507 Toowoomba
  route qldnsw -28.6474 153.6020 "Byron Bay"'

log "5/6 Per-state street maps (PMTiles, OpenMapTiles schema)"
for s in $STATES; do
  [ -s "out/$s-map.pmtiles" ] && continue
  log "  $s"
  tools osmium extract -O --set-bounds -p "/w/data/$s-extract.geojson" /w/data/australia.osm.pbf -o "/w/maps/$s.osm.pbf"
  docker run --rm -u "$U" -e JAVA_TOOL_OPTIONS="-Xmx$PLANETILER_HEAP" -v "$WORK/maps":/data "$PLANETILER_IMAGE" \
    --download --osm-path="/data/$s.osm.pbf" --output="/data/$s.pmtiles" --force --nodemap-type=sparsearray
  mv "maps/$s.pmtiles" "out/$s-map.pmtiles"
done

log "6/6 packs.json"
tools python3 -I /t/make_catalogue.py /w/out "$TAG" "$BUILT" "${OSM_DATE:-unknown}" /w/data/states.json
log "Done. Upload everything in $WORK/out to release $TAG of github.com/vinnyzuk/RideLink-packs"
ls -l out
