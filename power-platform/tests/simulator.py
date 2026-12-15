"""Runs the real flow definitions offline against an in-memory SharePoint.

This covers only the parts of the workflow language that `flows.py` uses, and it is strict on
purpose: unknown functions, columns, lists and action types raise instead of being ignored, and
both branches of if() are always evaluated. Flows run as generators that pause at every
SharePoint call, so tests can interleave several runs and look for race conditions.
"""
import base64
import datetime as dt
import json
import random
import re
import xml.etree.ElementTree as ET


class FlowError(Exception):
    pass


class Terminated(Exception):
    pass


# ---------------------------------------------------------------- expressions

TOKEN = re.compile(r"\s*(?:(?P<num>-?\d+(?:\.\d+)?)|'(?P<str>(?:[^']|'')*)'|(?P<name>[A-Za-z_]\w*)|(?P<op>\?\[|[()\[\],]))")


def tokenize(text):
    pos, out = 0, []
    while pos < len(text):
        if not text[pos:].strip():
            break
        m = TOKEN.match(text, pos)
        if not m:
            raise FlowError(f"cannot read expression at: {text[pos:pos + 40]!r}")
        kind = m.lastgroup
        value = m.group(kind)
        out.append((kind, value.replace("''", "'") if kind == "str" else value))
        pos = m.end()
    return out


def parse(text):
    tokens, i = tokenize(text), 0

    def peek():
        return tokens[i] if i < len(tokens) else (None, None)

    def take(op=None):
        nonlocal i
        token = peek()
        if op and token != ("op", op):
            raise FlowError(f"expected {op} but found {token[1]!r} in {text[:80]!r}")
        i += 1
        return token

    def value():
        kind, v = take()
        if kind == "num":
            node = ("lit", float(v) if "." in v else int(v))
        elif kind == "str":
            node = ("lit", v)
        elif kind == "name" and v in ("true", "false", "null"):
            node = ("lit", {"true": True, "false": False, "null": None}[v])
        elif kind == "name":
            take("(")
            args = []
            while peek() != ("op", ")"):
                args.append(value())
                if peek() == ("op", ","):
                    take()
                elif peek() != ("op", ")"):
                    raise FlowError(f"missing comma in {text[:80]!r}")
            take(")")
            node = ("call", v, args)
        else:
            raise FlowError(f"unexpected {v!r} in {text[:80]!r}")
        while peek() in (("op", "["), ("op", "?[")):
            safe = take()[1] == "?["
            key = value()
            take("]")
            node = ("index", node, key, safe)
        return node

    node = value()
    if i != len(tokens):
        raise FlowError(f"extra text after expression: {text[:120]!r}")
    return node


def split_template(text):
    """Split 'a @{expr} b' into literal and expression parts, respecting quotes and braces."""
    parts, literal, i = [], "", 0
    while i < len(text):
        if text.startswith("@{", i):
            depth, j, quoted = 1, i + 2, False
            while depth:
                if j >= len(text):
                    raise FlowError(f"unclosed @{{ in {text[:80]!r}")
                c = text[j]
                if c == "'":
                    quoted = not quoted
                elif not quoted:
                    depth += {"{": 1, "}": -1}.get(c, 0)
                j += 1
            parts += [("text", literal), ("expr", text[i + 2:j - 1])]
            literal, i = "", j
        else:
            literal += text[i]
            i += 1
    return parts + [("text", literal)]


