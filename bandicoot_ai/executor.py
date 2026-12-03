"""Run code inside Bandicoot on the main (graphics) thread.

The web server runs in background threads, but Coot functions touch OpenGL
state and must run on the main thread. Jobs are queued here and drained by a
GLib timeout that Bandicoot provides (coot.bandicoot_python_timeout_add).
"""

import io
import json
import queue
import sys
import threading
import traceback

from . import scheme

_jobs = queue.Queue()
_main_ident = None
_pump_installed = False
_interp = None
_capture_lock = threading.RLock()


def _coot_module():
    try:
        import coot
        return coot
    except Exception:
        return None


def main_namespace():
    import __main__
    return __main__.__dict__


def install():
    """Start the main-thread pump. Call this from the main thread."""
    global _main_ident, _pump_installed
    if _pump_installed:
        return True
    _main_ident = threading.get_ident()
    coot = _coot_module()
    adder = getattr(coot, "bandicoot_python_timeout_add", None)
    if adder is None:
        adder = main_namespace().get("bandicoot_python_timeout_add")
    if adder is None:
        return False
    adder(40, _pump)
    _pump_installed = True
    return True


def _pump():
    for _ in range(20):
        try:
            fn, done, box = _jobs.get_nowait()
        except queue.Empty:
            break
        try:
            box["value"] = fn()
        except BaseException as exc:          # keep the GLib source alive
            box["error"] = exc
        done.set()
    return True


def run_on_main(fn, timeout=900):
    """Call FN on the main thread and return its result."""
    if not _pump_installed or threading.get_ident() == _main_ident:
        return fn()
    done, box = threading.Event(), {}
    _jobs.put((fn, done, box))
    if not done.wait(timeout):
        raise TimeoutError("Bandicoot did not run the command within %d s; "
                           "the main thread may be busy" % timeout)
    if "error" in box:
        raise box["error"]
    return box.get("value")


def interpreter():
    global _interp
    if _interp is None:
        spaces = [main_namespace()]
        coot = _coot_module()
        if coot is not None:
            spaces.append(coot)
        _interp = scheme.Interpreter(spaces)
    return _interp


def jsonable(value, depth=0):
    """Convert a result to something JSON can carry."""
    if value is None or isinstance(value, (bool, int, str)):
        return str(value) if isinstance(value, scheme.Symbol) else value
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") \
            else repr(value)
    if depth > 40:
        return repr(value)
    if isinstance(value, (list, tuple, set, frozenset)):
        return [jsonable(v, depth + 1) for v in value]
    if isinstance(value, dict):
        return {str(k): jsonable(v, depth + 1) for k, v in value.items()}
    return repr(value)


def _captured(thunk):
    """Run THUNK with stdout and stderr captured. Return a result dict."""
    with _capture_lock:
        buf = io.StringIO()
        old_out, old_err = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = buf
        result = {"ok": True, "value": None, "repr": "", "output": "",
                  "error": ""}
        try:
            value = thunk()
            result["value"] = jsonable(value)
            result["_raw"] = value
        except SystemExit:
            result["output"] = "(SystemExit ignored)\n"
        except scheme.SchemeError as exc:
            result["ok"] = False
            result["error"] = "Scheme error: %s" % exc
        except BaseException:
            result["ok"] = False
            etype, evalue, tb = sys.exc_info()
            lines = traceback.format_exception(etype, evalue, tb)
            # Drop the frames that belong to this module.
            keep = [ln for ln in lines if "bandicoot_ai" not in ln]
            result["error"] = "".join(keep).strip()
        finally:
            sys.stdout, sys.stderr = old_out, old_err
        result["output"] = buf.getvalue() + result["output"]
        return result


def _python_thunk(code):
    def thunk():
        space = main_namespace()
        try:
            compiled = compile(code, "<bandicoot-ai>", "eval")
        except SyntaxError:
            compiled = None
        if compiled is None:        # statements, not a single expression
            exec(compile(code, "<bandicoot-ai>", "exec"), space)
            return None
        return eval(compiled, space)
    return thunk


def api_has(name, module_only=False):
    """True when NAME is a Coot function or a name in the console."""
    coot = _coot_module()
    if coot is not None and hasattr(coot, name):
        return True
    return (not module_only) and name in main_namespace()


def api_names():
    """Every public callable name the agent can use."""
    names = {n for n, v in list(main_namespace().items())
             if callable(v) and not n.startswith("_")}
    coot = _coot_module()
    if coot is not None:
        names.update(n for n in dir(coot) if not n.startswith("_"))
    return names


def api_signature(name):
    """NAME with its parameter list, or None when NAME does not exist."""
    import inspect
    fn = main_namespace().get(name)
    if fn is None:
        fn = getattr(_coot_module(), name, None)
    if fn is None or not callable(fn):
        return None
    try:
        return name + str(inspect.signature(fn))
    except (TypeError, ValueError):
        return name + "(...)"


