"""The AI agent: a model that works in Bandicoot by running Coot commands.

The loop is the same for every back end. The model answers in text; when it
wants to act it writes a fenced block tagged `coot` that holds Python. The
block is checked, run inside Bandicoot (after approval when required), and
its output is sent back as the next message. A reply without a `coot` block
ends the task.
"""

import ast
import builtins
import difflib
import re
import threading
import time
import uuid

from . import config, executor, providers

SYSTEM_PROMPT = """You are an assistant working inside Bandicoot, a fork of \
the macromolecular model-building program Coot 0.9. You help a structural \
biologist inspect and improve models of proteins and nucleic acids.

You act by running Python in Bandicoot's scripting namespace, where every \
Coot function is already imported (for example graphics_n_molecules(), \
molecule_name(imol), set_go_to_atom_chain_residue_atom_name(chain, resno, \
atom), refine_zone(imol, chain, resno1, resno2, altconf)).

To run code, write one fenced block tagged coot, like this:

```coot
print(molecule_name(0))
```

Rules:
- Write at most one coot block per reply, then stop and wait. You will get \
its printed output and return value in the next message.
- Use print() for anything you need to see.
- Call Coot functions by their bare names, without a module prefix.
- Do not guess function names. A block that calls a function that does \
not exist is rejected before it runs. To search the API, call \
coot_apropos("word"), which lists matching function names, and \
help(function) for a signature.
- Refinement uses the map chosen with set_imol_refinement_map(imol_map). \
Call set_refinement_immediate_replacement(1) before refine_zone() and \
accept_regularizement() after it so that no dialog waits for the user.
- Inspect before you change anything. Prefer small, reversible steps.
- Commands that change the model may need the user's approval. If the user \
declines one, do not retry it; ask what they would prefer.
- Never write files, delete files, or run shell commands unless the user \
asked for exactly that.
- The user may attach screenshots of the Bandicoot window. Use them to see \
what happened and where, but confirm details with commands before acting.
- When the task is finished, or you need information from the user, reply \
in plain text without a coot block. Be concise.

Functions that exist in this build, with their parameters:
{api}

Current Bandicoot state:
{state}
"""

# Shown to the model with real signatures; names missing from a build are
# dropped, so the list never advertises a function that is not there.
_CHEAT_SHEET = (
    "graphics_n_molecules", "molecule_name", "is_valid_model_molecule",
    "is_valid_map_molecule", "map_is_difference_map", "chain_ids",
    "residue_name", "does_residue_exist_p", "residue_info_py",
    "active_residue_py", "set_go_to_atom_molecule",
    "set_go_to_atom_chain_residue_atom_name", "set_rotation_centre",
    "imol_refinement_map", "set_imol_refinement_map",
    "set_refinement_immediate_replacement", "refine_zone",
    "regularize_zone", "rigid_body_refine_zone", "accept_regularizement",
    "add_terminal_residue", "add_nucleotide", "mutate", "mutate_base",
    "auto_fit_best_rotamer", "delete_residue", "delete_atom",
    "set_residue_name", "renumber_residue_range", "change_chain_id",
    "add_alt_conf_py", "pepflip", "fit_waters_py", "place_typed_atom_at_pointer",
    "get_monomer", "merge_molecules_py", "set_occupancy_residue_range",
    "density_at_point", "map_sigma_py", "make_backup", "apply_undo",
    "write_pdb_file", "save_coordinates", "coot_apropos",
)


def api_cheat_sheet():
    lines = [sig for sig in map(executor.api_signature, _CHEAT_SHEET) if sig]
    return "\n".join(lines) if lines else "(use coot_apropos to search)"


CHAT_SYSTEM_PROMPT = """You are a helpful assistant inside Bandicoot, a fork \
of the macromolecular model-building program Coot 0.9, talking with a \
structural biologist. Answer questions about model building, refinement, \
validation, and Coot scripting. When you suggest commands, give them as \
Python for Coot's scripting namespace in fenced python blocks; the user can \
run a block with one click. Say so when you are unsure whether a function \
exists.{state}"""

_BLOCK = re.compile(r"```[ \t]*coot[^\n]*\n(.*?)```", re.S | re.I)
_OPEN_BLOCK = re.compile(r"```[ \t]*coot[^\n]*\n(.*)\Z", re.S | re.I)

