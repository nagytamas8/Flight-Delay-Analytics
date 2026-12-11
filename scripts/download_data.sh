#!/usr/bin/env bash
# Downloads the static source files into data/raw/.
#  - OpenFlights airports/airlines/routes (public, no auth)
#  - US DOT 2015 flight-delay dataset from Kaggle (usdot/flight-delays; needs Kaggle API token)
set -euo pipefail
cd "$(dirname "$0")/.."

OF=data/raw/openflights
BTS=data/raw/bts
mkdir -p "$OF" "$BTS"

BASE=https://raw.githubusercontent.com/jpatokal/openflights/master/data
for f in airports airlines routes; do
  echo "OpenFlights: $f.dat"
  curl -fsSL "$BASE/$f.dat" -o "$OF/$f.dat"
done

if [[ -f "$BTS/flights.csv" && -f "$BTS/airports.csv" && -f "$BTS/airlines.csv" ]]; then
  echo "BTS files already present, skipping Kaggle download"
else
  if ! command -v kaggle >/dev/null 2>&1; then
    echo "Install the Kaggle CLI (pip install kaggle) and place your token in ~/.kaggle/kaggle.json," >&2
    echo "or download https://www.kaggle.com/datasets/usdot/flight-delays manually into $BTS/" >&2
    exit 1
  fi
  kaggle datasets download -d usdot/flight-delays -p "$BTS" --unzip
fi

ls -lh "$OF" "$BTS"
