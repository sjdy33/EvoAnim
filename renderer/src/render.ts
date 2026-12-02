import {bundle} from "@remotion/bundler";
import {renderFrames, selectComposition} from "@remotion/renderer";
import {createHash} from "node:crypto";
import {existsSync, writeFileSync} from "node:fs";
import {mkdir, mkdtemp, readFile, readdir, rename, rm, writeFile} from "node:fs/promises";
import {execFileSync} from "node:child_process";
import {dirname, join, resolve} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";
import {parseArgs} from "node:util";
import {parseScene} from "./compiler/SceneParser";
import {validateScene} from "./compiler/SceneValidator";
import type {Scene} from "./compiler/types";
import {makeTelemetry} from "./evaluation/telemetry";

const renderer = fileURLToPath(new URL("../", import.meta.url));
const root = resolve(renderer, "..");
const build = join(renderer, "build");

async function hashSources(hash: ReturnType<typeof createHash>, directory: string) {
  for (const entry of (await readdir(directory, {withFileTypes: true})).sort((a, b) => a.name.localeCompare(b.name))) {
    const path = join(directory, entry.name);
    hash.update(entry.name);
    if (entry.isDirectory()) await hashSources(hash, path);
    else hash.update(await readFile(path));
  }
}

async function bundleForRender() {
  const hash = createHash("sha256");
  await hashSources(hash, join(renderer, "src"));
  for (const name of ["schemas/scene.schema.json", "tasks/pelican_bicycle.scene.json", "renderer/package-lock.json"]) {
    hash.update(await readFile(join(root, name)));
  }
  const output = join(build, hash.digest("hex").slice(0, 24));
  if (existsSync(join(output, "index.html"))) return output;
  await mkdir(build, {recursive: true});
  const temp = await mkdtemp(join(build, "bundle-"));
  try {
    await bundle({entryPoint: join(renderer, "src/index.tsx"), outDir: temp});
    try {
      await rename(temp, output);
    } catch (error) {
      if (!existsSync(join(output, "index.html"))) throw error;
    }
    return output;
  } finally {
    await rm(temp, {recursive: true, force: true});
  }
}

