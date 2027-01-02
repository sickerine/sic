#!/bin/sh
# One store of papers that BASE loads, searched by both: large.py's 560 searches, then those with one paper for each value.
#     big.sh WORK BASE NEW ROUNDS
# It ends with 1 if a reply differs, once both are asked. WORK/papers is taken if it's there.
here=$(dirname "$0")/..
python3 -u "$here/large.py" "$1" "$2" --records 10000000 --cores 4 || exit 2
rm -rf "$1/papers"
bad=0
python3 -u "$here/large.py" "$1" "$2,$3" --rounds "$4" --cores 4 || bad=1
python3 -u "$here/large.py" "$1" "$2,$3" --rounds "$4" --cores 4 --questions "$here/once/searches.json" || bad=1
exit $bad