# Calls matching these patterns only read or only change the view.
_SAFE_PATTERNS = [re.compile(p) for p in (
    r"^(get|is|n|has|have|valid|chain|residue|residues|atom|molecule|"
    r"model|map|active|closest|graphics_n|rotation_centre|view|zoom|"
    r"space_group|cell|show|seqnum|resname|ins_code|first|last|density|"
    r"coot_version|coot_apropos|python_representation|cis_peptides|"
    r"missing_atom|sequence|print|number|centre_of|median|average|"
    r"occupancy|refinement_immediate|backup_state|does|"
    r"dragged_refinement|imol|map_sigma|map_mean)(_|$)",
    r"^set_(rotation_centre|go_to_atom|zoom|view|map_displayed|"
    r"mol_displayed|mol_active|contour_level|last_map_contour|"
    r"colour_map_rotation|clipping|show_|draw_|density_size|"
    r"scroll_wheel_map|display_only_model_mol|background_colour|"
    r"font_size|smooth_scroll|graphics_line_width|bond_thickness)",
    r"^(go_to|goto|rotate_[xyz]_scene|translate_scene|scale_zoom|"
    r"graphics_draw|toggle_idle_spin|hardware_stereo|mono_mode)",
    r".*_(qm|state|list|info|name|names|number|spec|specs|position|"
    r"count|py)$",
)]
_NEVER_SAFE = re.compile(
    r"(delete|save|write|close|mutate|refine|regulari[sz]e|fit|add_|"
    r"renumber|rename|merge|replace|undo|redo|copy|new_|make_|read_|"
    r"handle_read|open|load|auto_|rotamer|pepflip|flip|fill|move|transform|"
    r"change|clear|exit|quit|remove|run_|exec|eval|system|shell|script|"
    r"backup|mask|cut|paste|place|build|assign|apply|import|export|"
    r"download|fetch|get_ebi|net_|trim|shelx|refmac|set_atom|set_residue|"
    r"set_b_factor|set_occupancy|shift|sharpen|mogul|probe|reduce)", re.I)
_SAFE_BUILTINS = {
    "print", "len", "range", "str", "int", "float", "bool", "list", "dict",
    "tuple", "set", "sorted", "reversed", "enumerate", "zip", "min", "max",
    "sum", "abs", "round", "repr", "isinstance", "any", "all", "map",
    "filter", "format", "help", "dir", "type", "hasattr", "callable",
    "coot_apropos",
}
_SAFE_METHODS = {
    "append", "extend", "format", "join", "split", "strip", "lstrip",
    "rstrip", "lower", "upper", "startswith", "endswith", "replace", "get",
    "keys", "values", "items", "count", "index", "sort", "find", "isdigit",
    "add", "update", "pop", "insert", "copy", "splitlines", "zfill",
}


def _name_is_safe(name):
    if name in _SAFE_BUILTINS:
        return True
    if _NEVER_SAFE.search(name):
        # Readers such as "refinement_immediate_replacement_state" still
        # match a risky word; allow only the pure getter suffixes.
        return bool(re.search(r"_(qm|state)$", name)) and \
            not name.startswith("set_")
    return any(p.match(name) for p in _SAFE_PATTERNS)


def classify(code):
    """Return (needs_approval, reason) for a block of Python."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return True, "it does not parse (%s)" % exc.msg
    local_defs = {n.name for n in ast.walk(tree)
                  if isinstance(n, ast.FunctionDef)}
    risky = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            risky.append("an import")
        elif isinstance(node, (ast.Global, ast.Nonlocal, ast.Delete,
                               ast.With, ast.AsyncWith, ast.ClassDef)):
            risky.append(type(node).__name__.lower())
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            risky.append("access to " + node.attr)
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                if fn.id not in local_defs and not _name_is_safe(fn.id):
                    risky.append(fn.id + "()")
            elif isinstance(fn, ast.Attribute):
                if fn.attr not in _SAFE_METHODS:
                    risky.append("." + fn.attr + "()")
            else:
                risky.append("an indirect call")
    if risky:
        seen = []
        for item in risky:
            if item not in seen:
                seen.append(item)
        return True, "it uses " + ", ".join(seen[:6])
    return False, "read-only"


def _local_names(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add((alias.asname or alias.name).split(".")[0])
    return names


def unknown_calls(code):
    """Return the called function names in CODE that do not exist."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    local = _local_names(tree)
    missing = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn, name, module_only = node.func, None, False
        if isinstance(fn, ast.Name):
            if fn.id in local or hasattr(builtins, fn.id):
                continue
            name = fn.id
        elif isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) \
                and fn.value.id == "coot" and "coot" not in local:
            name, module_only = fn.attr, True
        if name and not executor.api_has(name, module_only) \
                and name not in missing:
            missing.append(name)
    return missing


