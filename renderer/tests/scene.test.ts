import {test} from "node:test";
import assert from "node:assert/strict";
import fixture from "../../tasks/pelican_bicycle.scene.json";
import {validateScene} from "../src/compiler/SceneValidator";
import {makeTelemetry} from "../src/evaluation/telemetry";
import {distance} from "../src/rig/Transform";

test("validates schema and rejects dangerous or invalid fields", () => {
  validateScene(fixture);
  assert.throws(() => validateScene({...fixture, script: "eval(1)"}), /schema/);
  assert.throws(() => validateScene({...fixture, entities: [{...fixture.entities[0], asset_ref: "url"}]}), /schema/);
  assert.throws(() => validateScene({...fixture, motions: [{...fixture.motions[0], end: 192}]}), /time/);
  assert.throws(() => validateScene({...fixture, motions: [{...fixture.motions[0], target: {entity: "bike", part: "missing"}}]}), /part/);
});
test("fixture moves, rolls, seats and pedals for all 192 frames deterministically", () => {
  const scene = validateScene(fixture);
  const telemetry = makeTelemetry(scene, 42);
  assert.deepEqual(telemetry, makeTelemetry(scene, 42));
  assert.equal(telemetry.frames.length, 192);
  for (const {entities: [bike, bird]} of telemetry.frames) {
    assert.ok(distance(bird.anchors["foot-near"], bike.anchors["pedal-right"]) < 0.02);
    assert.ok(distance(bird.anchors["foot-far"], bike.anchors["pedal-left"]) < 0.02);
    assert.ok(distance(bird.anchors.pelvis, bike.anchors.seat) < 19);
    assert.ok(bird.bounds[0] >= 0 && bike.bounds[2] <= scene.canvas.width);
  }
  const first = telemetry.frames[0].entities[0];
  const last = telemetry.frames.at(-1)!.entities[0];
  assert.equal(last.position[0] - first.position[0], 797);
  assert.ok(Math.abs((last.angles.front_wheel ?? 0) - 797 / 75 * 180 / Math.PI) < 1e-9);
});
