#!/bin/bash
# Everything a place needs, into DATA (default ./data):
#   prep.sh NAME LAT LON RADIUS_M ZOOM MONTHS
#   e.g. prep.sh matterhorn 45.9763 7.6586 13000 14 8,9     (southern places: 1,2)
set -e
here="$(cd "$(dirname "$0")" && pwd)"
data="${DATA:-$here/data}"; mkdir -p "$data"
python3 -I "$here/dem.py" "$data" "$1" "$2" "$3" "$4" "$5"
python3 -I "$here/cover.py" "$data" "$1"
python3 -I "$here/color.py" "$data" "$1" "$6"
