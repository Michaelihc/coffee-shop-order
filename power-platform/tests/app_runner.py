"""Runs the real app formulas offline and draws an approximate preview.

Formulas are read from the .pa.yaml source and evaluated by Microsoft's Power Fx engine
(`powerfx/`). Flow calls go to the real flow definitions in the simulator, so a tap here exercises
the same app formula and flow logic that run in Power Apps. The drawing is our own HTML, so fonts
and fine spacing will differ from Power Apps.
"""
import html
import json
import re
import subprocess
from pathlib import Path

import yaml

import flows
from simulator import Run

HERE = Path(__file__).parent
SRC = HERE.parent / "app" / "Src"
FLOWS = {"CoffeeGetState": flows.get_state(), "CoffeePlaceOrder": flows.place_order(), "CoffeeUpdateOrder": flows.update_order()}
ENUMS = {
    "DisplayMode": ["Edit", "Disabled", "View"], "Align": ["Left", "Center", "Right"], "VerticalAlign": ["Top", "Middle", "Bottom"],
    "FontWeight": ["Normal", "Semibold", "Bold"], "BorderStyle": ["Solid", "None"], "DropShadow": ["None", "Bold"],
}
DEFAULTS = {"Visible": True, "X": 0, "Y": 0, "Text": "", "Fill": "transparent", "Color": "black", "Size": 13, "DisplayMode": "Edit", "Align": "Left",
            "VerticalAlign": "Middle", "FontWeight": "Normal", "BorderThickness": 0, "BorderColor": "transparent", "WrapCount": 1, "HintText": "", "PaddingLeft": 0}
EMPTY_COLLECTIONS = {
    "colMenu": '{Id: 0, Name: "", Category: "", Details: "", Cents: 0, SoldOut: false, Availability: ""}',
    "colWindows": '{Id: 0, Name: "", Times: "", Cap: 0, Open: false}',
    "colLoad": "{WindowId: 0, Qty: 0}",
    "colCart": '{Id: 0, Name: "", Cents: 0, Qty: 0}',
    "colMine": None, "colQueue": None,
}
ORDER_ROW = ('{Id: 0, Number: "", Day: "", Status: "", Student: "", Window: "", Payment: "", Items: "", ItemsJson: "", Cents: 0, '
             'Code: "", Slot: 0, Notes: "", Reason: ""}')


def literal(value):
    """Write a value as Power Fx source."""
    if isinstance(value, str):
        return value.replace("rgba", "RGBA") if value.startswith("rgba(") else '"' + value.replace('"', '""') + '"'
    return "Blank()" if value is None else json.dumps(value)


def find_exe():
    return next((HERE / "powerfx" / "bin").rglob("powerfx.dll"))


class Control:
    def __init__(self, name, node, parent):
        self.name, self.parent = name, parent
        self.kind = node["Control"].split("@")[0].split("/")[-1]
        self.variant = node.get("Variant")
        self.props = {k: str(v)[1:] for k, v in (node.get("Properties") or {}).items()}
        self.children = [Control(n, c, self) for item in node.get("Children") or [] for n, c in item.items()]

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


