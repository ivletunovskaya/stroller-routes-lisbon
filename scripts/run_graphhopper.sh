#!/usr/bin/env bash
# Start the GraphHopper router for Lisbon on localhost:8989.
#
# Downloads the GraphHopper jar on first use. The first start builds the graph from
# data/lisbon.osm.pbf and the elevation tiles (about a minute); later starts reuse
# data/graph-cache. Pass --rebuild after changing the OSM data, the elevation or the
# router profiles.
set -euo pipefail

cd "$(dirname "$0")/.."

GH_VERSION=11.1
JAR="data/graphhopper-web-${GH_VERSION}.jar"

if [ "${1:-}" = "--rebuild" ]; then
  rm -rf data/graph-cache
fi

# GraphHopper reads only this tile name and silently builds a flat graph without it,
# which would switch off every slope limit.
for f in data/lisbon.osm.pbf data/elevation-hgt/N38W010.hgt.zip; do
  if [ ! -e "$f" ]; then
    echo "$f is missing: see 'Set up the router' in README.md" >&2
    exit 1
  fi
done

if [ ! -f "$JAR" ]; then
  curl -fsSL -o "$JAR.part" \
    "https://github.com/graphhopper/graphhopper/releases/download/${GH_VERSION}/graphhopper-web-${GH_VERSION}.jar"
  mv "$JAR.part" "$JAR"
fi

# Java 17 or newer; Homebrew's openjdk@21 is not on the PATH by default.
JAVA="${JAVA_HOME:+$JAVA_HOME/bin/java}"
if [ -z "$JAVA" ]; then
  if [ -x /opt/homebrew/opt/openjdk@21/bin/java ]; then
    JAVA=/opt/homebrew/opt/openjdk@21/bin/java
  else
    JAVA=java
  fi
fi

exec "$JAVA" -Xmx3g -jar "$JAR" server config/graphhopper.yml
