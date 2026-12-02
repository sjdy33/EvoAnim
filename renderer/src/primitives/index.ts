import type {Ease, Key, Motion} from "../compiler/types";
import {clamp} from "../rig/Joint";
import {degrees, distance, radians, type Point} from "../rig/Transform";

const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const smooth = (t: number, ease?: Ease) => ease === "smooth" ? t * t * (3 - 2 * t) : t;
export const progress = (frame: number, start: number, end: number, ease?: Ease) =>
  smooth(clamp((frame - start) / (end - start), 0, 1), ease);
export const translate = (from: Point, to: Point, t: number): Point =>
  [lerp(from[0], to[0], t), lerp(from[1], to[1], t)];
export const rotate = lerp;
export const scale = lerp;
export const oscillate = (amplitude: number, period: number, elapsed: number, phase = 0) =>
  amplitude * Math.sin(2 * Math.PI * elapsed / period + radians(phase));
export const rollWithTranslation = (displacement: number, radius: number, initial = 0) =>
  initial + degrees(displacement / radius);
export const pedalCycle = (period: number, elapsed: number, phase = 0) => phase + 360 * elapsed / period;
export const attach = (destination: Point, offset: Point = [0, 0]): Point =>
  [destination[0] + offset[0], destination[1] + offset[1]];

export function keyframe(keys: Key[], frame: number, ease?: Ease): number {
  const index = keys.findIndex((key) => key.frame >= frame);
  if (index === 0) return keys[0].value;
  if (index < 0) return keys[keys.length - 1].value;
  const left = keys[index - 1];
  const right = keys[index];
  return lerp(left.value, right.value, progress(frame, left.frame, right.frame, ease));
}

export const poseCycle = (keys: Key[], elapsed: number, period: number) => keyframe(keys, elapsed % period);

export function followPath(points: Point[], t: number): Point {
  const lengths = points.slice(1).map((point, i) => distance(points[i], point));
  let remaining = t * lengths.reduce((total, length) => total + length, 0);
  for (const [i, length] of lengths.entries()) {
    if (length && remaining <= length) return translate(points[i], points[i + 1], remaining / length);
    remaining -= length;
  }
  return points[points.length - 1];
}

export function sample(motion: Exclude<Motion, {type: "roll_with_translation"}>, frame: number) {
  const at = clamp(frame, motion.start, motion.end);
  const elapsed = at - motion.start;
  switch (motion.type) {
    case "translate": {
      const [x, y] = translate(motion.from, motion.to, progress(at, motion.start, motion.end, motion.ease));
      return {x, y};
    }
    case "follow_path": {
      const [x, y] = followPath(motion.points, progress(at, motion.start, motion.end, motion.ease));
      return {x, y};
    }
    case "rotate": return {rotation: rotate(motion.from, motion.to, progress(at, motion.start, motion.end, motion.ease))};
    case "scale": return {scale: scale(motion.from, motion.to, progress(at, motion.start, motion.end, motion.ease))};
    case "oscillate": return {[motion.channel]: oscillate(motion.amplitude, motion.period, elapsed, motion.phase)};
    case "keyframe": return {[motion.channel]: keyframe(motion.keys, at, motion.ease)};
    case "pose_cycle": return {rotation: poseCycle(motion.keys, elapsed, motion.period)};
    case "pedal_cycle": return {rotation: pedalCycle(motion.period, elapsed, motion.phase)};
  }
}
