import {createElement, type ReactElement} from "react";
import type {SvgNode} from "../rig/AssetRegistry";
import type {RigEngine} from "../rig/RigEngine";

export function drawSvg(node: SvgNode, rig?: RigEngine, key = "root"): ReactElement {
  const attrs: Record<string, string | undefined> = {key};
  for (const [name, value] of Object.entries(node.attrs)) {
    attrs[name.replace(/-([a-z])/g, (_, ch: string) => ch.toUpperCase())] = value;
  }
  const id = node.attrs.id;
  if (rig && id && Object.hasOwn(rig.manifest.parts, id)) {
    attrs.transform = "matrix(" + rig.local(id).join(" ") + ")";
    attrs.id = undefined;
    attrs["data-part"] = id;
  }
  if (node.tag === "svg" && rig) delete attrs.viewBox;
  return createElement(node.tag === "svg" && rig ? "g" : node.tag, attrs,
    ...node.children.map((child, index) => drawSvg(child, rig, String(index))));
}

export function SvgAsset({svg, rig}: {svg: SvgNode; rig: RigEngine}) {
  return <g transform={"matrix(" + rig.world().join(" ") + ")"}>{drawSvg(svg, rig)}</g>;
}
