import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { PNG } from "pngjs";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const assets = join(root, "assets", "branding");
await mkdir(assets, { recursive: true });

const COLORS = {
  green: [18, 59, 42, 255], orange: [240, 122, 43, 255],
  cream: [247, 244, 240, 255], white: [255, 255, 255, 255], transparent: [0, 0, 0, 0],
};

function distanceToSegment(px, py, ax, ay, bx, by) {
  const dx = bx - ax; const dy = by - ay; const length = dx * dx + dy * dy;
  const t = length ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / length)) : 0;
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

function routePoints() {
  const points = [];
  for (let index = 0; index <= 36; index += 1) {
    const t = index / 36; const mt = 1 - t;
    points.push([
      mt ** 3 * 270 + 3 * mt ** 2 * t * 276 + 3 * mt * t ** 2 * 326 + t ** 3 * 448,
      mt ** 3 * 334 + 3 * mt ** 2 * t * 480 + 3 * mt * t ** 2 * 590 + t ** 3 * 680,
    ]);
  }
  return points;
}

const ROUTE_POINTS = routePoints();

function insidePolyline(x, y, points, width) {
  for (let index = 1; index < points.length; index += 1) {
    if (distanceToSegment(x, y, ...points[index - 1], ...points[index]) <= width / 2) return true;
  }
  return false;
}

function insideRoundedRect(x, y, left, top, width, height, radius) {
  const right = left + width; const bottom = top + height;
  if (x >= left + radius && x <= right - radius && y >= top && y <= bottom) return true;
  if (y >= top + radius && y <= bottom - radius && x >= left && x <= right) return true;
  const cx = x < left + radius ? left + radius : right - radius;
  const cy = y < top + radius ? top + radius : bottom - radius;
  return Math.hypot(x - cx, y - cy) <= radius;
}

function markColor(x, y, monochrome = false) {
  const primary = monochrome ? COLORS.white : COLORS.cream;
  const accent = monochrome ? COLORS.white : COLORS.orange;
  if (Math.hypot(x - 270, y - 334) <= 52) return primary;
  if (x >= 220 && x <= 500 && y >= 290 && y <= 730 && insidePolyline(x, y, ROUTE_POINTS, 76)) return primary;
  if (x >= 330 && x <= 810 && y >= 290 && y <= 730 && insidePolyline(x, y, [[382, 570], [474, 674], [758, 344]], 94)) return accent;
  return null;
}

function render(size, mode) {
  const scale = 2; const high = size * scale;
  const source = new PNG({ width: high, height: high });
  const markScale = mode === "adaptive" ? 0.72 : mode === "notification" ? 0.88 : mode === "splash" ? 0.46 : 1;
  const offset = (1024 - 1024 * markScale) / 2;
  for (let y = 0; y < high; y += 1) {
    for (let x = 0; x < high; x += 1) {
      const ux = (x + 0.5) / high * 1024; const uy = (y + 0.5) / high * 1024;
      let color = mode === "icon" ? COLORS.green : COLORS.transparent;
      let localX = (ux - offset) / markScale; let localY = (uy - offset) / markScale;
      if (mode === "splash") {
        const box = 470; const left = (1024 - box) / 2;
        if (insideRoundedRect(ux, uy, left, left, box, box, 104)) {
          color = COLORS.green; localX = (ux - left) / box * 1024; localY = (uy - left) / box * 1024;
        }
      }
      const mark = markColor(localX, localY, mode === "notification" || mode === "monochrome");
      if (mark && (mode !== "splash" || color === COLORS.green)) color = mark;
      const position = (y * high + x) * 4;
      for (let channel = 0; channel < 4; channel += 1) source.data[position + channel] = color[channel];
    }
  }
  const output = new PNG({ width: size, height: size });
  for (let y = 0; y < size; y += 1) for (let x = 0; x < size; x += 1) {
    const sums = [0, 0, 0, 0];
    for (let sy = 0; sy < scale; sy += 1) for (let sx = 0; sx < scale; sx += 1) {
      const sourcePosition = ((y * scale + sy) * high + x * scale + sx) * 4;
      for (let channel = 0; channel < 4; channel += 1) sums[channel] += source.data[sourcePosition + channel];
    }
    const outputPosition = (y * size + x) * 4;
    for (let channel = 0; channel < 4; channel += 1) output.data[outputPosition + channel] = Math.round(sums[channel] / 4);
  }
  return PNG.sync.write(output);
}

for (const [name, size, mode] of [
  ["icon.png", 1024, "icon"], ["adaptive-icon.png", 1024, "adaptive"],
  ["monochrome-icon.png", 432, "monochrome"], ["notification-icon.png", 96, "notification"],
  ["splash.png", 1024, "splash"], ["favicon.png", 64, "icon"],
]) await writeFile(join(assets, name), render(size, mode));
