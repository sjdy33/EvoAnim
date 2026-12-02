import assert from "node:assert/strict";
import {test} from "node:test";
import {getAsset} from "../src/rig/AssetRegistry";
import {RigEngine} from "../src/rig/RigEngine";
import {apply, distance, matrixFor, type Point} from "../src/rig/Transform";

const close = (a: Point, b: Point) => assert.ok(distance(a, b) < 1e-8, a + " != " + b);

test("pivot, root transforms, hierarchy, inverse and anchor queries", () => {
  const rig = new RigEngine(getAsset("bicycle.side.v1").manifest, {x: 20, y: 5, scale: 2});
  rig.set("crank", {rotation: 90});
  close(rig.anchor("pedal-right"), [376, 543]);
  close(rig.toLocal(rig.anchor("pedal-right"), "pedal-right"), [201, 246]);
  close(apply(matrixFor({rotation: 180}, [10, 5]), [12, 5]), [8, 5]);
});

test("independent head and wing constraints and two-bone leg", () => {
  const rig = new RigEngine(getAsset("pelican.side.v1").manifest);
  rig.set("head", {rotation: 99});
  rig.set("wing-near", {rotation: -99});
  assert.equal(rig.poses.get("head")?.rotation, 22);
  assert.equal(rig.poses.get("wing-near")?.rotation, -32);
  const target: Point = [173, 300];
  rig.solveLeg("near", target, 1);
  close(rig.anchor("foot-near"), target);
  close(rig.anchor("foot-far"), [138, 329]);
  rig.solveLeg("near", [900, 900], 1);
  assert.ok(distance(rig.anchor("foot-near"), rig.anchor("hip-near")) <= 147);
});