def text_of(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def need(v, kinds, what):
    if isinstance(v, bool) and bool not in kinds or not isinstance(v, kinds):
        raise FlowError(f"{what} got {v!r}")
    return v


NUM = (int, float)


def fn_int(v):
    if isinstance(v, bool) or v is None or not re.fullmatch(r"\s*-?\d+\s*", str(v)):
        raise FlowError(f"int() cannot convert {v!r}")
    return int(v)


def fn_format(v, pattern, _locale=None):
    need(v, NUM, "formatNumber()")
    if pattern == "0.00":
        return f"{v:.2f}"
    if set(pattern) == {"0"}:
        return str(int(dt_round(v))).zfill(len(pattern))
    raise FlowError(f"format {pattern!r} not supported here")


def dt_round(v):
    return int(v + 0.5) if v >= 0 else -int(-v + 0.5)


def fn_xml(obj):
    (root, body), = obj.items()

    def build(tag, v):
        el = ET.Element(tag)
        if isinstance(v, dict):
            for k, child in v.items():
                for one in child if isinstance(child, list) else [child]:
                    el.append(build(k, one))
        else:
            el.text = text_of(v)
        return el
    return build(root, body)


def fn_xpath(node, path):
    if path != "sum(/r/v)":
        raise FlowError(path)
    return float(sum(float(v.text) for v in node.findall("v")))


def fn_empty(v):
    return v is None or (isinstance(v, (str, list, dict)) and len(v) == 0)


def fn_union(*args):
    if all(isinstance(a, dict) for a in args):
        return {k: v for a in args for k, v in a.items()}
    out = []
    for a in args:
        for v in need(a, (list,), "union()"):
            if v not in out:
                out.append(v)
    return out


def fn_bools(args):
    for a in args:
        need(a, (bool,), "and()/or()")
    return args


def same(a, b):
    return a == b and isinstance(a, bool) == isinstance(b, bool)


FUNCTIONS = {
    "add": lambda a, b: need(a, NUM, "add()") + need(b, NUM, "add()"),
    "sub": lambda a, b: need(a, NUM, "sub()") - need(b, NUM, "sub()"),
    "mul": lambda a, b: need(a, NUM, "mul()") * need(b, NUM, "mul()"),
    "mod": lambda a, b: need(a, (int,), "mod()") % b,
    "and": lambda *a: all(fn_bools(a)),
    "or": lambda *a: any(fn_bools(a)),
    "not": lambda a: not need(a, (bool,), "not()"),
    "if": lambda c, a, b: a if need(c, (bool,), "if()") else b,
    "equals": same,
    "greater": lambda a, b: need(a, NUM, "greater()") > need(b, NUM, "greater()"),
    "greaterOrEquals": lambda a, b: need(a, NUM, "greaterOrEquals()") >= need(b, NUM, "greaterOrEquals()"),
    "less": lambda a, b: need(a, NUM, "less()") < need(b, NUM, "less()"),
    "coalesce": lambda *a: next((v for v in a if v is not None), None),
    "concat": lambda *a: "".join(text_of(v) for v in a),
    "contains": lambda a, b: b in need(a, (str, list, dict), "contains()"),
    "empty": fn_empty,
    "first": lambda a: (need(a, (list, str), "first()") or [None])[0],
    "length": lambda a: len(need(a, (list, str), "length()")),
    "join": lambda a, sep: sep.join(text_of(v) for v in need(a, (list,), "join()")),
    "range": lambda start, count: list(range(start, start + count)),
    "union": fn_union,
    "setProperty": lambda o, k, v: {**need(o, (dict,), "setProperty()"), k: v},
    "replace": lambda s, a, b: need(s, (str,), "replace()").replace(a, b),
    "substring": lambda s, start, n: s[start:start + n] if start + n <= len(s) else (_ for _ in ()).throw(FlowError("substring()")),
    "toLower": lambda s: need(s, (str,), "toLower()").lower(),
    "trim": lambda s: need(s, (str,), "trim()").strip(),
    "string": text_of,
    "int": fn_int,
    "json": lambda s: json.loads(need(s, (str,), "json()")),
    "formatNumber": fn_format,
    "xml": fn_xml,
    "xpath": fn_xpath,
    "base64ToString": lambda s: base64.b64decode(need(s, (str,), "base64ToString()")).decode("utf-8"),
    "rand": lambda a, b: random.randrange(a, b),
    "dayOfYear": lambda s: dt.date.fromisoformat(s).timetuple().tm_yday,
}


# ---------------------------------------------------------------- SharePoint

class HttpFailure(Exception):
    def __init__(self, status, message):
        super().__init__(f"{status} {message}")


class SharePoint:
    """Lists with typed columns, item versions and IF-MATCH checks."""

    def __init__(self, me=("Shop Owner", "Owner@school.test")):
        self.lists, self.me, self.calls, self.fail_next = {}, me, 0, []

    def rows(self, name):
        return list(self.lists[name]["items"].values())

    def find(self, name, **match):
        return next(r for r in self.rows(name) if all(r[k] == v for k, v in match.items()))

    def edit(self, name, item_id, **values):
        row = self.lists[name]["items"][item_id]
        row.update(values)
        row["_v"] += 1

    def _clean(self, name, values):
        columns = self.lists[name]["columns"]
        for key, v in values.items():
            if key not in columns:
                raise HttpFailure(400, f"column {key} does not exist on {name}")
            kinds = {"Text": str, "Note": str, "Number": NUM, "Boolean": bool}[columns[key]]
            if v is not None and (not isinstance(v, kinds) or (isinstance(v, bool) and kinds is not bool)):
                raise HttpFailure(400, f"{name}.{key} cannot hold {v!r}")
            if columns[key] == "Text" and v is not None and len(v) > 255:
                raise HttpFailure(400, f"{name}.{key} is too long")
            if columns[key] == "Number" and v is not None and v < 0:
                raise HttpFailure(400, f"{name}.{key} cannot be negative")
        return values

    def request(self, method, uri, headers, body):
        self.calls += 1
        for i, (pattern, verb) in enumerate(self.fail_next):
            if verb == method and re.search(pattern, uri):
                del self.fail_next[i]
                raise HttpFailure(500, "injected failure")
        data = json.loads(body) if body else None
        if uri.startswith("_api/web/currentuser"):
            return {"Title": self.me[0], "Email": self.me[1]}
        if uri.startswith("_api/web/lists?"):
            return {"value": [{"Title": t} for t in self.lists if t.startswith("Coffee")]}
        if uri == "_api/web/lists":
            self.lists[data["Title"]] = {"columns": {"Title": "Text"}, "items": {}, "next": 1}
            return {"Id": "guid"}
        m = re.fullmatch(r"_api/web/lists/getbytitle\('(\w+)'\)/(items|fields/createfieldasxml)(?:\((\d+)\))?(?:\?(.*))?", uri)
        if not m or m[1] not in self.lists:
            raise HttpFailure(404, uri)
        name, kind, item_id, options = m[1], m[2], m[3], m[4]
        target = self.lists[name]
        if kind != "items":
            field = ET.fromstring(data["parameters"]["SchemaXml"])
            target["columns"][field.get("Name")] = field.get("Type")
            return {}
        if method == "POST" and item_id is None:
            row = {**{c: None for c in target["columns"]}, **self._clean(name, data), "Id": target["next"], "_v": 1}
            target["items"][row["Id"]] = row
            target["next"] += 1
            return {"Id": row["Id"]}
        if method == "POST":
            if headers.get("X-HTTP-Method") != "MERGE":
                raise HttpFailure(400, "expected MERGE")
            row = target["items"].get(int(item_id)) or self._missing(uri)
            if headers["IF-MATCH"] not in ("*", f'"{row["_v"]}"'):
                raise HttpFailure(412, "the item changed since it was read")
            row.update(self._clean(name, data))
            row["_v"] += 1
            return None
        return self._read(target, name, item_id, options or "", "minimalmetadata" in headers["Accept"])

    @staticmethod
    def _missing(uri):
        raise HttpFailure(404, uri)

    def _read(self, target, name, item_id, options, etag):
        opts = dict(p.split("=", 1) for p in re.split(r"&(?=\$)", options))
        if set(opts) - {"$select", "$filter", "$orderby", "$top"}:
            raise HttpFailure(400, options)
        fields = opts["$select"].split(",")
        for f in fields:
            if f != "Id" and f not in target["columns"]:
                raise HttpFailure(400, f"column {f} does not exist on {name}")

        def view(row):
            out = {f: row[f] for f in fields}
            return {"odata.etag": f'"{row["_v"]}"', **out} if etag else out
        if item_id:
            return view(target["items"].get(int(item_id)) or self._missing(item_id))
        rows = list(target["items"].values())
        if "$filter" in opts:
            f = re.fullmatch(r"(\w+) eq (?:'((?:[^']|'')*)'|(\d+))", opts["$filter"])
            if not f:
                raise HttpFailure(400, f"bad filter {opts['$filter']!r}")
            want = int(f[3]) if f[3] else f[2].replace("''", "'")
            # SharePoint compares text without case.
            rows = [r for r in rows if (r[f[1]].lower() == want.lower() if isinstance(want, str) and r[f[1]] else r[f[1]] == want)]
        if "$orderby" in opts:
            key, _, direction = opts["$orderby"].partition(" ")
            rows.sort(key=lambda r: r[key] or 0, reverse=direction == "desc")
        return {"value": [view(r) for r in rows[:int(opts.get("$top", 100))]]}


# ---------------------------------------------------------------- flow runs

class Run:
    def __init__(self, flow, site, user=None, request=None, now=None):
        self.flow, self.site = flow, site
        self.now = now or dt.datetime(2026, 12, 15, 1, 30)
        headers = {}
        if user:
            headers = {"x-ms-user-email": user[1], "x-ms-user-name-encoded": base64.b64encode(user[0].encode()).decode()}
        body = {"text": request if isinstance(request, str) else json.dumps(request)} if request is not None else {}
        self.trigger = {"headers": headers, "body": body}
        self.results, self.vars, self.loops = {}, {}, {}
        self.response, self.messages, self.errors = None, [], []
        self.item = []

    # -- expressions
    def ev(self, node):
        kind = node[0]
        if kind == "lit":
            return node[1]
        if kind == "index":
            base, key = self.ev(node[1]), self.ev(node[2])
            if base is None:
                if node[3]:
                    return None
                raise FlowError(f"cannot read {key!r} of null")
            if isinstance(base, dict):
                if key in base or node[3]:
                    return base.get(key)
            elif isinstance(base, list) and isinstance(key, int) and key < len(base):
                return base[key]
            raise FlowError(f"cannot read {key!r}")
        name, args = node[1], [self.ev(a) for a in node[2]]
        special = {
            "triggerOutputs": lambda: self.trigger,
            "triggerBody": lambda: self.trigger["body"],
            "utcNow": lambda: self.now.isoformat() + "Z",
            "convertFromUtc": self.from_utc,
            "outputs": lambda a: self.result(a).get("value"),
            "body": lambda a: self.result(a).get("value"),
            "actions": lambda a: {"status": self.result(a).get("status")},
            "variables": self.variable,
            "items": lambda a: self.loops[a],
            "item": lambda: self.item[-1],
            "parameters": lambda a: {},
        }
        f = special.get(name) or FUNCTIONS.get(name)
        if not f:
            raise FlowError(f"unknown function {name}()")
        return f(*args)

    def from_utc(self, stamp, zone, pattern):
        if (zone, pattern) != ("China Standard Time", "yyyy-MM-dd"):
            raise FlowError(zone)
        return (self.now + dt.timedelta(hours=8)).date().isoformat()

    def variable(self, name):
        if name not in self.vars:
            raise FlowError(f"variable {name} was never initialised")
        return self.vars[name]

    def known(self, actions):
        for name, a in actions.items():
            yield name
            for block in (a.get("actions"), (a.get("else") or {}).get("actions")):
                if block:
                    yield from self.known(block)

    def result(self, name):
        if name not in set(self.known(self.flow["actions"])):
            raise FlowError(f"there is no action called {name}")
        return self.results.get(name, {})

    def fill(self, v):
        if isinstance(v, dict):
            return {k: self.fill(x) for k, x in v.items()}
        if isinstance(v, list):
            return [self.fill(x) for x in v]
        if not isinstance(v, str):
            return v
        if v.startswith("@") and not v.startswith("@{"):
            return self.ev(parse(v[1:]))
        return "".join(p if kind == "text" else text_of(self.ev(parse(p))) for kind, p in split_template(v)) if "@{" in v else v

    # -- actions
    def steps(self):
        try:
            yield from self.block(self.flow["actions"])
        except Terminated as e:
            self.errors.append(str(e))

    def block(self, actions):
        waiting, done = dict(actions), {}
        while waiting:
            ready = [n for n, a in waiting.items() if all(d in done for d in a["runAfter"])]
            if not ready:
                raise FlowError(f"actions never become ready: {list(waiting)}")
            for name in ready:
                action = waiting.pop(name)
                if all(done[d] in allowed for d, allowed in action["runAfter"].items()):
                    yield from self.act(name, action)
                else:
                    self.results[name] = {"status": "Skipped"}
                done[name] = self.results[name]["status"]
        # A block fails when a failure was not handled by a later step.
        handled = {d for a in actions.values() for d, allowed in a["runAfter"].items() if "Failed" in allowed}
        return "Failed" if any(s == "Failed" and n not in handled for n, s in done.items()) else "Succeeded"

    def act(self, name, a):
        try:
            value = yield from self.perform(name, a)
            self.results[name] = value if isinstance(value, dict) and "status" in value and value.get("_s") else {"status": "Succeeded", "value": value}
        except (FlowError, HttpFailure, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            self.errors.append(f"{name}: {type(e).__name__}: {e}")
            self.results[name] = {"status": "Failed"}

    def perform(self, name, a):
        kind = a["type"]
        if kind == "Compose":
            return self.fill(a["inputs"])
        if kind in ("Select", "Query"):
            source = need(self.fill(a["inputs"]["from"]), (list,), f"{name} source")
            out = []
            for one in source:
                self.item.append(one)
                try:
                    if kind == "Select":
                        out.append(self.fill(a["inputs"]["select"]))
                    elif need(self.fill(a["inputs"]["where"]), (bool,), f"{name} filter"):
                        out.append(one)
                finally:
                    self.item.pop()
            return out
        if kind == "InitializeVariable":
            v = a["inputs"]["variables"][0]
            self.vars[v["name"]] = self.fill(v.get("value"))
            return None
        if kind == "SetVariable":
            self.variable(a["inputs"]["name"])
            self.vars[a["inputs"]["name"]] = self.fill(a["inputs"]["value"])
            return None
        if kind == "AppendToArrayVariable":
            self.vars[a["inputs"]["name"]] = self.variable(a["inputs"]["name"]) + [self.fill(a["inputs"]["value"])]
            return None
        if kind == "If":
            left, right = self.fill(a["expression"]["equals"])
            return {"_s": True, "status": (yield from self.block(a["actions"] if same(left, right) else a["else"]["actions"]))}
        if kind == "Foreach":
            status = "Succeeded"
            for one in need(self.fill(a["foreach"]), (list,), f"{name} source"):
                self.loops[name] = one
                if (yield from self.block(a["actions"])) == "Failed":
                    status = "Failed"
            return {"_s": True, "status": status}
        if kind == "Until":
            for _ in range(a["limit"]["count"]):
                yield from self.block(a["actions"])
                if need(self.fill(a["expression"]), (bool,), name):
                    break
            return {"_s": True, "status": "Succeeded"}
        if kind == "Response":
            if self.response is not None:
                raise FlowError("responded twice")
            self.response = self.fill(a["inputs"]["body"])
            return None
        if kind == "Terminate":
            raise Terminated(a["inputs"]["runError"]["message"])
        if kind == "OpenApiConnection":
            p, op = self.fill(a["inputs"]["parameters"]), a["inputs"]["host"]["operationId"]
            yield name
            if op == "PostMessageToConversation":
                self.messages.append((p["body/recipient"], p["body/messageBody"]))
                return None
            return self.site.request(p["parameters/method"], p["parameters/uri"], p["parameters/headers"], p.get("parameters/body"))
        raise FlowError(f"action type {kind} is not supported here")

    def finish(self):
        for _ in self.steps():
            pass
        return self

    @property
    def answer(self):
        return json.loads(self.response["result"])


def interleave(runs, seed):
    """Run several flows at once, switching between them at random SharePoint calls."""
    rng, live = random.Random(seed), [r.steps() for r in runs]
    while live:
        one = rng.choice(live)
        try:
            next(one)
        except StopIteration:
            live.remove(one)
