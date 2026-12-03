"""A small Scheme evaluator for Bandicoot.

Bandicoot is built without Guile, so it cannot run Scheme. This module
evaluates the subset of Scheme that Coot scripts normally use and maps every
unknown procedure name onto the matching Python function of the Coot API:

    (set-rotation-centre 1.0 2.0 3.0)  ->  set_rotation_centre(1.0, 2.0, 3.0)
    (valid-model-molecule? 0)          ->  valid_model_molecule_qm(0)

Scheme lists are Python lists, #t and #f are True and False, and a lambda is
a Python callable, so values pass to and from the Coot functions unchanged.
"""

import math
import operator as op


class SchemeError(Exception):
    pass


class Symbol(str):
    __slots__ = ()

    def __repr__(self):
        return "Symbol(%s)" % str.__repr__(self)


class Pair(tuple):
    """An improper pair (a . b). Proper lists are Python lists."""
    __slots__ = ()


_QUOTE = Symbol("quote")
_EOF = object()


# ----------------------------------------------------------------- reader

def tokenize(text):
    tokens = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n\f":
            i += 1
        elif c == ";":
            while i < n and text[i] != "\n":
                i += 1
        elif c == "#" and text[i:i + 2] == "#|":
            j = text.find("|#", i + 2)
            i = n if j < 0 else j + 2
        elif c in "()[]":
            tokens.append("(" if c in "([" else ")")
            i += 1
        elif c == "'":
            tokens.append("'")
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while True:
                if j >= n:
                    raise SchemeError("unterminated string")
                ch = text[j]
                if ch == "\\":
                    j += 1
                    if j >= n:
                        raise SchemeError("unterminated string")
                    esc = text[j]
                    buf.append({"n": "\n", "t": "\t", "r": "\r",
                                "0": "\0"}.get(esc, esc))
                elif ch == '"':
                    break
                else:
                    buf.append(ch)
                j += 1
            tokens.append(("str", "".join(buf)))
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in " \t\r\n\f()[]\";'":
                j += 1
            if j == i:              # a stray character such as a lone quote
                j = i + 1
            tokens.append(text[i:j])
            i = j
    return tokens


def _atom(tok):
    if isinstance(tok, tuple):
        return tok[1]
    if tok in ("#t", "#true"):
        return True
    if tok in ("#f", "#false"):
        return False
    try:
        return int(tok)
    except ValueError:
        pass
    try:
        return float(tok)
    except ValueError:
        pass
    return Symbol(tok)


def _read(tokens, pos):
    if pos >= len(tokens):
        return _EOF, pos
    tok = tokens[pos]
    pos += 1
    if tok == "(":
        items = []
        while True:
            if pos >= len(tokens):
                raise SchemeError("missing closing parenthesis")
            if tokens[pos] == ")":
                return items, pos + 1
            if tokens[pos] == ".":
                tail, pos = _read(tokens, pos + 1)
                if pos >= len(tokens) or tokens[pos] != ")":
                    raise SchemeError("bad dotted pair")
                if isinstance(tail, list):
                    return items + tail, pos + 1
                if len(items) == 1:
                    return Pair((items[0], tail)), pos + 1
                return Pair(tuple(items) + (tail,)), pos + 1
            item, pos = _read(tokens, pos)
            items.append(item)
    if tok == ")":
        raise SchemeError("unexpected closing parenthesis")
    if tok == "'":
        datum, pos = _read(tokens, pos)
        if datum is _EOF:
            raise SchemeError("nothing after quote")
        return [_QUOTE, datum], pos
    return _atom(tok), pos


def parse(text):
    """Return the list of top-level forms in TEXT."""
    tokens = tokenize(text)
    forms, pos = [], 0
    while True:
        form, pos = _read(tokens, pos)
        if form is _EOF:
            return forms
        forms.append(form)


# ------------------------------------------------------------ environment