def eval_python(code, timeout=900):
    def job():
        result = _captured(_python_thunk(code))
        raw = result.pop("_raw", None)
        result["repr"] = "" if raw is None else repr(raw)
        return result
    return run_on_main(job, timeout)


def eval_scheme(code, timeout=900):
    def job():
        result = _captured(lambda: interpreter().eval_string(code))
        raw = result.pop("_raw", None)
        result["repr"] = "" if raw is None else scheme.to_scheme(raw)
        return result
    return run_on_main(job, timeout)


def evaluate(lang, code, timeout=900):
    lang = (lang or "scheme").lower()
    if lang in ("scheme", "scm", "guile"):
        return eval_scheme(code, timeout)
    if lang in ("python", "py"):
        return eval_python(code, timeout)
    return {"ok": False, "error": "unknown language: %s" % lang,
            "value": None, "repr": "", "output": ""}


def result_text(result, limit=6000):
    """Flatten an evaluation result into text for a model or a log."""
    parts = []
    if result.get("output"):
        parts.append(result["output"].rstrip())
    if result.get("ok"):
        if result.get("repr"):
            parts.append("=> " + result["repr"])
        if not parts:
            parts.append("(no output)")
    else:
        parts.append(result.get("error") or "error")
    text = "\n".join(parts)
    if len(text) > limit:
        text = text[:limit] + "\n... (truncated, %d characters in all)" \
            % len(text)
    return text


_STATE_CODE = r'''
def _bcai_state():
    import json as _j
    g = globals()
    out = {"molecules": [], "centre": None, "active_residue": None}
    try:
        n = graphics_n_molecules()
    except Exception:
        n = 0
    for imol in range(n):
        try:
            if is_valid_model_molecule(imol):
                kind = "model"
            elif is_valid_map_molecule(imol):
                kind = "map"
            else:
                continue
            out["molecules"].append({"imol": imol, "type": kind,
                                     "name": molecule_name(imol)})
        except Exception:
            pass
    try:
        out["centre"] = [round(rotation_centre_position(i), 3)
                         for i in range(3)]
    except Exception:
        pass
    for fname in ("active_residue", "active_residue_py"):
        fn = g.get(fname)
        if fn is not None:
            try:
                out["active_residue"] = fn()
                break
            except Exception:
                pass
    return out
_bcai_state()
'''


def snapshot(max_side=1568):
    """Capture the Bandicoot graphics view.

    Return {"media_type", "data"} with base64 image data.
    """
    import base64
    import os
    import tempfile

    def job():
        fn = main_namespace().get("screendump_image") or \
            getattr(_coot_module(), "screendump_image", None)
        if fn is None:
            raise RuntimeError("this build has no screendump_image()")
        folder = tempfile.mkdtemp(prefix="bandicoot-ai-shot-")
        path = os.path.join(folder, "view.png")
        try:
            fn(path)
            found = [os.path.join(folder, n) for n in os.listdir(folder)]
            if not found:
                raise RuntimeError("Bandicoot did not write a screenshot")
            path = path if path in found else found[0]
            try:                      # shrink and normalise to PNG with PIL
                from PIL import Image
                import io
                with Image.open(path) as img:
                    img = img.convert("RGB")
                    img.thumbnail((max_side, max_side))
                    buf = io.BytesIO()
                    img.save(buf, "PNG")
                    raw = buf.getvalue()
            except ImportError:
                with open(path, "rb") as fh:
                    raw = fh.read()
                if not raw.startswith(b"\x89PNG"):
                    raise RuntimeError("the screenshot is not a PNG and PIL "
                                       "is not available to convert it")
        finally:
            for name in os.listdir(folder):
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass
            try:
                os.rmdir(folder)
            except OSError:
                pass
        return {"media_type": "image/png",
                "data": base64.b64encode(raw).decode("ascii")}
    return run_on_main(job, 60)


def status_bar(text):
    """Show TEXT in the status bar of the Bandicoot window (best effort)."""
    def job():
        fn = main_namespace().get("add_status_bar_text") or \
            getattr(_coot_module(), "add_status_bar_text", None)
        if fn is not None:
            fn(text)
    try:
        run_on_main(job, 5)
    except Exception:
        pass


def coot_state():
    """A small summary of what is loaded, or {} when that fails."""
    def job():
        space = main_namespace()
        try:
            exec(compile(_STATE_CODE.rsplit("\n", 2)[0], "<bcai-state>",
                         "exec"), space)
            return jsonable(space["_bcai_state"]())
        except Exception:
            return {}
    try:
        return run_on_main(job, 20)
    except Exception:
        return {}


def state_text():
    state = coot_state()
    if not state:
        return "No state available."
    return json.dumps(state, indent=1)
