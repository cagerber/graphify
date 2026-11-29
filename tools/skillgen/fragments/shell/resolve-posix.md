# Select an installed graphify fork. Never installs, upgrades or fetches anything.
# Accepted: a graphifyy version X.Y.Z+ext.N of at least 0.9.120+ext.2, the first
# build that calls no model unless asked.
mkdir -p graphify-out
rm -f graphify-out/.graphify_python
# exit status: 0 accepted, 3 no graphifyy there, anything else rejected
_gf_check() {
    "$1" -c "
import sys
sys.path[:] = [p for p in sys.path if p]
import re
from importlib import metadata
try:
    version = metadata.version('graphifyy')
except metadata.PackageNotFoundError:
    sys.exit(3)
found = re.fullmatch(r'([0-9]+)[.]([0-9]+)[.]([0-9]+)[+]ext[.]([0-9]+)', version)
sys.exit(0 if found and tuple(map(int, found.groups())) >= (0, 9, 120, 2) else 1)
" >/dev/null 2>&1
}
_gf_stop() {
    echo "graphify: $1 Nothing was installed. Stop and ask the user to provide the fork build; never install graphify from a package index." >&2
    exit 1
}
PYTHON=""
# A graphify on PATH is what a bare command would run, so it must pass too.
_GF_PATH_PY=""
GRAPHIFY_BIN=$(command -v graphify 2>/dev/null || true)
if [ -n "$GRAPHIFY_BIN" ]; then
    _GF_PATH_PY=$(head -n 1 "$GRAPHIFY_BIN" | sed -n 's/^#!//p' | tr -d '\r')
    case "$_GF_PATH_PY" in *[!a-zA-Z0-9/_.@-]*) _GF_PATH_PY="" ;; esac
    if [ -z "$_GF_PATH_PY" ] || ! _gf_check "$_GF_PATH_PY"; then
        _gf_stop "the graphify on PATH is not an accepted fork build."
    fi
fi
# The project environment, then the active one: their version is the pin.
for _GF_ENV in .venv "${VIRTUAL_ENV:-}"; do
    if [ -z "$PYTHON" ] && [ -n "$_GF_ENV" ] && [ -x "$_GF_ENV/bin/python" ]; then
        _GF_STATUS=0
        _gf_check "$_GF_ENV/bin/python" || _GF_STATUS=$?
        case "$_GF_STATUS" in
            0) PYTHON="$_GF_ENV/bin/python" ;;
            3) ;;
            *) _gf_stop "$_GF_ENV holds a graphify that is not an accepted fork build." ;;
        esac
    fi
done
if [ -z "$PYTHON" ]; then
    _GF_UV_DIR=""
    if command -v uv >/dev/null 2>&1; then _GF_UV_DIR=$(uv tool dir 2>/dev/null || true); fi
    for _GF_CANDIDATE in "$_GF_PATH_PY" "${_GF_UV_DIR:+$_GF_UV_DIR/graphifyy/bin/python}" python3; do
        if [ -z "$PYTHON" ] && [ -n "$_GF_CANDIDATE" ] && _gf_check "$_GF_CANDIDATE"; then
            PYTHON="$_GF_CANDIDATE"
        fi
    done
fi
if [ -z "$PYTHON" ]; then _gf_stop "no accepted fork build is installed."; fi
"$PYTHON" -c "import sys; open('graphify-out/.graphify_python', 'w', encoding='utf-8').write(sys.executable)"
