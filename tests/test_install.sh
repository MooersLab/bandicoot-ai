#!/bin/bash
# Test install.sh against a mock Bandicoot folder. No Bandicoot is needed.
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(dirname "$here")"
work="$(mktemp -d)"
export HOME="$work/home"
mkdir -p "$HOME"
trap 'rm -rf "$work"' EXIT
fails=0
ok()   { echo "ok   $1"; }
bad()  { echo "FAIL $1"; fails=$((fails + 1)); }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

make_mock() {
    local dir="$1"
    local py="$dir/lib/python3.13/site-packages"
    mkdir -p "$dir/bin" "$py/coot"
    printf '#!/bin/bash\necho "coot $*"\n' > "$dir/bin/coot"
    chmod +x "$dir/bin/coot"
    ln -s coot "$dir/bin/bcoot"
    echo "def bandicoot_python_timeout_add(ms, fn): pass" > "$py/coot.py"
    cat > "$py/coot/coot_load_modules.py" <<'PY'
import os
search_load_path = os.getenv("COOT_PYTHON_DIR")
loaded_marker = "original loader ran"
PY
}

tree="$work/bandicoot-9.9"
make_mock "$tree"
py="$tree/lib/python3.13/site-packages/coot"
loader="$py/coot_load_modules.py"
cp "$loader" "$work/original.py"

check "check reports not installed" "! bash '$root/install.sh' --check '$tree' >/dev/null"
check "a folder that is not Bandicoot is refused" "! bash '$root/install.sh' '$work' >/dev/null 2>&1"
check "an unknown option is refused" "! bash '$root/install.sh' --bogus '$tree' >/dev/null 2>&1"

bash "$root/install.sh" "$tree" > "$work/install.log" 2>&1
check "install succeeds" "[ $? -eq 0 ]"
check "package copied" "[ -f '$py/bandicoot_ai/server.py' ] && [ -f '$py/bandicoot_ai/web/agent.js' ]"
check "loader copied" "[ -f '$py/bandicoot_ai_loader.py' ]"
check "launcher installed and executable" "[ -x '$tree/bin/bcoot-ai' ]"
check "hook added once" "[ \$(grep -c '>>> bandicoot-ai >>>' '$loader') -eq 1 ]"
check "original kept" "cmp -s '$work/original.py' '$loader.pre-bandicoot-ai'"
check "check reports installed" "bash '$root/install.sh' --check '$tree' >/dev/null"

bash "$root/install.sh" "$tree" > /dev/null 2>&1
check "second install keeps a single hook" "[ \$(grep -c '>>> bandicoot-ai >>>' '$loader') -eq 1 ]"

# The patched loader must run, define the entry points, and start the server.
cat > "$work/run_loader.py" <<'PY'
import os, sys, types
py = sys.argv[1]
os.environ["COOT_PYTHON_DIR"] = py
sys.path.insert(0, py)
fake = types.ModuleType("coot")
fake.bandicoot_python_timeout_add = lambda ms, fn: 1
fake.use_graphics_interface_state = lambda: 1
sys.modules["coot"] = fake
space = {"__name__": "__main__"}
sys.modules["__main__"].__dict__.update(space)
g = sys.modules["__main__"].__dict__
with open(os.path.join(py, "coot_load_modules.py")) as fh:
    exec(compile(fh.read(), "coot_load_modules.py", "exec"), g)
assert g["loaded_marker"] == "original loader ran"
for name in ("start_ai_panels", "open_ai_chat", "open_ai_agent",
             "open_ai_wiring", "coot_apropos", "coot_scheme"):
    assert callable(g[name]), name
assert g["coot_scheme"]("(+ 1 2)") == 3
port = g["start_ai_panels"](18795)
assert os.path.isfile(os.path.join(os.environ["HOME"], ".bandicoot-ai", "bridge.json"))
g["stop_ai_panels"]()
print("loader ok on port", port)
PY
check "patched loader runs and serves" "python3 '$work/run_loader.py' '$py' > '$work/loader.log' 2>&1"
[ "$fails" -gt 0 ] && cat "$work/loader.log"

# bcoot-ai passes arguments through and sets the switches.
cat > "$tree/bin/coot" <<'SH'
#!/bin/bash
echo "AI=$BANDICOOT_AI OPEN=$BANDICOOT_AI_OPEN ARGS=$*"
SH
check "bcoot-ai starts coot with the server on" \
      "[ \"\$('$tree/bin/bcoot-ai' --pdb x.pdb)\" = 'AI=1 OPEN=1 ARGS=--pdb x.pdb' ]"
check "bcoot-ai --no-browser" \
      "[ \"\$('$tree/bin/bcoot-ai' --no-browser)\" = 'AI=1 OPEN=0 ARGS=' ]"

# Finding Bandicoot through PATH and through BANDICOOT_HOME.
check "found through PATH" "PATH='$tree/bin':\$PATH bash '$root/install.sh' --check >/dev/null"
check "found through BANDICOOT_HOME" "BANDICOOT_HOME='$tree' bash '$root/install.sh' --check >/dev/null"

mkdir -p "$HOME/.bandicoot-ai" && echo '{}' > "$HOME/.bandicoot-ai/config.json"
bash "$root/install.sh" --uninstall "$tree" > /dev/null 2>&1
check "uninstall removes the files" "[ ! -e '$py/bandicoot_ai' ] && [ ! -e '$py/bandicoot_ai_loader.py' ] && [ ! -e '$tree/bin/bcoot-ai' ]"
check "uninstall restores the loader exactly" "cmp -s '$work/original.py' '$loader'"
check "uninstall keeps the settings" "[ -f '$HOME/.bandicoot-ai/config.json' ]"
bash "$root/install.sh" "$tree" > /dev/null 2>&1
bash "$root/install.sh" --uninstall --purge "$tree" > /dev/null 2>&1
check "purge removes the settings" "[ ! -e '$HOME/.bandicoot-ai' ]"

# A loader that already names the extension (source build) is left alone.
echo '_load_file("bandicoot_ai_loader.py")' >> "$loader"
bash "$root/install.sh" "$tree" > /dev/null 2>&1
check "built-in hook is not duplicated" "! grep -q '>>> bandicoot-ai >>>' '$loader'"

echo
if [ "$fails" -eq 0 ]; then echo "all installer checks passed"; else echo "$fails installer check(s) failed"; fi
exit "$fails"