def suggest(name, limit=8):
    """Existing function names that resemble the missing NAME."""
    pool = sorted(executor.api_names())
    found = difflib.get_close_matches(name, pool, n=4, cutoff=0.6)
    words = [w for w in name.lower().split("_") if len(w) > 3]
    for cand in pool:
        low = cand.lower()
        if cand not in found and words and \
                sum(w in low for w in words) >= min(2, len(words)):
            found.append(cand)
    return found[:limit]


def missing_report(missing):
    lines = ["That block was NOT run because it calls functions that do "
             "not exist in this build:"]
    for name in missing:
        hints = suggest(name)
        lines.append("- %s: %s" % (name, ("similar existing functions are "
                     + ", ".join(hints)) if hints else "nothing similar found"))
    lines.append("Use only functions that exist. Search with "
                 "coot_apropos(\"word\") and check parameters with "
                 "help(function), then try again.")
    return "\n".join(lines)


def extract_block(text):
    """Return (code, prose) for the first coot block in TEXT, or (None, text)."""
    match = _BLOCK.search(text) or _OPEN_BLOCK.search(text)
    if not match:
        return None, text.strip()
    return match.group(1).strip(), text[:match.start()].strip()


PHASES = {
    "idle": "idle",
    "thinking": "waiting for the model",
    "running": "running a command in Bandicoot",
    "approval": "waiting for your approval",
}


def _duration(seconds):
    seconds = int(max(0, seconds))
    if seconds < 60:
        return "%d s" % seconds
    return "%d min %d s" % divmod(seconds, 60)


