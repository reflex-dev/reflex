// Draws the waveforms of a deck's display on canvas, from the analysis of the
// decoded audio: each bar coloured by the energy of its low, mid and high band.

const LOW = [245, 178, 222];
const MID = [132, 220, 236];
const HIGH = [240, 220, 132];
const DECK_COLOR = { 1: "#f2b0de", 2: "#b3bdf5" };

/**
 * The colour of a bucket, by its bands.
 * @param {number} l Low.
 * @param {number} m Mid.
 * @param {number} h High.
 * @param {number} alpha Opacity.
 * @returns {string} The colour.
 */
function color(l, m, h, alpha) {
  const s = l + m * 1.4 + h * 1.8 + 1e-6;
  const wl = l / s;
  const wm = (m * 1.4) / s;
  const wh = (h * 1.8) / s;
  const c = (i) => Math.round(LOW[i] * wl + MID[i] * wm + HIGH[i] * wh);
  return `rgba(${c(0)},${c(1)},${c(2)},${alpha})`;
}

/**
 * Size a canvas to its box at the device's pixel ratio.
 * @param {HTMLCanvasElement} canvas The canvas.
 * @returns {CanvasRenderingContext2D|null} Its context, or null while it has no size.
 */
function fit(canvas) {
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const w = Math.round(canvas.clientWidth * ratio);
  const h = Math.round(canvas.clientHeight * ratio);
  if (!w || !h) return null;
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  return canvas.getContext("2d");
}

/**
 * Draw the whole track once, small, for the overview.
 * @param {object} a The analysis.
 * @returns {HTMLCanvasElement} An offscreen canvas.
 */
export function renderOverview(a) {
  const width = 1200;
  const height = 64;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const g = canvas.getContext("2d");
  const per = a.low.length / width;
  for (let x = 0; x < width; x++) {
    let l = 0;
    let m = 0;
    let h = 0;
    const end = Math.min(a.low.length, Math.floor((x + 1) * per));
    for (let i = Math.floor(x * per); i < end; i++) {
      l = Math.max(l, a.low[i]);
      m = Math.max(m, a.mid[i]);
      h = Math.max(h, a.high[i]);
    }
    const amp = Math.min(1, Math.sqrt(l + m + h) * 0.85);
    const y = amp * height * 0.5;
    g.fillStyle = color(l, m, h, 1);
    g.fillRect(x, height / 2 - y, 1, Math.max(1, y * 2));
  }
  return canvas;
}

/**
 * Draw the overview: the track, what has played dimmed, cues, the loop and the playhead.
 * @param {HTMLCanvasElement} canvas The canvas.
 * @param {object} deck The deck.
 * @param {number} t Where it is, in seconds.
 */
export function drawOverview(canvas, deck, t) {
  const g = fit(canvas);
  if (!g) return;
  const { width: w, height: h } = canvas;
  g.clearRect(0, 0, w, h);
  const a = deck.analysis;
  if (!a || !deck.overview) return;
  const x = (t / a.duration) * w;
  g.drawImage(deck.overview, 0, 0, w, h);
  g.fillStyle = "rgba(20,20,24,0.55)";
  g.fillRect(0, 0, x, h);
  const loop = deck.loop;
  if (loop.on && loop.end !== null) {
    g.fillStyle = "rgba(132,220,236,0.25)";
    g.fillRect((loop.start / a.duration) * w, 0, ((loop.end - loop.start) / a.duration) * w, h);
  }
  g.fillStyle = "#e0b070";
  g.fillRect(Math.round((deck.cue / a.duration) * w), 0, 2, h);
  g.fillStyle = DECK_COLOR[deck.n];
  for (const c of deck.hot) if (c !== null) g.fillRect(Math.round((c / a.duration) * w) - 1, 0, 3, h * 0.35);
  g.fillStyle = "#ffffff";
  g.fillRect(Math.round(x) - 1, 0, 2, h);
}

/**
 * Draw the zoomed waveform: a few seconds around the playhead, which stays in
 * the middle, with the beat grid.
 * @param {HTMLCanvasElement} canvas The canvas.
 * @param {object} deck The deck.
 * @param {number} t Where it is, in seconds.
 */
export function drawZoom(canvas, deck, t) {
  const g = fit(canvas);
  if (!g) return;
  const { width: w, height: h } = canvas;
  g.clearRect(0, 0, w, h);
  const a = deck.analysis;
  const mid = w / 2;
  const seconds = 6;
  const pxPerSec = w / seconds;
  const ratio = canvas.width / Math.max(1, canvas.clientWidth);
  if (a) {
    // The beat grid, bars brighter.
    if (a.bpm) {
      const len = 60 / a.bpm;
      const first = a.firstBeat + deck.gridOffset;
      let k = Math.ceil((t - seconds / 2 - first) / len);
      for (;; k++) {
        const bt = first + k * len;
        const x = mid + (bt - t) * pxPerSec;
        if (x > w) break;
        if (bt < 0) continue;
        const bar = ((k % 4) + 4) % 4 === 0;
        g.fillStyle = bar ? (deck.grid ? "rgba(255,255,255,0.4)" : "rgba(255,255,255,0.14)") : deck.grid ? "rgba(255,255,255,0.18)" : "rgba(255,255,255,0.05)";
        g.fillRect(Math.round(x), 0, bar ? 1.5 * ratio : ratio, h);
      }
    }
    const loop = deck.loop;
    if (loop.on && loop.end !== null) {
      g.fillStyle = "rgba(132,220,236,0.16)";
      g.fillRect(mid + (loop.start - t) * pxPerSec, 0, (loop.end - loop.start) * pxPerSec, h);
    }
    const bucketsPerSec = a.sr / a.bucket;
    const barW = 2 * ratio;
    for (let x = 0; x < w; x += barW) {
      const time = t + (x - mid) / pxPerSec;
      if (time < 0 || time > a.duration) continue;
      const i0 = Math.floor(time * bucketsPerSec);
      const i1 = Math.max(i0 + 1, Math.floor((time + barW / pxPerSec) * bucketsPerSec));
      let l = 0;
      let m = 0;
      let hi = 0;
      for (let i = i0; i < i1 && i < a.low.length; i++) {
        l = Math.max(l, a.low[i]);
        m = Math.max(m, a.mid[i]);
        hi = Math.max(hi, a.high[i]);
      }
      const amp = Math.min(1, Math.sqrt(l + m + hi) * 0.9);
      const y = amp * h * 0.48;
      g.fillStyle = color(l, m, hi, x < mid ? 0.42 : 0.95);
      g.fillRect(x, h / 2 - y, barW * 0.8, Math.max(ratio, y * 2));
    }
    const mark = (time, fill) => {
      const x = mid + (time - t) * pxPerSec;
      if (x < 0 || x > w) return;
      g.fillStyle = fill;
      g.fillRect(Math.round(x) - ratio, 0, 2 * ratio, h);
      g.beginPath();
      g.moveTo(x - 4 * ratio, 0);
      g.lineTo(x + 4 * ratio, 0);
      g.lineTo(x, 5 * ratio);
      g.fill();
    };
    mark(deck.cue, "#e0b070");
    for (const c of deck.hot) if (c !== null) mark(c, DECK_COLOR[deck.n]);
  }
  g.fillStyle = "#ffffff";
  g.fillRect(Math.round(mid) - ratio, 0, 2 * ratio, h);
}