class Env(dict):
    def __init__(self, names=(), values=(), outer=None):
        dict.__init__(self)
        self.outer = outer
        if isinstance(names, Symbol):            # (lambda args ...)
            self[names] = list(values)
        elif isinstance(names, Pair):            # (lambda (a b . rest) ...)
            fixed, rest = list(names[:-1]), names[-1]
            if len(values) < len(fixed):
                raise SchemeError("too few arguments")
            self.update(zip(fixed, values))
            self[rest] = list(values[len(fixed):])
        else:
            names = list(names)
            if Symbol(".") in names:
                k = names.index(Symbol("."))
                fixed, rest = names[:k], names[k + 1]
                if len(values) < len(fixed):
                    raise SchemeError("too few arguments")
                self.update(zip(fixed, values[:k]))
                self[rest] = list(values[k:])
            else:
                if len(names) != len(values):
                    raise SchemeError(
                        "expected %d argument(s), got %d"
                        % (len(names), len(values)))
                self.update(zip(names, values))

    def find(self, name):
        env = self
        while env is not None:
            if name in env:
                return env
            env = env.outer
        return None


def python_name_candidates(name):
    """Python spellings to try for the Scheme procedure NAME."""
    base = name.replace("->", "_to_").replace("-", "_").replace("*", "_star")
    out = []
    if base.endswith("?"):
        stem = base[:-1]
        out += [stem + "_qm", stem, "is_" + stem, stem + "_p"]
    elif base.endswith("!"):
        out += [base[:-1]]
    else:
        out += [base]
    out += [c + "_py" for c in list(out)]
    return out


class _Missing(object):
    pass


def _host_lookup(name, namespaces):
    for cand in python_name_candidates(name):
        for ns in namespaces:
            if isinstance(ns, dict):
                if cand in ns:
                    return ns[cand]
            else:
                val = getattr(ns, cand, _Missing)
                if val is not _Missing:
                    return val
    return _Missing


def truthy(x):
    return not (x is False or x is None)


# ---------------------------------------------------------------- builtins

def _fmt(dest, template, *args):
    args = list(args)
    out, i = [], 0
    while i < len(template):
        c = template[i]
        if c == "~" and i + 1 < len(template):
            d = template[i + 1]
            if d in "aA":
                out.append(to_display(args.pop(0)))
            elif d in "sS":
                out.append(to_scheme(args.pop(0)))
            elif d == "%":
                out.append("\n")
            elif d == "~":
                out.append("~")
            else:
                out.append(c + d)
            i += 2
        else:
            out.append(c)
            i += 1
    text = "".join(out)
    if truthy(dest):
        print(text, end="")
        return None
    return text


def _cons(a, b):
    if isinstance(b, list):
        return [a] + b
    return Pair((a, b))


def _car(x):
    if isinstance(x, (list, tuple)) and len(x):
        return x[0]
    raise SchemeError("car: not a pair: " + to_scheme(x))


def _cdr(x):
    if isinstance(x, Pair):
        return x[1] if len(x) == 2 else Pair(x[1:])
    if isinstance(x, (list, tuple)) and len(x):
        return list(x[1:])
    raise SchemeError("cdr: not a pair: " + to_scheme(x))


def _num_fold(fn, unit):
    def folded(*args):
        if not args:
            return unit
        acc = args[0]
        for a in args[1:]:
            acc = fn(acc, a)
        return acc
    return folded


def _minus(*args):
    if len(args) == 1:
        return -args[0]
    return _num_fold(op.sub, 0)(*args)


def _div(*args):
    if len(args) == 1:
        return 1 / args[0]
    acc = args[0]
    for a in args[1:]:
        acc = acc / a
    if isinstance(acc, float) and acc.is_integer() and \
            all(isinstance(a, int) for a in args):
        return int(acc)
    return acc


def _chain(fn):
    def chained(*args):
        return all(fn(a, b) for a, b in zip(args, args[1:]))
    return chained


