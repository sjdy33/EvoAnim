import type {Manifest} from "./AssetRegistry";
import {twoBoneIK} from "./IK";
import {constrain} from "./Joint";
import {apply, degrees, invert, matrixFor, multiply, type Matrix, type Point, type Transform} from "./Transform";

export class RigEngine {
  root: Transform;
  readonly poses = new Map<string, Transform>();
  private readonly jointByPart;

  constructor(readonly manifest: Manifest, root: Transform = {}) {
    this.root = {...root};
    this.jointByPart = new Map(Object.values(manifest.joints).map((joint) => [joint.part, joint]));
  }

  set(part: string, update: Transform) {
    this.requirePart(part);
    const pose = {...this.poses.get(part), ...update};
    if (pose.rotation !== undefined) pose.rotation = constrain(pose.rotation, this.jointByPart.get(part));
    this.poses.set(part, pose);
  }

  requirePart(id: string) {
    if (!Object.hasOwn(this.manifest.parts, id)) throw new Error("Unknown part: " + id);
    return this.manifest.parts[id];
  }

  local(part: string): Matrix {
    return matrixFor(this.poses.get(part) ?? {}, this.requirePart(part).pivot);
  }

  world(part?: string): Matrix {
    if (!part) return matrixFor(this.root);
    return multiply(this.world(this.requirePart(part).parent ?? undefined), this.local(part));
  }

  toWorld(point: Point, part?: string): Point {
    return apply(this.world(part), point);
  }

  toLocal(point: Point, part?: string): Point {
    return apply(invert(this.world(part)), point);
  }

  anchor(name: string): Point {
    if (!Object.hasOwn(this.manifest.anchors, name)) throw new Error("Unknown anchor: " + name);
    const anchor = this.manifest.anchors[name];
    return this.toWorld(anchor.point, anchor.part);
  }

  pin(anchor: string, point: Point) {
    const current = this.anchor(anchor);
    this.root.x = (this.root.x ?? 0) + point[0] - current[0];
    this.root.y = (this.root.y ?? 0) + point[1] - current[1];
  }

  solveLeg(side: "near" | "far", target: Point, bend: 1 | -1) {
    const upperId = "upper-" + side;
    const lowerId = "lower-" + side;
    const footId = "foot-" + side;
    const upper = this.requirePart(upperId);
    const lower = this.requirePart(lowerId);
    const foot = this.requirePart(footId);
    const parent = upper.parent ?? undefined;
    const rotations = twoBoneIK(upper.pivot, lower.pivot, foot.pivot, this.toLocal(target, parent), bend);
    this.set(upperId, {x: 0, y: 0, scale: 1, rotation: rotations.upper});
    this.set(lowerId, {x: 0, y: 0, scale: 1, rotation: rotations.lower});
    const shin = this.world(lowerId);
    this.set(footId, {x: 0, y: 0, rotation: -degrees(Math.atan2(shin[1], shin[0]))});
  }
}
