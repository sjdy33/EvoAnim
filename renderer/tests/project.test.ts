import assert from "node:assert/strict";
import {test} from "node:test";
import config from "../package.json";

test("Remotion packages use one version", () => {
  for (const [name, version] of Object.entries(config.dependencies)) {
    if (name.startsWith("@remotion/")) assert.equal(version, config.dependencies.remotion);
  }
});
