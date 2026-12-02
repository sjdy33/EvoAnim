import Ajv2020 from "ajv/dist/2020.js";
import schema from "../../../schemas/scene.schema.json";
import {getAsset} from "../rig/AssetRegistry";
import type {Anchor, Entity, Placement, Scene} from "./types";

const check = new Ajv2020({allErrors: false, strict: false}).compile<Scene>(schema);

export function placementOrder(scene: Scene): Placement[] {
  const placements = new Map<string, Placement>();
  for (const rule of scene.constraints) {
    if (rule.type !== "pin" && rule.type !== "attach") continue;
    if (placements.has(rule.source.entity)) throw new Error("Multiple placements for " + rule.source.entity);
    placements.set(rule.source.entity, rule);
  }
  const sorted: Placement[] = [];
  const active = new Set<string>();
  const done = new Set<string>();
  function visit(id: string) {
    if (active.has(id)) throw new Error("Cyclic attachment: " + id);
    const placement = placements.get(id);
    if (!placement || done.has(id)) return;
    active.add(id);
    if (placement.type === "attach") visit(placement.destination.entity);
    active.delete(id);
    done.add(id);
    sorted.push(placement);
  }
  for (const id of placements.keys()) visit(id);
  return sorted;
}

export function validateScene(value: unknown): Scene {
  if (!check(value)) throw new Error("Scene schema: " + JSON.stringify(check.errors));
  const scene = value;
  const entities = new Map<string, Entity>();
  for (const entity of scene.entities) {
    if (entities.has(entity.id)) throw new Error("Duplicate entity: " + entity.id);
    entities.set(entity.id, entity);
  }
  function entity(id: string) {
    const result = entities.get(id);
    if (!result) throw new Error("Unknown entity: " + id);
    return result;
  }
  function anchor(ref: Anchor) {
    const manifest = getAsset(entity(ref.entity).asset_ref).manifest;
    if (!Object.hasOwn(manifest.anchors, ref.anchor)) throw new Error("Unknown anchor: " + ref.anchor);
  }
  const placements = new Set(placementOrder(scene).map((rule) => rule.source.entity));
  for (const motion of scene.motions) {
    const owner = entity(motion.target.entity);
    const part = motion.target.part;
    if (motion.end <= motion.start || motion.end >= scene.canvas.duration_frames) throw new Error("Invalid motion time");
    if (part && !Object.hasOwn(getAsset(owner.asset_ref).manifest.parts, part)) throw new Error("Unknown part: " + part);
    if (motion.type === "roll_with_translation" &&
      (owner.asset_ref !== "bicycle.side.v1" || (part !== "front-wheel" && part !== "rear-wheel") || placements.has(owner.id))) {
      throw new Error("Wheel roll requires a wheel on a freely moving bicycle");
    }
    if (motion.type === "pedal_cycle" && (owner.asset_ref !== "bicycle.side.v1" || part !== "crank")) {
      throw new Error("Pedal cycle requires the bicycle crank");
    }
    if (motion.type === "pose_cycle" || motion.type === "keyframe") {
      const first = motion.type === "pose_cycle" ? 0 : motion.start;
      const last = motion.type === "pose_cycle" ? motion.period : motion.end;
      if (motion.keys[0].frame !== first || motion.keys.at(-1)?.frame !== last ||
        motion.keys.some((key, i) => i > 0 && key.frame <= motion.keys[i - 1].frame)) {
        throw new Error("Keys must increase and span the animation");
      }
      if (motion.type === "pose_cycle" && motion.keys[0].value !== motion.keys.at(-1)?.value) {
        throw new Error("Pose cycle must end at its starting angle");
      }
      if (motion.type === "keyframe") {
        const [low, high] = motion.channel === "scale" ? [0.05, 5] :
          motion.channel === "rotation" ? [-36000, 36000] : [-8192, 8192];
        if (motion.keys.some((key) => key.value < low || key.value > high)) throw new Error("Invalid key value");
      }
    }
  }
  const ik = new Set<string>();
  for (const rule of scene.constraints) {
    if (rule.type === "attach" || rule.type === "pin") {
      anchor(rule.source);
      if (rule.type === "attach") anchor(rule.destination);
      continue;
    }
    if (entity(rule.rider).asset_ref !== "pelican.side.v1") throw new Error("IK needs a pelican");
    if (rule.type === "two_bone_ik") anchor(rule.destination);
    if (rule.type === "pedal_ik" && entity(rule.bicycle).asset_ref !== "bicycle.side.v1") {
      throw new Error("Pedal IK needs a bicycle");
    }
    for (const side of rule.type === "pedal_ik" ? ["near", "far"] : [rule.side]) {
      const leg = rule.rider + ":" + side;
      if (ik.has(leg)) throw new Error("Multiple IK constraints for " + leg);
      ik.add(leg);
    }
  }
  return scene;
}