export function ffmpegPath() {
  if (process.env.FFMPEG_PATH) return process.env.FFMPEG_PATH;
  const python = join(root, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
  if (existsSync(python)) {
    try {
      return execFileSync(python, ["-c", "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"], {encoding: "utf8", stdio: ["ignore", "pipe", "ignore"]}).trim();
    } catch { /* Allow a system FFmpeg even if the Python setup is partial. */ }
  }
  return "ffmpeg";
}

export type RenderOptions = {output?: string; seed?: number; concurrency?: number; contactFrames?: number};

export async function renderScene(input: Scene, run_id: string, options: RenderOptions = {}) {
  const scene = validateScene(input);
  if (!/^[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}$/.test(run_id)) throw new Error("Invalid run ID");
  const started = Date.now();
  const seed = options.seed ?? 42;
  const concurrency = options.concurrency ?? 2;
  const count = options.contactFrames ?? 9;
  if (!Number.isSafeInteger(seed) || Math.abs(seed) > 2 ** 31 - 1) throw new Error("Invalid seed");
  if (!Number.isInteger(concurrency) || concurrency < 1 || concurrency > 16) throw new Error("Invalid concurrency");
  if (!Number.isInteger(count) || count < 2 || count > 16) throw new Error("Invalid contact frame count");
  const video = resolve(options.output ?? join(root, "runs", run_id, "video.mp4"));
  const directory = dirname(video);
  await mkdir(directory, {recursive: true});
  const staging = await mkdtemp(join(directory, ".render-"));
  const sheet = join(directory, "contact_sheet.png");
  const telemetry = join(directory, "telemetry.json");
  try {
    const serveUrl = await bundleForRender();
    const inputProps = {scene, seed};
    const browserExecutable = process.env.BROWSER_EXECUTABLE || undefined;
    // A fixed software rasterizer also avoids driver-dependent differences between SVG captures.
    const chromiumOptions = {gl: "swangle"} as const;
    const composition = await selectComposition({serveUrl, id: "EvoAnim", inputProps, browserExecutable, chromiumOptions});
    // Finish and order all lossless frames before encoding. Encoder lookahead can
    // otherwise depend on when concurrent screenshot workers finish.
    await renderFrames({
      serveUrl, composition, inputProps, browserExecutable, chromiumOptions, concurrency, imageFormat: "png", muted: true,
      outputDir: null, onStart: () => undefined, onFrameUpdate: () => undefined,
      onFrameBuffer: (bytes, frame) => writeFileSync(join(staging, `frame-${String(frame).padStart(4, "0")}.png`), bytes),
    });
    const temporaryVideo = join(staging, "video.mp4");
    const ffmpeg = ffmpegPath();
    execFileSync(ffmpeg, ["-loglevel", "error", "-y", "-framerate", String(scene.canvas.fps), "-start_number", "0",
      "-i", join(staging, "frame-%04d.png"), "-filter_threads", "1", "-threads:v", "1",
      "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-an",
      "-fflags", "+bitexact", "-flags:v", "+bitexact", "-map_metadata", "-1", "-movflags", "+faststart",
      "-frames:v", String(scene.canvas.duration_frames), temporaryVideo], {windowsHide: true});
    const frameCount = Math.min(count, scene.canvas.duration_frames);
    const frames = Array.from({length: frameCount}, (_, i) =>
      Math.round(i * (scene.canvas.duration_frames - 1) / (frameCount - 1)));
    const select = frames.map((frame) => `eq(n\\,${frame})`).join("+");
    const columns = 3;
    const rows = Math.ceil(frameCount / columns);
    const filter = `select=${select},scale=320:-2,tile=${columns}x${rows}:nb_frames=${frameCount}:padding=6:margin=6:color=0xf5eed8`;
    execFileSync(ffmpeg, ["-loglevel", "error", "-y", "-i", temporaryVideo, "-vf", filter,
      "-frames:v", "1", "-threads", "1", join(staging, "contact_sheet.png")], {windowsHide: true});
    await writeFile(join(staging, "telemetry.json"), JSON.stringify(makeTelemetry(scene, seed)));
    await rename(join(staging, "contact_sheet.png"), sheet);
    await rename(join(staging, "telemetry.json"), telemetry);
    await rename(temporaryVideo, video);
    return {run_id, video_path: video, contact_sheet: sheet, telemetry_path: telemetry,
      render_success: true, render_time_ms: Date.now() - started};
  } finally {
    await rm(staging, {recursive: true, force: true});
  }
}

async function main() {
  const {values} = parseArgs({options: {
    scene: {type: "string"}, output: {type: "string"}, "run-id": {type: "string"},
    seed: {type: "string"}, concurrency: {type: "string"}, "contact-frames": {type: "string"},
  }});
  const source = values.scene ?? join(root, "tasks/pelican_bicycle.scene.json");
  const scene = parseScene(await readFile(source, "utf8"));
  const receipt = await renderScene(scene, values["run-id"] ?? "demo", {output: values.output,
    seed: values.seed === undefined ? undefined : Number(values.seed),
    concurrency: values.concurrency === undefined ? undefined : Number(values.concurrency),
    contactFrames: values["contact-frames"] === undefined ? undefined : Number(values["contact-frames"])});
  await new Promise<void>((resolve, reject) => {
    process.stdout.write(JSON.stringify(receipt) + "\n", (error) => error ? reject(error) : resolve());
  });
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  void main().then(
    () => process.exit(0),
    (error: unknown) => {
      const message = error instanceof Error ? error.stack ?? error.message : String(error);
      process.stderr.write(message + "\n", () => process.exit(1));
    },
  );
}
