#!/bin/bash
# install.sh -- add the bandicoot-ai extension to a Bandicoot installation.
#
# Usage:
#   ./install.sh [options] [BANDICOOT_DIR]
#
# BANDICOOT_DIR is the folder made by extracting a Bandicoot release tarball
# (the one that holds bin/, lib/, and setup.sh). When it is left out, the
# script uses $BANDICOOT_HOME, and then the bcoot command found on PATH.
#
# Options:
#   --check       report whether the extension is installed, change nothing
#   --uninstall   remove the extension from BANDICOOT_DIR
#   --purge       with --uninstall, also remove the settings in ~/.bandicoot-ai
#   -h, --help    show this message
#
# The script copies three things into the installation and adds one marked
# block to coot_load_modules.py so that Bandicoot loads the extension. The
# original of that file is kept beside it with the suffix .pre-bandicoot-ai.
# Running the script again is safe. It never uses sudo.

set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BEGIN_MARK="# >>> bandicoot-ai >>>"
END_MARK="# <<< bandicoot-ai <<<"

mode=install
purge=0
target=""
for arg in "$@"; do
    case "$arg" in
        --check)      mode=check ;;
        --uninstall)  mode=uninstall ;;
        --purge)      purge=1 ;;
        -h|--help)    sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        -*)           echo "!! unknown option: $arg (try --help)" >&2; exit 2 ;;
        *)            target="$arg" ;;
    esac
done

say()  { echo "==> $*"; }
fail() { echo "!! $*" >&2; exit 1; }

# Follow symbolic links by hand because macOS readlink has no -f.
resolve() {
    local path="$1" link
    while [ -L "$path" ]; do
        link="$(readlink "$path")"
        case "$link" in
            /*) path="$link" ;;
            *)  path="$(dirname "$path")/$link" ;;
        esac
    done
    echo "$(cd "$(dirname "$path")" 2>/dev/null && pwd)/$(basename "$path")"
}

# ---------------------------------------------------------------- locate
if [ -z "$target" ] && [ -n "${BANDICOOT_HOME:-}" ]; then
    target="$BANDICOOT_HOME"
fi
if [ -z "$target" ]; then
    for name in bcoot bcoot-ai; do
        found="$(command -v "$name" 2>/dev/null || true)"
        if [ -n "$found" ]; then
            target="$(dirname "$(dirname "$(resolve "$found")")")"
            break
        fi
    done
fi
[ -n "$target" ] || fail "Cannot find Bandicoot. Give its folder, for example:
   ./install.sh ~/software/bandicoot-0.3.1.2"
[ -d "$target" ] || fail "No such folder: $target"
target="$(cd "$target" && pwd)"

pydir=""
for candidate in "$target"/lib/python3.*/site-packages/coot; do
    if [ -f "$candidate/coot_load_modules.py" ]; then
        pydir="$candidate"
        break
    fi
done
if [ -z "$pydir" ] || [ ! -e "$target/bin/coot" ]; then
    fail "$target does not look like a Bandicoot installation.
   It should hold bin/coot and lib/python3.X/site-packages/coot/."
fi
loader="$pydir/coot_load_modules.py"
backup="$loader.pre-bandicoot-ai"
version="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$HERE/bandicoot_ai/__init__.py")"

hook_state() {
    if grep -qF "$BEGIN_MARK" "$loader"; then
        echo marked
    elif grep -q "bandicoot_ai_loader.py" "$loader"; then
        echo builtin          # a source build or an older manual hook
    else
        echo none
    fi
}

installed_version() {
    sed -n 's/^__version__ = "\(.*\)"/\1/p' \
        "$pydir/bandicoot_ai/__init__.py" 2>/dev/null
}

# ----------------------------------------------------------------- check
if [ "$mode" = check ]; then
    say "Bandicoot folder: $target"
    have="$(installed_version)"
    if [ -n "$have" ] && [ "$(hook_state)" != none ]; then
        say "bandicoot-ai $have is installed (this copy is $version)"
        [ -x "$target/bin/bcoot-ai" ] || echo "!! bin/bcoot-ai is missing"
        exit 0
    fi
    say "bandicoot-ai is not installed"
    exit 1