def _assoc(key, alist):
    for entry in alist:
        if isinstance(entry, (list, tuple)) and len(entry) and entry[0] == key:
            return entry
    return False


def _member(x, lst):
    for i, item in enumerate(lst):
        if item == x:
            return list(lst[i:])
    return False


def _apply(fn, *args):
    args = list(args)
    return fn(*(args[:-1] + list(args[-1])))


def _map(fn, *lists):
    return [fn(*items) for items in zip(*lists)]


def _for_each(fn, *lists):
    for items in zip(*lists):
        fn(*items)
    return None


def _iota(n, start=0, step=1):
    return [start + i * step for i in range(n)]


def _display(x, *_port):
    print(to_display(x), end="")


def _to_number(s, radix=10):
    try:
        return int(s, radix)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return False


def _is_eq(a, b):
    if isinstance(a, (list, dict)) and not (a == [] and b == []):
        return a is b
    return a == b and type(a) == type(b)


def standard_env():
    env = Env()
    env.update({
        "+": _num_fold(op.add, 0), "*": _num_fold(op.mul, 1),
        "-": _minus, "/": _div,
        "=": _chain(op.eq), "<": _chain(op.lt), ">": _chain(op.gt),
        "<=": _chain(op.le), ">=": _chain(op.ge),
        "abs": abs, "min": min, "max": max, "sqrt": math.sqrt,
        "expt": pow, "exp": math.exp, "log": math.log,
        "sin": math.sin, "cos": math.cos, "tan": math.tan,
        "atan": lambda *a: math.atan2(*a) if len(a) == 2 else math.atan(*a),
        "quotient": lambda a, b: int(a / b),
        "remainder": lambda a, b: int(math.fmod(a, b)),
        "modulo": op.mod,
        "floor": math.floor, "ceiling": math.ceil,
        "round": round, "truncate": math.trunc,
        "exact->inexact": float, "inexact->exact": lambda x: int(round(x)),
        "1+": lambda x: x + 1, "1-": lambda x: x - 1,
        "zero?": lambda x: x == 0, "positive?": lambda x: x > 0,
        "negative?": lambda x: x < 0,
        "even?": lambda x: x % 2 == 0, "odd?": lambda x: x % 2 == 1,
        "not": lambda x: not truthy(x),
        "eq?": _is_eq, "eqv?": _is_eq, "equal?": op.eq,
        "car": _car, "cdr": _cdr, "cons": _cons,
        "cadr": lambda x: x[1], "caddr": lambda x: x[2],
        "cadddr": lambda x: x[3],
        "cddr": lambda x: list(x[2:]), "caar": lambda x: x[0][0],
        "list": lambda *a: list(a),
        "length": len,
        "append": lambda *ls: [x for l in ls for x in l],
        "reverse": lambda l: list(reversed(l)),
        "list-ref": lambda l, i: l[i],
        "list-tail": lambda l, i: list(l[i:]),
        "list-head": lambda l, i: list(l[:i]),
        "iota": _iota,
        "null?": lambda x: x == [] or x == (),
        "pair?": lambda x: isinstance(x, (list, tuple)) and len(x) > 0,
        "list?": lambda x: isinstance(x, list),
        "number?": lambda x: isinstance(x, (int, float))
        and not isinstance(x, bool),
        "integer?": lambda x: isinstance(x, int) and not isinstance(x, bool),
        "string?": lambda x: isinstance(x, str) and not isinstance(x, Symbol),
        "symbol?": lambda x: isinstance(x, Symbol),
        "boolean?": lambda x: isinstance(x, bool),
        "procedure?": callable,
        "string-append": lambda *s: "".join(s),
        "string-length": len,
        "substring": lambda s, a, b=None: s[a:b],
        "string=?": op.eq,
        "string-upcase": lambda s: s.upper(),
        "string-downcase": lambda s: s.lower(),
        "number->string": lambda x: to_display(x),
        "string->number": _to_number,
        "symbol->string": lambda s: str(s),
        "string->symbol": lambda s: Symbol(s),
        "string-split": lambda s, ch=" ": s.split(ch),
        "string-join": lambda l, sep=" ": sep.join(l),
        "display": _display, "write": lambda x, *_p: print(to_scheme(x),
                                                           end=""),
        "newline": lambda *_p: print(),
        "format": _fmt,
        "map": _map, "for-each": _for_each, "apply": _apply,
        "filter": lambda fn, l: [x for x in l if truthy(fn(x))],
        "assoc": _assoc, "assq": _assoc, "assv": _assoc,
        "member": _member, "memq": _member, "memv": _member,
        "vector": lambda *a: list(a), "vector->list": list,
        "list->vector": list, "vector-ref": lambda v, i: v[i],
        "vector-length": len,
        "void": lambda *a: None,
        "pi": math.pi,
    })
    return Env(outer=_wrap_keys(env))


