#!/usr/bin/env bash
# Per-state place search packs (<state>-search.db, uncompressed SQLite). Run after or alongside build_packs.sh (same WORK).
set -euo pipefail
TOOLS=$(cd "$(dirname "$0")" && pwd)
WORK=${WORK:-$HOME/ridelink-packs-build}
STATES=${STATES:-"qld nsw act vic tas sa wa nt"}
LIMIT_MB=${LIMIT_MB:-150}
U="$(id -u):$(id -g)"
cd "$WORK"; mkdir -p search out
tools() { docker run --rm -u "$U" -v "$WORK":/w -v "$TOOLS":/t:ro ridelink-pack-tools "$@"; }
docker build -q -t ridelink-pack-tools "$TOOLS" >/dev/null
for s in $STATES; do
  [ -s "out/$s-search.db" ] && continue
  echo "== $(date +%H:%M:%S) places $s"
  tools sh -c "set -e
    osmium extract -O -p /w/data/$s-extract.geojson /w/data/australia.osm.pbf -o /w/search/$s.osm.pbf
    osmium tags-filter -O /w/search/$s.osm.pbf nwr/place nwr/amenity nwr/tourism nwr/shop nwr/leisure w/highway nwr/addr:housenumber -o /w/search/$s-f.osm.pbf
    osmium export -O -f geojsonseq -o /w/search/$s.geojsonseq /w/search/$s-f.osm.pbf"
  tools python3 -I /t/build_places.py /w/search/$s.geojsonseq /w/data/states.json $s /w/search/$s-search.db
  if [ "$(stat -c %s search/$s-search.db)" -gt $((LIMIT_MB * 1000000)) ]; then
    echo "   $s over ${LIMIT_MB} MB, rebuilding without addresses"
    docker run --rm -u "$U" -e DROP_ADDRESSES=1 -v "$WORK":/w -v "$TOOLS":/t:ro ridelink-pack-tools \
      python3 -I /t/build_places.py /w/search/$s.geojsonseq /w/data/states.json $s /w/search/$s-search.db
    echo "$s" >> search/dropped-addresses.txt
  fi
  mv "search/$s-search.db" "out/$s-search.db"
  rm -f "search/$s.osm.pbf" "search/$s-f.osm.pbf" "search/$s.geojsonseq"
done
ls -l out/*-search.db
