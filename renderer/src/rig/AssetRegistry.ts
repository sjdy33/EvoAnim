import generated from "../assets/generated.json";
import type {Joint} from "./Joint";
import type {Point} from "./Transform";

export type SvgNode = {tag: string; attrs: Record<string, string | undefined>; children: SvgNode[]};
export type Part = {id: string; parent: string | null; pivot: Point; z_index: number};
export type Manifest = {
  asset_id: string;
  version: string;
  viewBox: [number, number, number, number];
  parts: Record<string, Part>;
  joints: Record<string, Joint>;
  anchors: Record<string, {part: string; point: Point}>;
  supported_motions: string[];
};
type Asset = {manifest: Manifest; svg: SvgNode};

const registry = Object.fromEntries(
  Object.entries(generated).filter((entry) => "manifest" in entry[1]),
) as unknown as Record<string, Asset>;

export const assetIds = Object.keys(registry);
export const background = generated.promenade.svg as SvgNode;
export function getAsset(id: string): Asset {
  if (!Object.hasOwn(registry, id)) throw new Error("Unknown asset: " + id);
  return registry[id];
}
