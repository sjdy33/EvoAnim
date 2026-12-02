import {test} from "node:test";
import assert from "node:assert/strict";
import {attach, followPath, keyframe, oscillate, pedalCycle, poseCycle, progress, rollWithTranslation, rotate, scale, translate} from "../src/primitives";

test("translate, rotate, scale and clamped easing", () => {
  assert.deepEqual(translate([0, 0], [20, 40], 0.5), [10, 20]);
  assert.equal(rotate(-90, 90, 0.75), 45);
  assert.equal(scale(1, 3, 0.5), 2);
  assert.equal(progress(99, 10, 20, "smooth"), 1);
});
test("roll with displacement, pedal cycle and bounded oscillation", () => {
  assert.ok(Math.abs(rollWithTranslation(2 * Math.PI * 60, 60) - 360) < 1e-9);
  assert.equal(pedalCycle(24, 18, 10), 280);
  assert.equal(oscillate(3, 24, 6), 3);
  for (let i = 0; i < 96; i++) assert.ok(Math.abs(oscillate(3, 24, i, 19)) <= 3);
});
test("keyframe, path, cycle and attach", () => {
  const keys = [{frame: 0, value: 2}, {frame: 10, value: 12}, {frame: 20, value: 2}];
  assert.equal(keyframe(keys, 5), 7);
  assert.equal(poseCycle(keys, 25, 20), 7);
  assert.deepEqual(followPath([[0, 0], [10, 0], [10, 30]], 0.5), [10, 10]);
  assert.deepEqual(attach([12, 30], [-2, 3]), [10, 33]);
});
