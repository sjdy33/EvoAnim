import {cameraMatrix, compileScene} from "../compiler/compileScene";
import type {Scene} from "../compiler/types";
import type {RigEngine} from "../rig/RigEngine";
import {apply, multiply, type Matrix, type Point} from "../rig/Transform";

type Rect = [number, number, number, number];
const pelican: Record<string, Rect> = {
  body: [65, 144, 190, 215], neck: [136, 91, 195, 196], head: [147, 67, 217, 126],
  beak: [195, 82, 310, 112], "throat-pouch": [196, 93, 296, 132],
  "wing-far": [45, 140, 139, 185], "wing-near": [59, 149, 154, 205], tail: [31, 155, 101, 207],
  "upper-near": [109, 172, 176, 280], "upper-far": [110, 172, 172, 280],
  "lower-near": [125, 249, 175, 337], "lower-far": [129, 249, 170, 334],
  "foot-near": [124, 315, 176, 340], "foot-far": [124, 318, 174, 340],
};
const bicycle: Record<string, Rect> = {
  frame: [67, 147, 301, 254], handlebar: [238, 112, 281, 163], seat: [121, 130, 178, 167],
  chain: [62, 225, 200, 269], crank: [159, 227, 197, 265], "crank-arm": [150, 241, 206, 251],
  "pedal-left": [142, 243, 169, 256], "pedal-right": [188, 243, 215, 256],
};

function bounds(rig: RigEngine, projection: Matrix, bike: boolean): Rect {
  const corners: Point[] = [];
  for (const [part, [left, top, right, bottom]] of Object.entries(bike ? bicycle : pelican)) {
    const matrix = multiply(projection, rig.world(part));
    for (const point of [[left, top], [left, bottom], [right, top], [right, bottom]] as Point[]) {
      corners.push(apply(matrix, point));
    }
  }
  if (bike) {
    for (const part of ["front-wheel", "rear-wheel"]) {
      const matrix = multiply(projection, rig.world(part));
      const [x, y] = apply(matrix, rig.requirePart(part).pivot);
      const radius = 64.5 * Math.hypot(matrix[0], matrix[1]);
      corners.push([x - radius, y - radius], [x + radius, y + radius]);
    }
  }
  const xs = corners.map(([x]) => x);
  const ys = corners.map(([, y]) => y);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

export function makeTelemetry(scene: Scene, seed: number) {
  const compile = compileScene(scene);
  const camera = cameraMatrix(scene);
  return {
    version: "evoanim.telemetry.v1",
    seed,
    canvas: scene.canvas,
    constraints: scene.constraints,
    frames: Array.from({length: scene.canvas.duration_frames}, (_, frame) => ({
      frame,
      entities: compile(frame).map(({entity, rig}) => {
        const bike = entity.asset_ref === "bicycle.side.v1";
        const angle = (part: string) => rig.poses.get(part)?.rotation ?? 0;
        return {
          id: entity.id,
          asset_ref: entity.asset_ref,
          position: rig.toWorld([0, 0]),
          bounds: bounds(rig, camera, bike),
          anchors: Object.fromEntries(Object.keys(rig.manifest.anchors).map((name) => [name, rig.anchor(name)])),
          angles: bike ? {front_wheel: angle("front-wheel"), rear_wheel: angle("rear-wheel"), crank: angle("crank")} : {},
          transforms: Object.fromEntries(Object.keys(rig.manifest.parts).map((part) => [part, rig.world(part)])),
        };
      }),
    })),
  };
}
