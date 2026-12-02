import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {createHash} from "node:crypto";
import {mkdtemp, readFile, rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {fileURLToPath} from "node:url";
import {test} from "node:test";
import {ffmpegPath} from "../src/render";

function render(run: string, output: string) {
  const entry = fileURLToPath(new URL("../src/render.ts", import.meta.url));
  const cwd = fileURLToPath(new URL("../", import.meta.url));
  const result = execFileSync(process.execPath, ["--import", "tsx", entry, "--run-id", run, "--output", output],
    {cwd, encoding: "utf8", timeout: 120_000});
  return JSON.parse(result.trim()) as {video_path: string; telemetry_path: string; contact_sheet: string};
}

test("two Remotion renders have identical decoded frames, telemetry and contact sheets", {timeout: 300_000}, async () => {
  const directory = await mkdtemp(join(tmpdir(), "evoanim-render-"));
  try {
    const first = render("integration-a", join(directory, "a", "scene.mp4"));
    const second = render("integration-b", join(directory, "b", "scene.mp4"));
    const fingerprints = [first, second].map((render) => execFileSync(ffmpegPath(),
      ["-v", "error", "-i", render.video_path, "-f", "framemd5", "-"], {encoding: "utf8"}));
    const digest = (value: string | Buffer) => createHash("sha256").update(value).digest("hex");
    assert.equal(digest(fingerprints[0]), digest(fingerprints[1]));
    assert.equal(digest(await readFile(first.video_path)), digest(await readFile(second.video_path)));
    assert.match(fingerprints[0], /dimensions 0: 1280x720/);
    assert.match(fingerprints[0], /#tb 0: 1\/24/);
    assert.equal(fingerprints[0].split(/\r?\n/).filter((line) => /^0,/.test(line)).length, 192);
    assert.equal(digest(await readFile(first.telemetry_path)), digest(await readFile(second.telemetry_path)));
    assert.equal(digest(await readFile(first.contact_sheet)), digest(await readFile(second.contact_sheet)));
  } finally {
    await rm(directory, {recursive: true, force: true});
  }
});
