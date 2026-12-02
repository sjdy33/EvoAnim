import {clamp} from "./Joint";
import {degrees, distance, type Point} from "./Transform";

export function twoBoneIK(hip: Point, knee: Point, foot: Point, target: Point, bend: 1 | -1) {
  const upper = distance(hip, knee);
  const lower = distance(knee, foot);
  if (!upper || !lower) throw new Error("IK needs two nonzero bones");
  const dx = target[0] - hip[0];
  const dy = target[1] - hip[1];
  const radius = clamp(Math.hypot(dx, dy), Math.abs(upper - lower) + 1e-9, upper + lower);
  const relative = bend * Math.acos(clamp((radius ** 2 - upper ** 2 - lower ** 2) / (2 * upper * lower), -1, 1));
  const angle = Math.atan2(dy, dx) - Math.atan2(lower * Math.sin(relative), upper + lower * Math.cos(relative));
  const restUpper = Math.atan2(knee[1] - hip[1], knee[0] - hip[0]);
  const restLower = Math.atan2(foot[1] - knee[1], foot[0] - knee[0]);
  return {upper: degrees(angle - restUpper), lower: degrees(relative + restUpper - restLower)};
}