fi

[ -w "$pydir" ] && [ -w "$loader" ] && [ -w "$target/bin" ] || \
    fail "No permission to write in $target.
   Install Bandicoot in a folder that you own; do not use sudo."

remove_block() {
    # Delete the marked block from the loader, keeping everything else.
    awk -v b="$BEGIN_MARK" -v e="$END_MARK" '
        index($0, b) == 1 { skip = 1; held = 0 }   # drop the blank line before
        !skip { if (held) print ""; held = 0
                if ($0 == "") held = 1; else print }
        index($0, e) == 1 { skip = 0 }
        END { if (held) print "" }
    ' "$loader" > "$loader.tmp" && cat "$loader.tmp" > "$loader" && \
        rm -f "$loader.tmp"
}

# ------------------------------------------------------------- uninstall
if [ "$mode" = uninstall ]; then
    say "Removing bandicoot-ai from $target"
    case "$(hook_state)" in
        marked)  remove_block; say "removed the hook from coot_load_modules.py" ;;
        builtin) echo "!! coot_load_modules.py loads the extension by itself" \
                      "(source build or manual edit); that line was left alone" ;;
    esac
    rm -rf "$pydir/bandicoot_ai"
    rm -f "$pydir/bandicoot_ai_loader.py" "$target/bin/bcoot-ai" "$backup"
    if [ "$purge" = 1 ]; then
        rm -rf "$HOME/.bandicoot-ai"
        say "removed the settings in ~/.bandicoot-ai"
    else
        say "kept your settings in ~/.bandicoot-ai (use --purge to remove them)"
    fi
    say "done"
    exit 0
fi

# --------------------------------------------------------------- install
say "Installing bandicoot-ai $version into $target"

if ! grep -q "bandicoot_python_timeout_add" "$(dirname "$pydir")/coot.py" 2>/dev/null; then
    echo "!! This Bandicoot has no main-thread timer (it may be too old)."
    echo "   The panels will load, but commands may be unsafe to run."
fi

rm -rf "$pydir/bandicoot_ai"
mkdir -p "$pydir/bandicoot_ai/web" || fail "cannot create $pydir/bandicoot_ai"
cp "$HERE"/bandicoot_ai/*.py "$pydir/bandicoot_ai/" || fail "copy failed"
cp "$HERE"/bandicoot_ai/web/* "$pydir/bandicoot_ai/web/" || fail "copy failed"
cp "$HERE/bandicoot_ai_loader.py" "$pydir/" || fail "copy failed"
cp "$HERE/bin/bcoot-ai" "$target/bin/bcoot-ai" || fail "copy failed"
chmod 755 "$target/bin/bcoot-ai"
say "copied the package, the loader, and bin/bcoot-ai"

case "$(hook_state)" in
    marked)
        say "coot_load_modules.py already has the hook" ;;
    builtin)
        say "coot_load_modules.py already loads the extension" ;;
    none)
        [ -f "$backup" ] || cp -p "$loader" "$backup"
        cat >> "$loader" <<HOOK

$BEGIN_MARK
# Added by the bandicoot-ai installer. Remove with: install.sh --uninstall
try:
    import os as _bcai_os
    _bcai_file = _bcai_os.path.join(
        _bcai_os.getenv("COOT_PYTHON_DIR") or search_load_path,
        "bandicoot_ai_loader.py")
    with open(_bcai_file, "r") as _bcai_fh:
        exec(compile(_bcai_fh.read(), _bcai_file, "exec"), globals())
except Exception as _bcai_exc:
    print("[bandicoot-ai] not loaded: %s" % _bcai_exc)
$END_MARK
HOOK
        say "added the hook to coot_load_modules.py (original kept as $(basename "$backup"))" ;;
esac

cat <<DONE

bandicoot-ai $version is installed.

  Start Bandicoot with the AI panels:   $target/bin/bcoot-ai
  Then open the Wiring page and choose a model for the chatbot and the agent.

  In a Bandicoot that is already set up on your PATH, the command is: bcoot-ai
  Guide: $HERE/docs/AI_PANELS.md
DONE
