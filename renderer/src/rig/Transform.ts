export type Point = [number, number];
export type Matrix = [number, number, number, number, number, number];
export type Transform = {x?: number; y?: number; rotation?: number; scale?: number};
export const identity: Matrix = [1, 0, 0, 1, 0, 0];
export const radians = (degrees: number) => degrees * Math.PI / 180;
export const degrees = (angle: number) => angle * 180 / Math.PI;
export const distance = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]);

export function multiply(a: Matrix, b: Matrix): Matrix {
  return [
    a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1],
    a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
    a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5],
  ];
}

export function apply(m: Matrix, [x, y]: Point): Point {
  return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
}

export function invert([a, b, c, d, x, y]: Matrix): Matrix {
  const det = a * d - b * c;
  if (Math.abs(det) < 1e-12) throw new Error("Singular transform");
  return [d / det, -b / det, -c / det, a / det, (c * y - d * x) / det, (b * x - a * y) / det];
}

export function matrixFor({x = 0, y = 0, rotation = 0, scale = 1}: Transform, [px, py]: Point = [0, 0]): Matrix {
  const angle = radians(rotation);
  const cos = Math.cos(angle) * scale;
  const sin = Math.sin(angle) * scale;
  return [cos, sin, -sin, cos, x + px - cos * px + sin * py, y + py - sin * px - cos * py];
}
