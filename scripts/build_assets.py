"""Compile repository SVGs and export standalone asset and rig previews."""
import argparse
from copy import deepcopy
import json
from math import acos, atan2, cos, degrees, hypot, sin
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
ASSETS = ["characters/pelican/pelican.svg", "vehicles/bicycle/bicycle.svg", "backgrounds/promenade.svg"]
TAGS = {"svg", "g", "path", "ellipse", "circle", "defs", "linearGradient", "stop", "pattern"}


def element(tag, **attrs):
    return ET.Element(f"{{{NS}}}{tag}", attrs)


def tree(node):
    tag = node.tag.removeprefix(f"{{{NS}}}")
    if tag not in TAGS or any(
        key.startswith("on") or key in {"href", "style"} or "://" in value
        for key, value in node.attrib.items()
    ):
        raise ValueError(f"Unsupported SVG element or attribute: {tag}")
    return {"tag": tag, "attrs": node.attrib, "children": [tree(child) for child in node]}


def verify(svg, manifest):
    found = {}

    def walk(node, parent=None):
        part = node.get("id")
        if part:
            if part in found or node.tag != f"{{{NS}}}g":
                raise ValueError(f"Duplicate ID or ID outside group: {part}")
            found[part] = parent
            parent = part
        for child in node:
            walk(child, parent)

    walk(svg)
    parts = manifest["parts"]
    if found != {key: part["parent"] for key, part in parts.items()}:
        raise ValueError("SVG nesting differs from manifest")
    if list(map(int, svg.attrib["viewBox"].split())) != manifest["viewBox"]:
        raise ValueError("SVG viewBox differs from manifest")
    for key, point in [(k, p["pivot"]) for k, p in parts.items()] + [
        (anchor["part"], anchor["point"]) for anchor in manifest["anchors"].values()
    ]:
        if key not in parts or len(point) != 2 or any(
            not 0 <= value <= maximum for value, maximum in zip(point, manifest["viewBox"][2:])
        ):
            raise ValueError(f"Invalid part or point: {key} {point}")
    for joint in manifest["joints"].values():
        if joint["part"] not in parts or not -180 <= joint["min"] <= joint["max"] <= 180:
            raise ValueError(f"Invalid joint: {joint}")


def svg_text(svg):
    return ET.tostring(svg, encoding="unicode") + "\n"


def draw_rig(svg, manifest):
    output = deepcopy(svg)
    overlay = element("g", stroke="#a73f61", fill="none")
    output.append(overlay)
    for part in manifest["parts"].values():
        x, y = map(str, part["pivot"])
        if part["parent"]:
            px, py = manifest["parts"][part["parent"]]["pivot"]
            overlay.append(element("path", d=f"M{px} {py}L{x} {y}", **{"stroke-dasharray": "3 2"}))
        overlay.append(element("circle", cx=x, cy=y, r="4", fill="#fff4d2"))
    for anchor in manifest["anchors"].values():
        x, y = map(str, anchor["point"])
        overlay.append(element("circle", cx=x, cy=y, r="2", fill="#2f766e", stroke="none"))
    return output


def assembly(pelican, bicycle, background):
    output = deepcopy(background)
    parent = element("g", transform="translate(358 185) scale(1.25)")
    output.append(parent)
    for source in (bicycle, pelican):
        group = element("g", **{k: v for k, v in source.attrib.items() if k != "viewBox"})
        group.extend(deepcopy(list(source)))
        parent.append(group)
    rider = parent[1]
    rider.set("transform", "translate(21 -64)")
    parts = {part.get("id"): part for part in rider.iter() if part.get("id")}
    upper, lower = hypot(29, 70), hypot(21, 68)
    for side, target in (("near", 201), ("far", 155)):
        dx, dy = target - 151, 246 - 127
        bend = acos((dx * dx + dy * dy - upper ** 2 - lower ** 2) / (2 * upper * lower))
        direction = atan2(dy, dx) - atan2(lower * sin(bend), upper + lower * cos(bend))
        hip = degrees(direction - atan2(70, 29))
        knee = degrees(bend + atan2(70, 29) - atan2(68, -21))
        for part, angle, x, y in (("upper", hip, 130, 191), ("lower", knee, 159, 261), ("foot", -hip-knee, 138, 329)):
            parts[f"{part}-{side}"].set("transform", f"rotate({angle:.4f} {x} {y})")
    return output


def build(check=False):
    compiled = {}
    outputs = {}
    parsed = []
    for source in ASSETS:
        path = ROOT / "assets" / source
        svg = ET.parse(path).getroot()
        parsed.append(svg)
        manifest_file = path.with_name("manifest.json")
        if manifest_file.exists():
            manifest = json.loads(manifest_file.read_text(encoding="utf8"))
            verify(svg, manifest)
            compiled[manifest["asset_id"]] = {"svg": tree(svg), "manifest": manifest}
            outputs[f"assets/previews/{path.stem}_preview.svg"] = svg_text(svg)
            outputs[f"assets/previews/{path.stem}_rig_preview.svg"] = svg_text(draw_rig(svg, manifest))
        else:
            compiled[path.stem] = {"svg": tree(svg)}
    outputs["assets/previews/assembly_preview.svg"] = svg_text(assembly(*parsed))
    outputs["renderer/src/assets/generated.json"] = json.dumps(compiled, indent=2) + "\n"
    for name, contents in outputs.items():
        path = ROOT / name
        if check:
            if not path.exists() or path.read_text(encoding="utf8") != contents:
                raise ValueError(f"Stale generated file: {name}")
        else:
            path.write_text(contents, encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    build(parser.parse_args().check)