class App:
    def __init__(self, site, user, width=1000, height=720):
        self.site, self.user, self.errors, self.typed, self.run_errors = site, user, [], {}, []
        self.engine = subprocess.Popen(["dotnet", str(find_exe())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
        source = yaml.safe_load((SRC / "MainScreen.pa.yaml").read_text(encoding="utf-8"))["Screens"]["MainScreen"]
        self.screen = Control("MainScreen", {"Control": "Screen", **source}, None)
        self.controls = {c.name: c for c in self.screen.walk()}
        app = yaml.safe_load((SRC / "App.pa.yaml").read_text(encoding="utf-8"))["App"]["Properties"]
        self.size = (width, height)
        self.send(variable="App", formula=f"{{Width: {width}, Height: {height}}}")
        for enum, names in ENUMS.items():
            self.send(variable=enum, formula="{" + ", ".join(f'{n}: "{n}"' for n in names) + "}")
        for line in app["Formulas"].lstrip("=").splitlines():
            name, formula = line.rstrip(";").split(" = ", 1)
            self.send(define=name, formula=formula)
        self.send(variable="varState", formula='ParseJSON("{}")')
        self.send(variable="varAnswer", formula='ParseJSON("{}")')
        self.send(variable="varPlaced", formula='ParseJSON("{}")')
        for name, value in re.findall(r'Set\((\w+), (""|"[^"]*"|\d+|true|false)\)', source["Properties"]["OnVisible"]):
            self.send(variable=name, formula=value)
        for name, row in EMPTY_COLLECTIONS.items():
            self.send(variable=name, formula=f"Filter(Table({row or ORDER_ROW}), false)")
        self.run(source["Properties"]["OnVisible"].lstrip("="))

    def close(self):
        self.engine.stdin.close()
        self.engine.wait()

    def send(self, **message):
        def write(text):
            self.engine.stdin.write(text + "\n")
            self.engine.stdin.flush()
        write(json.dumps(message))
        while True:
            reply = json.loads(self.engine.stdout.readline())
            if "call" not in reply:
                break
            if reply["call"] == "Reset":
                self.typed.pop(reply["text"], None)
                write("")
                continue
            run = Run(FLOWS[reply["call"]], self.site, self.user, reply["text"]).finish()
            self.run_errors += run.errors
            write(run.response["result"] if run.response else "")
        if "error" in reply:
            raise AssertionError(f"{reply['error']}\n  in: {message['formula'][:600]}")
        return reply.get("value")

    # -- formulas
    def prepare(self, formula, control, item):
        """Swap in the things only Power Apps knows about: controls, flows, Select and Reset."""
        text = formula.replace("User().FullName", literal(self.user[0]))
        text = re.sub(r"Reset\((\w+)\)", r'CallFlow("Reset", "\1")', text)
        for _ in range(2):
            text = re.sub(r"Select\((\w+)\)", lambda m: f"If(true, {self.controls[m[1]].props['OnSelect']})", text)
        text = re.sub(r"(Coffee\w+)\.Run\(", r'CallFlow("\1", ', text)
        text = text.replace("IsEmpty(QueueGallery.AllItems)", f"IsEmpty({self.controls['QueueGallery'].props['Items']})")

        def reference(m):
            owner = {"Self": control, "Parent": control.parent if control else None}.get(m[1]) or self.controls.get(m[1])
            if owner is None:
                return m[0]
            return literal(self.value(owner, m[2], item))
        names = "|".join(["Self", "Parent", *self.controls])
        return re.sub(rf"\b({names})\.(\w+)", reference, text)

    def run(self, formula, control=None, item=None):
        text = self.prepare(formula, control, item)
        if item is not None:
            owner = control
            while owner.kind != "Gallery":
                owner = owner.parent
            # Rows keep their place while the formula runs, as they do in a gallery.
            text = f"With({{ThisItem: Index({owner.props['Items']}, {item + 1})}}, {text})"
        return self.send(formula=text)

    def value(self, c, prop, item=None):
        if prop in ("TemplateWidth", "TemplateHeight"):
            across = c.variant == "Horizontal"
            size = self.value(c, "TemplateSize", None)
            if prop == "TemplateWidth":
                return size if across else self.value(c, "Width") / self.value(c, "WrapCount")
            return self.value(c, "Height") if across else size
        if c.kind == "TextInput" and prop == "Text":
            return self.typed.get(c.name, "")
        if c is self.screen and prop in ("Width", "Height"):
            return self.size[prop == "Height"]
        if prop not in c.props:
            return DEFAULTS[prop]
        text = c.props[prop]
        if text.startswith("Font.") or text.startswith("DropShadow"):
            return None
        return self.run(text, c, item if self.in_gallery(c) else None)

    @staticmethod
    def in_gallery(c):
        while c.parent:
            c = c.parent
            if c.kind == "Gallery":
                return True
        return False

    # -- using the app
    def tap(self, name, **match):
        """Tap a control, choosing the gallery row whose fields match. It must be visible and enabled."""
        c, item = self.controls[name], None
        if self.in_gallery(c):
            owner = c
            while owner.kind != "Gallery":
                owner = owner.parent
            rows = self.value(owner, "Items")
            item = next(i for i, r in enumerate(rows) if all(r[k] == v for k, v in match.items()))
        box = c
        while box:
            assert box is self.screen or self.value(box, "Visible", item if box is c else None), f"{name}: {box.name} is hidden"
            box = box.parent
        assert self.value(c, "DisplayMode", item) == "Edit", f"{name} is disabled"
        self.run(c.props["OnSelect"], c, item)

    def type(self, name, text):
        self.typed[name] = text

    def get(self, variable):
        return self.send(formula=variable)

    # -- drawing
    def draw(self, c, item=None):
        if not self.value(c, "Visible", item) or c.kind == "Timer":
            return ""
        v = {p: self.value(c, p, item) for p in (
            "X", "Y", "Width", "Height", "Text", "Fill", "Color", "Size", "Align", "VerticalAlign", "FontWeight", "BorderThickness", "BorderColor", "DisplayMode", "PaddingLeft")}
        radius = self.value(c, "RadiusTopLeft", item) if "RadiusTopLeft" in c.props else 0
        off = v["DisplayMode"] == "Disabled" and c.kind == "Button"
        fill, color = (self.value(c, "DisabledFill", item), self.value(c, "DisabledColor", item)) if off else (v["Fill"], v["Color"])
        inner, text = "", "" if v["Text"] is None else (f"{v['Text']:g}" if isinstance(v["Text"], float) else str(v["Text"]))
        if c.kind == "TextInput" and not text:
            text, color = self.value(c, "HintText"), "#999"
        if c.kind == "Gallery":
            rows, (tw, th) = self.value(c, "Items") or [], (self.value(c, "TemplateWidth"), self.value(c, "TemplateHeight"))
            across, wrap = c.variant == "Horizontal", int(self.value(c, "WrapCount"))
            for i in range(len(rows)):
                x, y = (i * tw, 0) if across else (i % wrap * tw, i // wrap * th)
                if y < v["Height"]:
                    inner += f'<div style="position:absolute;left:{x}px;top:{y}px;width:{tw}px;height:{th}px">' + "".join(self.draw(k, i) for k in c.children) + "</div>"
        else:
            inner = "".join(self.draw(k, item) for k in c.children)
        align = {"Left": "flex-start", "Center": "center", "Right": "flex-end"}[v["Align"] if c.kind != "Button" or "Align" in c.props else "Center"]
        down = {"Top": "flex-start", "Middle": "center", "Bottom": "flex-end"}[v["VerticalAlign"]]
        weight = {"Normal": 400, "Semibold": 600, "Bold": 700}[v["FontWeight"]]
        pad = 10 if c.kind == "TextInput" else v["PaddingLeft"]
        return (f'<div title="{c.name}" style="position:absolute;box-sizing:border-box;overflow:hidden;left:{v["X"]}px;top:{v["Y"]}px;width:{v["Width"]}px;height:{v["Height"]}px;'
                f'background:{fill};color:{color};font-size:{v["Size"] * 4 / 3:.1f}px;font-weight:{weight};border:{v["BorderThickness"]}px solid {v["BorderColor"]};'
                f'border-radius:{radius}px;display:flex;justify-content:{align};align-items:{down};padding-left:{pad}px">'
                f'<span style="white-space:pre-wrap">{html.escape(text)}</span>{inner}</div>')

    def page(self):
        w, h = self.size
        body = "".join(self.draw(c) for c in self.screen.children)
        return (f'<!doctype html><meta charset="utf-8"><body style="margin:0;font-family:Segoe UI,sans-serif;line-height:1.25">'
                f'<div style="position:relative;width:{w}px;height:{h}px;overflow:hidden;background:{self.value(self.screen, "Fill")}">{body}</div>')
