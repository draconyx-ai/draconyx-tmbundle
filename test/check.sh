#!/bin/sh
# Tests the TextMate grammar (card #1925): every regex compiles, the
# fixture tokenizes to the committed snapshot, and no example program of
# the repository leaves a scope open or hits an `invalid` scope.
#
#   test/check.sh            run the tests
#   test/check.sh --update   rewrite test/fixture.expected after a change
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
tok="$here/tokenize.py"
snap=$(mktemp)
trap 'rm -f "$snap"' EXIT
python3 -I "$tok" snapshot "$here/fixture.ax" > "$snap"
if [ "${1:-}" = "--update" ]; then
    cp "$snap" "$here/fixture.expected"
    echo "fixture.expected rewritten"
    exit 0
fi
diff -u "$here/fixture.expected" "$snap"
files=$(cd "$root" && git ls-files 'src/examples/*.ax' 'handoff/examples-1902/*.ax' 'editors/linguist/samples/*.ax' | sed "s|^|$root/|")
# shellcheck disable=SC2086
python3 -I "$tok" check $files
