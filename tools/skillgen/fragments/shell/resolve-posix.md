# Select an installed graphify fork. Never installs, upgrades or fetches anything.
# Accepted: a graphifyy version X.Y.Z+ext.N of at least 0.9.120+ext.2, the first
# build that calls no model unless asked.
mkdir -p graphify-out
rm -f graphify-out/.graphify_python
# Only a program named like a Python is ever given the check: a shell would run
# the check's lines as commands.
_gf_is_python() {
    _gf_name=${1##*/}
    case "$_gf_name" in
        python*) _gf_name=${_gf_name#python} ;;
        pypy*) _gf_name=${_gf_name#pypy} ;;
        *) return 1 ;;
    esac
    _gf_name=${_gf_name%.exe}
    case "${_gf_name%t}" in *[!0-9.]*) return 1 ;; esac
}
# exit status: 0 accepted, 3 no graphifyy there, anything else rejected
_gf_check() {
    _gf_is_python "$1" || return 1
    _gf_rc=0
    _gf_out=$("$1" -c "
import sys
sys.path[:] = [p for p in sys.path if p]
import re
from importlib import metadata
try:
    version = metadata.version('graphifyy')
except metadata.PackageNotFoundError:
    sys.exit(3)
found = re.fullmatch(r'([0-9]+)[.]([0-9]+)[.]([0-9]+)[+]ext[.]([0-9]+)', version)
if not found or tuple(map(int, found.groups())) < (0, 9, 120, 2):
    sys.exit(1)
sys.stdout.write('graphify-fork-ok')
" 2>/dev/null) || _gf_rc=$?
    if [ "$_gf_rc" -eq 0 ] && [ "$_gf_out" != "graphify-fork-ok" ]; then _gf_rc=1; fi
    return "$_gf_rc"
}
_gf_stop() {
    echo "graphify: $1 Nothing was installed. Stop and ask the user to provide the fork build; never install graphify from a package index." >&2
    exit 1
}
# Print the Python behind a launcher script by reading it. Runs nothing, and
# prints nothing when it cannot tell.
_gf_launcher_python() {
    [ "$(head -c 2 "$1" 2>/dev/null | tr -d '\000')" = '#!' ] || return 0
    _gf_line=$(head -n 1 "$1" | tr -d '\r' | sed 's/^#![[:space:]]*//')
    case "$_gf_line" in
        "/usr/bin/env "* | "/bin/env "*)
            _gf_prog=${_gf_line#* }
            _gf_prog=${_gf_prog%% *}
            if _gf_is_python "$_gf_prog"; then command -v "$_gf_prog" || true; fi
            return 0 ;;
    esac
    _gf_prog=${_gf_line%% *}
    case "$_gf_prog" in
        */sh | */bash)
            # uv and pip write this form when the path is long or has spaces.
            _gf_rest=$(sed -n '2p' "$1" | tr -d '\r')
            case "$_gf_rest" in "'''exec' "*) _gf_rest=${_gf_rest#"'''exec' "} ;; *) return 0 ;; esac
            case "$_gf_rest" in
                \'*) _gf_rest=${_gf_rest#?}; _gf_prog=${_gf_rest%%\'*}; _gf_rest=${_gf_rest#"$_gf_prog"?} ;;
                \"*) _gf_rest=${_gf_rest#?}; _gf_prog=${_gf_rest%%\"*}; _gf_rest=${_gf_rest#"$_gf_prog"?} ;;
                *) _gf_prog=${_gf_rest%% *}; _gf_rest=${_gf_rest#"$_gf_prog"} ;;
            esac
            [ "$_gf_rest" = ' "$0" "$@"' ] || return 0 ;;
    esac
    if _gf_is_python "$_gf_prog"; then printf '%s\n' "$_gf_prog"; fi
}
PYTHON=""
# A graphify on PATH is what a bare command would run, so it must pass too.
_GF_PATH_PY=""
GRAPHIFY_BIN=$(command -v graphify 2>/dev/null || true)
if [ -n "$GRAPHIFY_BIN" ]; then
    _GF_PATH_PY=$(_gf_launcher_python "$GRAPHIFY_BIN")
    if [ -z "$_GF_PATH_PY" ]; then
        _gf_stop "cannot tell which Python runs the graphify on PATH ($GRAPHIFY_BIN): it is neither a Python script nor the sh launcher that uv and pip write."
    fi
    if ! _gf_check "$_GF_PATH_PY"; then _gf_stop "the graphify on PATH is not an accepted fork build."; fi
fi
# The project environment, then the active one: their version is the pin.
for _GF_ENV in .venv "${VIRTUAL_ENV:-}"; do
    [ -z "$PYTHON" ] && [ -n "$_GF_ENV" ] || continue
    _GF_ENV_PY="$_GF_ENV/bin/python"
    if [ ! -x "$_GF_ENV_PY" ]; then _GF_ENV_PY="$_GF_ENV/Scripts/python.exe"; fi
    if [ -x "$_GF_ENV_PY" ]; then
        _GF_STATUS=0
        _gf_check "$_GF_ENV_PY" || _GF_STATUS=$?
        case "$_GF_STATUS" in
            0) PYTHON="$_GF_ENV_PY" ;;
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
