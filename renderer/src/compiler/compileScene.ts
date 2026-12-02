import {attach, rollWithTranslation, sample} from "../primitives";
import {getAsset} from "../rig/AssetRegistry";
import {RigEngine} from "../rig/RigEngine";
import {clamp} from "../rig/Joint";
import {matrixFor, type Point, type Transform} from "../rig/Transform";
import {placementOrder} from "./SceneValidator";
import type {Anchor, Entity, Motion, Scene} from "./types";

export type FrameEntity = {entity: Entity; rig: RigEngine};
type Channel = keyof Transform;

export function cameraMatrix(scene: Scene) {
  return matrixFor({x: scene.camera.x, y: scene.camera.y, scale: scene.camera.zoom},
    [scene.canvas.width / 2, scene.canvas.height / 2]);
}

export function compileScene(scene: Scene) {
  const sorted = [...scene.entities].sort((a, b) => a.z_index - b.z_index);
  const placements = placementOrder(scene);
  const byEntity = new Map(sorted.map((entity) => [entity.id, scene.motions.filter((motion) => motion.target.entity === entity.id)]));

  function runMotions(rig: RigEngine, motions: Motion[], frame: number, rootOnly = false) {
    const additions: Transform = {};
    for (const motion of motions) {
      const part = motion.target.part;
      if (motion.type === "roll_with_translation" || (part && rootOnly) || frame < motion.start) continue;
      const values = sample(motion, frame);
      const current = part ? rig.poses.get(part) ?? {} : rig.root;
      if (motion.type === "oscillate") {
        const channel = motion.channel;
        const offset = values[channel] ?? 0;
        values[channel] = (current[channel] ?? 0) + offset;
        if (!part) additions[channel] = (additions[channel] ?? 0) + offset;
      } else if (!part) {
        for (const key of Object.keys(values) as Channel[]) delete additions[key];
      }
      if (part) rig.set(part, values);
      else Object.assign(rig.root, values);
      if (motion.type === "pedal_cycle") {
        for (const pedal of ["pedal-left", "pedal-right"]) rig.set(pedal, {rotation: -(values.rotation ?? 0)});
      }
    }
    return additions;
  }

  function rootXAt(entity: Entity, motions: Motion[], frame: number) {
    const rig = new RigEngine(getAsset(entity.asset_ref).manifest, entity.transform);
    runMotions(rig, motions, frame, true);
    return rig.root.x ?? 0;
  }

  return (frame: number): FrameEntity[] => {
    const rigs = new Map<string, RigEngine>();
    const offsets = new Map<string, Transform>();
    for (const entity of sorted) {
      const rig = new RigEngine(getAsset(entity.asset_ref).manifest, entity.transform);
      const motions = byEntity.get(entity.id)!;
      rigs.set(entity.id, rig);
      offsets.set(entity.id, runMotions(rig, motions, frame));
      for (const motion of motions) {
        if (motion.type !== "roll_with_translation" || frame < motion.start) continue;
        const leader = clamp(frame, motion.start, motion.end);
        const displacement = rootXAt(entity, motions, leader) - rootXAt(entity, motions, motion.start);
        rig.set(motion.target.part!, {
          rotation: rollWithTranslation(displacement, motion.radius * (rig.root.scale ?? 1), motion.initial),
        });
      }
    }
    const anchor = (ref: Anchor): Point => rigs.get(ref.entity)!.anchor(ref.anchor);
    for (const rule of placements) {
      const root = rigs.get(rule.source.entity)!;
      const point = rule.type === "pin" ? rule.point : attach(anchor(rule.destination), rule.offset);
      if (rule.type === "attach") {
        const {x = 0, y = 0} = offsets.get(rule.source.entity)!;
        point[0] += x;
        point[1] += y;
      }
      root.pin(rule.source.anchor, point);
    }
    for (const rule of scene.constraints) {
      if (rule.type === "two_bone_ik") {
        rigs.get(rule.rider)!.solveLeg(rule.side, anchor(rule.destination), rule.bend ?? 1);
      } else if (rule.type === "pedal_ik") {
        const bike = rigs.get(rule.bicycle)!;
        const rider = rigs.get(rule.rider)!;
        rider.solveLeg("near", bike.anchor("pedal-right"), rule.bend ?? 1);
        rider.solveLeg("far", bike.anchor("pedal-left"), rule.bend ?? 1);
      }
    }
    return sorted.map((entity) => ({entity, rig: rigs.get(entity.id)!}));
  };
}