def _wrap_keys(env):
    out = Env()
    for k, v in env.items():
        out[Symbol(k)] = v
    return out


# --------------------------------------------------------------- evaluator

class Lambda(object):
    def __init__(self, interp, params, body, env, name="lambda"):
        self.interp, self.params, self.body, self.env = \
            interp, params, body, env
        self.__name__ = name

    def __call__(self, *args):
        env = Env(self.params, args, self.env)
        result = None
        for form in self.body:
            result = self.interp.eval(form, env)
        return result


class Interpreter(object):
    """Evaluate Scheme forms; unknown names resolve in NAMESPACES.

    NAMESPACES is a list of dicts or modules searched in order, normally
    [__main__.__dict__, coot]. Definitions persist between calls.
    """

    def __init__(self, namespaces=None):
        self.namespaces = list(namespaces or [])
        self.globals = Env(outer=standard_env().outer)
        self.special = {
            "quote": self._quote, "if": self._if, "define": self._define,
            "set!": self._set, "lambda": self._lambda, "begin": self._begin,
            "let": self._let, "let*": self._let_star, "letrec": self._let_star,
            "cond": self._cond, "case": self._case, "and": self._and,
            "or": self._or, "when": self._when, "unless": self._unless,
            "do": self._do, "while": self._while,
        }

    # -- public
    def eval_string(self, text):
        result = None
        for form in parse(text):
            result = self.eval(form, self.globals)
        return result

    def lookup(self, name, env):
        scope = env.find(name)
        if scope is not None:
            return scope[name]
        val = _host_lookup(name, self.namespaces)
        if val is _Missing:
            raise SchemeError(
                "unbound variable: %s (no Coot function named %s)"
                % (name, python_name_candidates(name)[0]))
        return val

    def eval(self, x, env):
        if isinstance(x, Symbol):
            return self.lookup(x, env)
        if not isinstance(x, list):
            return x
        if not x:
            return []
        head = x[0]
        if isinstance(head, Symbol) and head in self.special \
                and env.find(head) is None:
            return self.special[head](x, env)
        fn = self.eval(head, env)
        args = [self.eval(arg, env) for arg in x[1:]]
        if not callable(fn):
            raise SchemeError("not a procedure: " + to_scheme(fn))
        return fn(*args)

    # -- special forms
    def _body(self, forms, env):
        result = None
        for form in forms:
            result = self.eval(form, env)
        return result

    def _quote(self, x, env):
        return x[1]

    def _if(self, x, env):
        if truthy(self.eval(x[1], env)):
            return self.eval(x[2], env)
        if len(x) > 3:
            return self.eval(x[3], env)
        return None

    def _define(self, x, env):
        target = x[1]
        if isinstance(target, Pair):             # (define (f a . rest) ...)
            name = target[0]
            params = target[1] if len(target) == 2 else Pair(target[1:])
            env[name] = Lambda(self, params, x[2:], env, str(name))
        elif isinstance(target, list):
            name = target[0]
            env[name] = Lambda(self, target[1:], x[2:], env, str(name))
        else:
            env[target] = self.eval(x[2], env) if len(x) > 2 else None
        return None

    def _set(self, x, env):
        scope = env.find(x[1])
        if scope is None:
            scope = self.globals
        scope[x[1]] = self.eval(x[2], env)
        return None

    def _lambda(self, x, env):
        return Lambda(self, x[1], x[2:], env)

    def _begin(self, x, env):
        return self._body(x[1:], env)

    def _let(self, x, env):
        if isinstance(x[1], Symbol):                       # named let
            name, bindings, body = x[1], x[2], x[3:]
            inner = Env(outer=env)
            fn = Lambda(self, [b[0] for b in bindings], body, inner, str(name))
            inner[name] = fn
            return fn(*[self.eval(b[1], env) for b in bindings])
        names = [b[0] if isinstance(b, list) else b for b in x[1]]
        values = [self.eval(b[1], env) if isinstance(b, list) and len(b) > 1
                  else None for b in x[1]]
        return self._body(x[2:], Env(names, values, env))

    def _let_star(self, x, env):
        inner = Env(outer=env)
        for b in x[1]:
            if isinstance(b, list):
                inner[b[0]] = self.eval(b[1], inner) if len(b) > 1 else None
            else:
                inner[b] = None
        return self._body(x[2:], inner)

    def _cond(self, x, env):
        for clause in x[1:]:
            if clause[0] == "else":
                return self._body(clause[1:], env)
            test = self.eval(clause[0], env)
            if truthy(test):
                if len(clause) == 1:
                    return test
                return self._body(clause[1:], env)
        return None

    def _case(self, x, env):
        key = self.eval(x[1], env)
        for clause in x[2:]:
            if clause[0] == "else" or key in clause[0]:
                return self._body(clause[1:], env)
        return None

    def _and(self, x, env):
        result = True
        for form in x[1:]:
            result = self.eval(form, env)
            if not truthy(result):
                return result
        return result

    def _or(self, x, env):
        result = False
        for form in x[1:]:
            result = self.eval(form, env)
            if truthy(result):
                return result
        return result

    def _when(self, x, env):
        if truthy(self.eval(x[1], env)):
            return self._body(x[2:], env)
        return None

    def _unless(self, x, env):
        if not truthy(self.eval(x[1], env)):
            return self._body(x[2:], env)
        return None

    def _do(self, x, env):
        specs, test, body = x[1], x[2], x[3:]
        inner = Env(outer=env)
        for spec in specs:
            inner[spec[0]] = self.eval(spec[1], env)
        while not truthy(self.eval(test[0], inner)):
            self._body(body, inner)
            new = [(spec[0], self.eval(spec[2], inner))
                   for spec in specs if len(spec) > 2]
            inner.update(new)
        return self._body(test[1:], inner)

    def _while(self, x, env):
        while truthy(self.eval(x[1], env)):
            self._body(x[2:], env)
        return None


# ------------------------------------------------------------------ printer

def to_scheme(x):
    """Render a Python value the way Scheme would write it."""
    if x is True:
        return "#t"
    if x is False:
        return "#f"
    if x is None:
        return "#<unspecified>"
    if isinstance(x, Symbol):
        return str(x)
    if isinstance(x, str):
        return '"' + x.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(x, Pair):
        return "(" + " ".join(to_scheme(i) for i in x[:-1]) + " . " + \
            to_scheme(x[-1]) + ")"
    if isinstance(x, (list, tuple)):
        return "(" + " ".join(to_scheme(i) for i in x) + ")"
    if isinstance(x, float):
        return repr(x)
    if callable(x):
        return "#<procedure %s>" % getattr(x, "__name__", "?")
    return str(x)


def to_display(x):
    if isinstance(x, str):
        return str(x)
    if isinstance(x, (list, tuple)) and not isinstance(x, Pair):
        return "(" + " ".join(to_display(i) for i in x) + ")"
    return to_scheme(x)
