// Turn the walkthrough's frames (demo/frames/*.png) into docs/assets/demo.gif.
// Pure JavaScript (pngjs + gifenc): no ffmpeg needed. Run from web/: node demo/make-gif.mjs
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";

import gifenc from "gifenc";
import { PNG } from "pngjs";

const { GIFEncoder, applyPalette, quantize } = gifenc;
const FRAMES = "demo/frames";
const OUT = "../docs/assets/demo.gif";
/** Output width; frames are 1280×800 and are scaled down by area averaging. */
const WIDTH = 960;
/** Hold time when a frame name carries none (NN.png); the walkthrough writes NN-<ms>.png. */
const HOLD_MS = 2600;

function scale(png, width) {
  const height = Math.round((png.height * width) / png.width);
  const out = new Uint8Array(width * height * 4);
  const fx = png.width / width;
  const fy = png.height / height;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const x0 = Math.floor(x * fx);
      const x1 = Math.max(x0 + 1, Math.floor((x + 1) * fx));
      const y0 = Math.floor(y * fy);
      const y1 = Math.max(y0 + 1, Math.floor((y + 1) * fy));
      const sum = [0, 0, 0, 0];
      for (let sy = y0; sy < y1; sy++) {
        for (let sx = x0; sx < x1; sx++) {
          const i = (sy * png.width + sx) * 4;
          for (let c = 0; c < 4; c++) sum[c] += png.data[i + c];
        }
      }
      const n = (x1 - x0) * (y1 - y0);
      const o = (y * width + x) * 4;
      for (let c = 0; c < 4; c++) out[o + c] = Math.round(sum[c] / n);
    }
  }
  return { data: out, width, height };
}

function holdOf(file) {
  const match = /-(\d+)\.png$/.exec(file);
  return match ? Number(match[1]) : HOLD_MS;
}

const files = readdirSync(FRAMES).filter((f) => f.endsWith(".png")).sort();
if (files.length === 0) throw new Error(`no frames in ${FRAMES}: run the walkthrough first`);
const gif = GIFEncoder();
for (const [index, file] of files.entries()) {
  const frame = scale(PNG.sync.read(readFileSync(`${FRAMES}/${file}`)), WIDTH);
  const palette = quantize(frame.data, 256);
  gif.writeFrame(applyPalette(frame.data, palette), frame.width, frame.height, {
    palette,
    delay: holdOf(file) + (index === 0 ? 600 : 0),
    repeat: 0,
  });
}
gif.finish();
writeFileSync(OUT, gif.bytes());
console.log(`${OUT}: ${files.length} frames, ${Math.round(statSync(OUT).size / 1024)} KiB`);