class Session(object):
    def __init__(self):
        self.id = uuid.uuid4().hex[:12]
        self.events = []
        self.messages = []
        self.lock = threading.Lock()
        self.running = False
        self.stop_flag = False
        self.pending = None            # {"code", "reason", "event", "answer"}
        self.thread = None
        self.phase = "idle"            # see PHASES
        self.step = 0
        self.started = None
        self.outcome = ""              # how the last run ended
        self.touched = time.time()

    def emit(self, kind, **data):
        with self.lock:
            data.update({"n": len(self.events), "type": kind,
                         "time": time.time()})
            self.events.append(data)
            self.touched = time.time()

    def snapshot(self, since=0):
        with self.lock:
            pending = None
            if self.pending is not None:
                pending = {"code": self.pending["code"],
                           "reason": self.pending["reason"]}
            return {"id": self.id, "running": self.running,
                    "pending": pending, "events": self.events[since:],
                    "approvals": config.load()["approvals"],
                    "phase": self.phase, "phase_text": PHASES[self.phase],
                    "step": self.step, "outcome": self.outcome,
                    "max_steps": int(config.load().get("max_steps", 12)),
                    "elapsed": int(time.time() - self.started)
                    if self.running and self.started else 0}

    # -- progress shown in the agent page and in Bandicoot's status bar
    def _set_phase(self, phase):
        self.phase = phase
        self._show_progress()

    def _show_progress(self):
        if not self.running:
            return
        executor.status_bar("AI agent working, step %d: %s (%s)" % (
            self.step, PHASES[self.phase],
            _duration(time.time() - self.started)))

    def _heartbeat(self):
        while self.running:
            time.sleep(3)
            self._show_progress()

    def _finish(self, outcome):
        took = _duration(time.time() - (self.started or time.time()))
        self.outcome = outcome
        self.emit("done", text="%s after %d step(s), %s."
                  % (outcome, self.step, took), ok=outcome == "Finished")
        with self.lock:
            self.running = False
            self.pending = None
            self.phase = "idle"
        executor.status_bar("AI agent: %s after %d step(s), %s"
                            % (outcome.lower(), self.step, took))

    # -- control from the web page
    def send(self, text, images=None):
        images = providers.clean_images(images)
        with self.lock:
            if self.running:
                raise RuntimeError("The agent is still working")
            self.running = True
            self.stop_flag = False
            self.phase, self.step, self.outcome = "thinking", 0, ""
            self.started = time.time()
        self.emit("user", text=text, images=len(images))
        message = {"role": "user", "content": text}
        if images:
            message["images"] = images
        self.messages.append(message)
        self.thread = threading.Thread(target=self._run, daemon=True,
                                       name="bandicoot-ai-agent")
        self.thread.start()
        threading.Thread(target=self._heartbeat, daemon=True,
                         name="bandicoot-ai-heartbeat").start()

    def stop(self):
        self.stop_flag = True
        self.answer(False)

    def answer(self, approved):
        with self.lock:
            pending = self.pending
        if pending is not None:
            pending["answer"] = bool(approved)
            pending["event"].set()

    # -- the loop
    def _approved(self, code):
        mode = config.load()["approvals"]
        needs, reason = classify(code)
        if mode == "none" or (mode == "edits" and not needs):
            return True
        if mode == "all" and not needs:
            reason = "approval is required for every command"
        else:
            reason = "it may change the model or the system: " + reason
        pending = {"code": code, "reason": reason,
                   "event": threading.Event(), "answer": False}
        with self.lock:
            self.pending = pending
        self.emit("pending", code=code, reason=reason)
        self._set_phase("approval")
        pending["event"].wait(3600)
        with self.lock:
            self.pending = None
        return pending["answer"]

    def _run(self):
        outcome = "Finished"
        try:
            cfg = config.load()
            system = SYSTEM_PROMPT.format(state=executor.state_text(),
                                          api=api_cheat_sheet())
            for _step in range(int(cfg.get("max_steps", 12))):
                if self.stop_flag:
                    outcome = "Stopped by you"
                    return
                self.step = _step + 1
                self._set_phase("thinking")
                reply = providers.chat(cfg["agent_provider"], self.messages,
                                       system)
                self.messages.append({"role": "assistant", "content": reply})
                code, prose = extract_block(reply)
                if prose:
                    self.emit("assistant", text=prose)
                if code is None:
                    return
                if self.stop_flag:
                    outcome = "Stopped by you"
                    return
                missing = unknown_calls(code)
                if missing:
                    self.emit("info", text="Not run: the agent called "
                              "function(s) that do not exist (%s). It has "
                              "been told and will try again."
                              % ", ".join(missing))
                    self.messages.append({"role": "user",
                                          "content": missing_report(missing)})
                    continue
                if self._approved(code):
                    self.emit("command", code=code)
                    self._set_phase("running")
                    result = executor.eval_python(code)
                    text = executor.result_text(result)
                    self.emit("result", text=text, ok=bool(result.get("ok")))
                    feedback = "Output of the coot block:\n" + text
                elif self.stop_flag:
                    outcome = "Stopped by you"
                    return
                else:
                    self.emit("declined", code=code)
                    feedback = ("The user declined that command, so it was "
                                "not run. Do not retry it. Explain what you "
                                "wanted to do and ask how to proceed.")
                self.messages.append({"role": "user", "content": feedback})
            outcome = "Paused at the step limit"
            self.emit("info", text="The step limit was reached. Send a "
                      "message to continue.")
        except providers.ProviderError as exc:
            outcome = "Stopped with an error"
            self.emit("error", text=str(exc))
        except Exception as exc:
            outcome = "Stopped with an error"
            self.emit("error", text="%s: %s" % (type(exc).__name__, exc))
        finally:
            self._finish(outcome)


_sessions = {}
_sessions_lock = threading.Lock()


def session(session_id=None, create=False):
    with _sessions_lock:
        if session_id and session_id in _sessions:
            return _sessions[session_id]
        if not create:
            return None
        for old_id, old in list(_sessions.items()):
            if not old.running and time.time() - old.touched > 86400:
                del _sessions[old_id]
        new = Session()
        _sessions[new.id] = new
        return new


def chat_reply(messages, include_state=True):
    """One turn of the plain chatbot."""
    cfg = config.load()
    state = ""
    if include_state:
        state = "\n\nCurrent Bandicoot state:\n" + executor.state_text()
    return providers.chat(cfg["chat_provider"], messages,
                          CHAT_SYSTEM_PROMPT.format(state=state))
