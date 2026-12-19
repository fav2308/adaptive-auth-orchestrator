// Turn the walkthrough's screen recording (demo/frames/*.jpg + frames.json) into
// docs/assets/demo.gif with ffmpeg (two passes: a palette from the whole clip, then the GIF).
// Run from web/ after the walkthrough: node demo/make-gif.mjs [frames dir] [output gif]
import { spawnSync } from "node:child_process";
import { readFileSync, statSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const FRAMES = process.argv[2] ?? "demo/frames/en-US-dark";
const OUT = process.argv[3] ?? "../docs/assets/demo.gif";
const FPS = 12;
const WIDTH = 960;
/** A frame never stays longer than this (waits for the network are not worth watching). */
const MAX_HOLD_S = 1.6;
/** The last frame stays this long before the GIF loops. */
const LAST_HOLD_S = 2.5;

if (spawnSync("ffmpeg", ["-version"]).status !== 0) {
  throw new Error("ffmpeg is needed: install it (apt install ffmpeg, brew install ffmpeg)");
}

const frames = JSON.parse(readFileSync(`${FRAMES}/frames.json`, "utf8"));
if (frames.length === 0) throw new Error(`no frames in ${FRAMES}: run the walkthrough first`);

// The concat demuxer shows each image for its duration: the time until the next repaint.
const lines = ["ffconcat version 1.0"];
frames.forEach((frame, index) => {
  const next = frames[index + 1];
  const hold = next ? Math.min(MAX_HOLD_S, Math.max(0.001, next.at - frame.at)) : LAST_HOLD_S;
  lines.push(`file '${resolve(FRAMES, frame.file)}'`, `duration ${hold.toFixed(3)}`);
});
// ffconcat ignores the duration of the very last entry: repeat it.
lines.push(`file '${resolve(FRAMES, frames.at(-1).file)}'`);
writeFileSync(`${FRAMES}/list.ffconcat`, `${lines.join("\n")}\n`);

const filter =
  `fps=${FPS},scale=${WIDTH}:-1:flags=lanczos,split[a][b];` +
  "[a]palettegen=max_colors=256:stats_mode=full[p];" +
  "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle";
const run = spawnSync(
  "ffmpeg",
  ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", `${FRAMES}/list.ffconcat`, "-vf", filter, "-loop", "0", OUT],
  { stdio: "inherit" },
);
if (run.status !== 0) throw new Error("ffmpeg failed");
console.log(`${OUT}: ${frames.length} recorded frames, ${Math.round(statSync(OUT).size / 1024)} KiB`);
