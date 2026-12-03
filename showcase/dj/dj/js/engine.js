// The DJ engine: the Web Audio graph, the two decks and the mixer, all in the
// browser. Controls call it directly, so a knob turn or a scratch reaches the
// audio without waiting for the backend. It shows its discrete state (playing,
// pads, shift...) through Reflex client state, and writes what changes every
// frame (times, waveforms, the platters) straight to the elements that show it.

import { getClientState, setClientState } from "$/utils/client_state";
import { drawOverview, drawZoom, renderOverview } from "./display.js";
import { SAMPLES, synthSamples, synthTrack, TRACKS } from "./synth.js";
import { WORKLET_SOURCE } from "./worklet.js";

const isBrowser = typeof window !== "undefined";
const DECKS = [1, 2];
const RANGES = [6, 10, 16, 50];
const FX_NAMES = { 1: ["Echo", "Reverb", "Flanger"], 2: ["Echo", "Reverb", "Phaser"] };
const FX_BEATS = [0.25, 0.5, 0.75, 1, 2];
const FX_BEAT_TEXT = ["1/4", "1/2", "3/4", "1", "2"];
const MODES = ["hot-cue", "auto-loop", "manual-loop", "sampler"];
const LOOP_BEATS = [1, 2, 4, 8];
// The platter turns at 33 1/3 rpm: 200 degrees a second.
const DEG_PER_SECOND = 200;

/** The value of each continuous control, by name, and its default. */
const DEFAULTS = {
  xfader: 50,
  master: 72,
  hpmix: 50,
  hplevel: 60,
  browse: 0,
};
for (const d of DECKS) {
  Object.assign(DEFAULTS, {
    [`${d}.hi`]: 50,
    [`${d}.mid`]: 50,
    [`${d}.low`]: 50,
    [`${d}.filter`]: 50,
    [`${d}.vol`]: 80,
    [`${d}.tempo`]: 0,
    [`${d}.fxlevel`]: 35,
  });
}
// The controls rx.ui sliders show: they read the value from client state.
const SLIDER_PARAMS = new Set(["xfader", "1.vol", "2.vol", "1.tempo", "2.tempo"]);

/**
 * The client state name a slider reads a param from.
 * @param {string} name The param.
 * @returns {string} The client state name.
 */
export const sliderState = (name) => `p_${name.replace(".", "_")}`;

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const dbToGain = (db) => 10 ** (db / 20);

/**
 * The gain of an EQ knob, in dB: a kill at the bottom, +6 dB at the top.
 * @param {number} v The knob, 0 to 100.
 * @returns {number} The gain in dB.
 */
const eqDb = (v) => (v >= 50 ? ((v - 50) / 50) * 6 : v <= 1 ? -40 : ((50 - v) / 50) * -26);

/**
 * The cutoffs of the filter knob: low-pass to the left of center, high-pass to the right.
 * @param {number} v The knob, 0 to 100.
 * @returns {{lp: number, hp: number}} The cutoffs in Hz.
 */
function filterCutoffs(v) {
  if (v < 48) return { lp: 80 * (20000 / 80) ** (v / 48), hp: 10 };
  if (v > 52) return { lp: 22000, hp: 10 * (8000 / 10) ** ((v - 52) / 48) };
  return { lp: 22000, hp: 10 };
}

/**
 * The gains the crossfader gives decks 1 and 2: both full in the middle.
 * @param {number} v The crossfader, 0 to 100.
 * @returns {[number, number]} The gains.
 */
export function crossfaderGains(v) {
  const x = v / 100;
  const a = x <= 0.5 ? 1 : Math.cos((x - 0.5) * Math.PI);
  const b = x >= 0.5 ? 1 : Math.cos((0.5 - x) * Math.PI);
  return [a, b];
}

/**
 * Format seconds as m:ss.t.
 * @param {number} s Seconds.
 * @returns {string} The time.
 */
export function formatTime(s) {
  const t = Math.max(0, s);
  const m = Math.floor(t / 60);
  const sec = t - m * 60;
  return `${m}:${sec < 10 ? "0" : ""}${sec.toFixed(1)}`;
}

/**
 * Split a track into three bands and take the peak of each over short buckets,
 * for the waveforms; estimate the tempo of a track without one.
 * @param {AudioBuffer} buffer The track.
 * @param {number|null} bpm Its tempo, when known.
 * @returns {object} The analysis.
 */
function analyse(buffer, bpm) {
  const sr = buffer.sampleRate;
  const L = buffer.getChannelData(0);
  const R = buffer.numberOfChannels > 1 ? buffer.getChannelData(1) : L;
  const bucket = 256;
  const count = Math.ceil(L.length / bucket);
  const low = new Float32Array(count);
  const mid = new Float32Array(count);
  const high = new Float32Array(count);
  const aLow = 1 - Math.exp((-2 * Math.PI * 220) / sr);
  const aHigh = 1 - Math.exp((-2 * Math.PI * 2600) / sr);
  let lp = 0;
  let lp2 = 0;
  // An onset envelope at ~172 Hz for the tempo estimate.
  const env = new Float32Array(count);
  for (let b = 0; b < count; b++) {
    let pl = 0;
    let pm = 0;
    let ph = 0;
    let e = 0;
    const end = Math.min(L.length, (b + 1) * bucket);
    for (let i = b * bucket; i < end; i++) {
      const x = (L[i] + R[i]) * 0.5;
      lp += aLow * (x - lp);
      lp2 += aHigh * (x - lp2);
      const h = x - lp2;
      const m = lp2 - lp;
      const al = Math.abs(lp);
      const am = Math.abs(m);
      const ah = Math.abs(h);
      if (al > pl) pl = al;
      if (am > pm) pm = am;
      if (ah > ph) ph = ah;
      e += lp * lp;
    }
    low[b] = pl;
    mid[b] = pm;
    high[b] = ph;
    env[b] = Math.sqrt(e / bucket);
  }
  let max = 1e-6;
  for (let b = 0; b < count; b++) max = Math.max(max, low[b] + mid[b] + high[b]);
  const scale = 1 / max;
  for (let b = 0; b < count; b++) {
    low[b] *= scale;
    mid[b] *= scale;
    high[b] *= scale;
  }
  let firstBeat = 0;
  if (!bpm) {
    const rate = sr / bucket;
    const flux = new Float32Array(count);
    for (let b = 1; b < count; b++) flux[b] = Math.max(0, env[b] - env[b - 1]);
    let best = 0;
    let bestLag = 0;
    const minLag = Math.floor((rate * 60) / 175);
    const maxLag = Math.ceil((rate * 60) / 75);
    const span = Math.min(count, Math.floor(rate * 40));
    for (let lag = minLag; lag <= maxLag; lag++) {
      let s = 0;
      for (let b = lag; b < span; b++) s += flux[b] * flux[b - lag];
      if (s > best) {
        best = s;
        bestLag = lag;
      }
    }
    bpm = bestLag ? Math.round(((rate * 60) / bestLag) * 10) / 10 : null;
    if (bpm) {
      // The phase of the strongest onsets.
      const period = (rate * 60) / bpm;
      let bestPhase = 0;
      let bestSum = -1;
      for (let p = 0; p < period; p++) {
        let s = 0;
        for (let b = p; b < span; b += period) s += flux[Math.floor(b)];
        if (s > bestSum) {
          bestSum = s;
          bestPhase = p;
        }
      }
      firstBeat = bestPhase / rate;
    }
  }
  return { bucket, low, mid, high, bpm, firstBeat, duration: buffer.duration, sr };
}

/**
 * An impulse response for the reverb: decaying stereo noise.
 * @param {BaseAudioContext} ctx The context.
 * @returns {AudioBuffer} The response.
 */
function impulse(ctx) {
  const len = Math.floor(ctx.sampleRate * 2.4);
  const buffer = ctx.createBuffer(2, len, ctx.sampleRate);
  let seed = 12345;
  for (let c = 0; c < 2; c++) {
    const data = buffer.getChannelData(c);
    for (let i = 0; i < len; i++) {
      seed = (seed * 1103515245 + 12345) & 0x7fffffff;
      data[i] = ((seed / 0x7fffffff) * 2 - 1) * (1 - i / len) ** 2.6;
    }
  }
  return buffer;
}

/**
 * A fresh deck.
 * @param {number} n The deck's number.
 * @returns {object} The deck.
 */
function newDeck(n) {
  return {
    n,
    trackId: null,
    track: null,
    loading: null,
    analysis: null,
    overview: null,
    playing: false,
    rep: { pos: 0, time: 0, rate: 0 },
    seq: 0,
    cue: 0,
    cueing: false,
    held: null,
    hot: Array(8).fill(null),
    bank: 0,
    roll: false,
    sampleBank: 0,
    loop: { start: null, end: null, on: false, kind: null, beats: 0 },
    rollFrom: null,
    range: 10,
    keylock: false,
    synced: false,
    bend: 0,
    scratching: false,
    mode: "hot-cue",
    shiftLatch: false,
    hpCue: false,
    fx: [false, false, false],
    fxBeat: 1,
    grid: false,
    gridOffset: 0,
    samples: new Set(),
    nodes: null,
  };
}

class Engine {
  constructor() {
    this.params = { ...DEFAULTS };
    this.listeners = new Map();
    this.decks = { 1: newDeck(1), 2: newDeck(2) };
    this.ctx = null;
    this.audio = null;
    this.started = false;
    this.library = [];
    this.buffers = new Map();
    this.analyses = new Map();
    this.views = { 1: {}, 2: {} };
    this.bridge = {};
    this.keyShift = false;
    this.filterFade = false;
    this.cueDevice = "off";
    this.samples = null;
    this.frame = 0;
    this.restored = false;
    this.commitTimers = new Map();
  }

  // Lifecycle

  /**
   * Start what needs no sound: the keys, the pointers, the paint loop and the
   * sampler's sounds. The audio graph waits for the first press, as browsers
   * require of an AudioContext.
   */
  start() {
    if (!isBrowser || this.started) return;
    this.started = true;
    const gesture = () => this.ensureAudio();
    window.addEventListener("pointerdown", gesture, { capture: true });
    window.addEventListener("keydown", gesture, { capture: true });
    this.installKeys();
    this.installHolds();
    this.installDrops();
    this.loop();
    synthSamples().then((s) => {
      this.samples = s;
    });
  }

  /**
   * Create the audio graph on the first press, then hand each deck its track.
   * @returns {Promise<void>} When the graph is ready.
   */
  ensureAudio() {
    if (this.ctx?.state === "suspended") this.ctx.resume();
    if (this.audio) return this.audio;
    this.audio = (async () => {
      const ctx = new AudioContext({ latencyHint: "interactive" });
      const url = URL.createObjectURL(new Blob([WORKLET_SOURCE], { type: "text/javascript" }));
      await ctx.audioWorklet.addModule(url);
      URL.revokeObjectURL(url);
      this.ctx = ctx;
      this.buildGraph();
      for (const name of Object.keys(this.params)) this.apply(name);
      for (const d of DECKS) this.attach(this.decks[d]);
      this.listDevices(false);
    })();
    return this.audio;
  }

  /** The clock positions are reported against. */
  now() {
    return this.ctx ? this.ctx.currentTime : performance.now() / 1000;
  }

  /**
   * Send a message to a deck's player, once the graph exists.
   * @param {object} deck The deck.
   * @param {object} message The message.
   * @param {Transferable[]} [transfer] What to hand over.
   */
  post(deck, message, transfer) {
    deck.nodes?.player.port.postMessage(message, transfer ?? []);
  }

  /**
   * Hand a deck's player its track and everything the deck already is.
   * @param {object} deck The deck.
   */
  async attach(deck) {
    if (!deck.nodes || !deck.analysis) return;
    const id = deck.trackId;
    const buffer = await this.trackBuffer(id);
    if (!buffer || deck.trackId !== id) return;
    const left = buffer.getChannelData(0).slice();
    const right = (buffer.numberOfChannels > 1 ? buffer.getChannelData(1) : buffer.getChannelData(0)).slice();
    const pos = deck.rep.pos;
    this.post(deck, { type: "load", left, right }, [left.buffer, right.buffer]);
    this.post(deck, { type: "seek", pos, seq: ++deck.seq });
    deck.rep = { pos, time: this.ctx.currentTime, rate: 0 };
    this.post(deck, { type: "keylock", on: deck.keylock });
    this.post(deck, { type: "speed", speed: this.speedOf(deck) });
    this.setLoop(deck, deck.loop);
    this.post(deck, { type: "play", playing: deck.playing || deck.cueing || deck.held !== null });
  }

  buildGraph() {
    const ctx = this.ctx;
    const g = (v = 1) => {
      const n = ctx.createGain();
      n.gain.value = v;
      return n;
    };
    const biquad = (type, freq, extra = {}) => {
      const f = ctx.createBiquadFilter();
      f.type = type;
      f.frequency.value = freq;
      if (extra.Q !== undefined) f.Q.value = extra.Q;
      if (extra.gain !== undefined) f.gain.value = extra.gain;
      return f;
    };
    this.masterBus = g();
    this.masterGain = g();
    this.limiter = ctx.createDynamicsCompressor();
    this.limiter.threshold.value = -3;
    this.limiter.ratio.value = 12;
    this.limiter.attack.value = 0.002;
    this.limiter.release.value = 0.12;
    this.analyser = ctx.createAnalyser();
    this.analyser.fftSize = 512;
    this.masterBus.connect(this.masterGain).connect(this.limiter).connect(this.analyser).connect(ctx.destination);
    // Headphones: a mix of the channels sent to cue and the master, played on
    // a second output when one is chosen.
    this.cueBus = g();
    this.hpCueGain = g(0.5);
    this.hpMasterGain = g(0.5);
    this.hpLevel = g(0.6);
    this.hpOut = ctx.createMediaStreamDestination();
    this.cueBus.connect(this.hpCueGain).connect(this.hpLevel);
    this.limiter.connect(this.hpMasterGain).connect(this.hpLevel);
    this.hpLevel.connect(this.hpOut);
    this.reverbIR = impulse(ctx);

    for (const d of DECKS) {
      const deck = this.decks[d];
      const player = new AudioWorkletNode(ctx, "deck-player", { numberOfInputs: 0, outputChannelCount: [2] });
      player.port.onmessage = ({ data }) => this.onPlayer(deck, data);
      const trim = g(0.9);
      const low = biquad("lowshelf", 220);
      const mid = biquad("peaking", 1000, { Q: 0.7 });
      const high = biquad("highshelf", 3800);
      const lp = biquad("lowpass", 22000, { Q: 0.9 });
      const hp = biquad("highpass", 10, { Q: 0.9 });
      const fxIn = g();
      const fxOut = g();
      const sampler = g(0.8);
      player.connect(trim).connect(low).connect(mid).connect(high).connect(lp).connect(hp).connect(fxIn);
      sampler.connect(fxIn);
      fxIn.connect(fxOut);
      const fx = this.buildFx(d, fxIn, fxOut);
      const fade = biquad("highpass", 10, { Q: 0.7 });
      const channel = g(0.64);
      const xf = g(1);
      fxOut.connect(channel).connect(fade).connect(xf).connect(this.masterBus);
      const cue = g(0);
      fxOut.connect(cue).connect(this.cueBus);
      deck.nodes = { player, trim, low, mid, high, lp, hp, fx, fade, channel, xf, cue, sampler, fxIn, fxOut };
    }
  }

  /**
   * The three effects of a deck, each a wet send from the channel back into it.
   * @param {number} d The deck.
   * @param {AudioNode} input Where the dry signal is.
   * @param {AudioNode} output Where the wet signal returns.
   * @returns {object[]} Each effect, with its wet gain and how to retime it.
   */
  buildFx(d, input, output) {
    const ctx = this.ctx;
    const wet = () => {
      const n = ctx.createGain();
      n.gain.value = 0;
      n.connect(output);
      return n;
    };
    // Echo: a beat-synced delay with filtered feedback.
    const echoWet = wet();
    const delay = ctx.createDelay(4);
    const fb = ctx.createGain();
    fb.gain.value = 0.45;
    const tone = ctx.createBiquadFilter();
    tone.type = "lowpass";
    tone.frequency.value = 3500;
    input.connect(delay);
    delay.connect(tone).connect(fb).connect(delay);
    delay.connect(echoWet);
    // Reverb: a convolver.
    const revWet = wet();
    const conv = ctx.createConvolver();
    conv.buffer = this.reverbIR;
    input.connect(conv).connect(revWet);
    const fx = [
      { wet: echoWet, retime: (beat) => delay.delayTime.setTargetAtTime(beat, ctx.currentTime, 0.05) },
      { wet: revWet, retime: () => {} },
    ];
    if (d === 1) {
      // Flanger: a short delay swept by an LFO, fed back.
      const flWet = wet();
      const fl = ctx.createDelay(0.05);
      fl.delayTime.value = 0.004;
      const lfo = ctx.createOscillator();
      lfo.frequency.value = 0.25;
      const depth = ctx.createGain();
      depth.gain.value = 0.003;
      lfo.connect(depth).connect(fl.delayTime);
      lfo.start();
      const ffb = ctx.createGain();
      ffb.gain.value = 0.6;
      input.connect(fl);
      fl.connect(ffb).connect(fl);
      fl.connect(flWet);
      fx.push({ wet: flWet, retime: (beat) => lfo.frequency.setTargetAtTime(1 / (beat * 8), ctx.currentTime, 0.1) });
    } else {
      // Phaser: four all-pass stages swept by an LFO.
      const phWet = wet();
      const lfo = ctx.createOscillator();
      lfo.frequency.value = 0.3;
      const depth = ctx.createGain();
      depth.gain.value = 700;
      lfo.connect(depth);
      lfo.start();
      let node = input;
      for (let i = 0; i < 4; i++) {
        const ap = ctx.createBiquadFilter();
        ap.type = "allpass";
        ap.frequency.value = 900 + i * 300;
        depth.connect(ap.frequency);
        node.connect(ap);
        node = ap;
      }
      node.connect(phWet);
      fx.push({ wet: phWet, retime: (beat) => lfo.frequency.setTargetAtTime(1 / (beat * 8), ctx.currentTime, 0.1) });
    }
    return fx;
  }

  // Params

  get(name) {
    return this.params[name];
  }

  /**
   * Subscribe to a param, for the knobs.
   * @param {string} name The param.
   * @param {() => void} fn Called when it changes.
   * @returns {() => void} Unsubscribes.
   */
  subscribe(name, fn) {
    let set = this.listeners.get(name);
    if (!set) this.listeners.set(name, (set = new Set()));
    set.add(fn);
    return () => set.delete(fn);
  }

  /**
   * Set a continuous control: the audio follows at once.
   * @param {string} name The param.
   * @param {number|number[]} value Its value, or a slider's list of one.
   * @returns {void}
   */
  set(name, value) {
    const v = Array.isArray(value) ? value[0] : value;
    if (typeof v !== "number" || Number.isNaN(v) || this.params[name] === v) return;
    const before = this.params[name];
    this.params[name] = v;
    if (SLIDER_PARAMS.has(name)) setClientState(sliderState(name), v);
    this.listeners.get(name)?.forEach((fn) => fn());
    this.apply(name, before);
  }

  /**
   * Move a control by a step, from a key, and report the result once it settles.
   * @param {string} name The param.
   * @param {number} delta The step.
   * @param {number} min The bottom.
   * @param {number} max The top.
   */
  nudge(name, delta, min = 0, max = 100) {
    this.set(name, clamp(this.params[name] + delta, min, max));
    clearTimeout(this.commitTimers.get(name));
    this.commitTimers.set(name, setTimeout(() => this.bridge.onCommit?.(name, this.params[name]), 400));
  }

  ramp(param, value) {
    if (!this.ctx) return;
    param.setTargetAtTime(value, this.ctx.currentTime, 0.012);
  }

  apply(name, before) {
    const v = this.params[name];
    if (name === "browse") {
      setClientState("lib_sel", clamp(Math.round(v), 0, Math.max(0, this.library.length - 1)));
      return;
    }
    if (!this.ctx) return;
    const [d, key] = name.includes(".") ? name.split(".") : [null, name];
    if (d) {
      const deck = this.decks[d];
      const n = deck.nodes;
      switch (key) {
        case "hi":
          return this.ramp(n.high.gain, eqDb(v));
        case "mid":
          return this.ramp(n.mid.gain, eqDb(v));
        case "low":
          return this.ramp(n.low.gain, eqDb(v));
        case "filter": {
          const { lp, hp } = filterCutoffs(v);
          this.ramp(n.lp.frequency, lp);
          return this.ramp(n.hp.frequency, hp);
        }
        case "vol":
          // Shift held while a fader leaves the bottom starts its deck.
          if (before === 0 && v > 0 && this.shiftOf(deck) && !deck.playing) this.play(deck.n, true);
          return this.ramp(n.channel.gain, (v / 100) ** 2);
        case "tempo":
          return this.updateSpeed(deck);
        case "fxlevel":
          return this.updateFx(deck);
      }
      return;
    }
    switch (name) {
      case "xfader":
        return this.updateCrossfader();
      case "master":
        return this.ramp(this.masterGain.gain, (v / 100) ** 2);
      case "hpmix":
        this.ramp(this.hpCueGain.gain, Math.cos((v / 100) * (Math.PI / 2)));
        return this.ramp(this.hpMasterGain.gain, Math.sin((v / 100) * (Math.PI / 2)));
      case "hplevel":
        return this.ramp(this.hpLevel.gain, (v / 100) ** 2);
    }
  }

  updateCrossfader() {
    const gains = crossfaderGains(this.params.xfader);
    for (const d of DECKS) {
      const n = this.decks[d].nodes;
      this.ramp(n.xf.gain, gains[d - 1]);
      // Filter fade: the deck being faded out is thinned by a high-pass.
      this.ramp(n.fade.frequency, this.filterFade ? 10 * 300 ** (1 - gains[d - 1]) : 10);
    }
  }

  // Decks

  speedOf(deck) {
    if (deck.synced && deck.syncSpeed) return deck.syncSpeed * (1 + deck.bend);
    return (1 + (this.params[`${deck.n}.tempo`] / 100) * (deck.range / 100)) * (1 + deck.bend);
  }

  baseSpeed(deck) {
    return this.speedOf(deck) / (1 + deck.bend);
  }

  bpmOf(deck) {
    return deck.analysis?.bpm ? deck.analysis.bpm * this.baseSpeed(deck) : null;
  }

  updateSpeed(deck) {
    this.post(deck, { type: "speed", speed: this.speedOf(deck) });
    const other = this.decks[3 - deck.n];
    if (other.synced) this.matchTempo(other, false);
  }

  /**
   * Where a deck is now, in seconds, from its last report.
   * @param {object} deck The deck.
   * @returns {number} The position.
   */
  position(deck) {
    if (!deck.analysis) return 0;
    const { pos, time, rate } = deck.rep;
    const now = this.now();
    const p = pos + rate * Math.max(0, now - time) * deck.analysis.sr;
    return clamp(p, 0, deck.analysis.duration * deck.analysis.sr) / deck.analysis.sr;
  }

  onPlayer(deck, data) {
    if (data.ended) {
      deck.playing = false;
      this.show(deck);
      return;
    }
    if (data.seq === deck.seq) deck.rep = data;
  }

  seek(deck, seconds) {
    if (!deck.analysis) return;
    const pos = clamp(seconds, 0, deck.analysis.duration) * deck.analysis.sr;
    deck.rep = { pos, time: this.now(), rate: deck.rep.rate };
    this.post(deck, { type: "seek", pos, seq: ++deck.seq });
  }

  beatLength(deck) {
    return deck.analysis?.bpm ? 60 / deck.analysis.bpm : 0.5;
  }

  /**
   * Where the beat nearest a position is, at or before it unless `nearest`.
   * @param {object} deck The deck.
   * @param {number} t The position in seconds.
   * @param {boolean} nearest Round to the nearest beat.
   * @returns {number} The beat's position.
   */
  beatAt(deck, t, nearest = false) {
    const len = this.beatLength(deck);
    const first = (deck.analysis?.firstBeat ?? 0) + deck.gridOffset;
    const k = (t - first) / len;
    return first + (nearest ? Math.round(k) : Math.floor(k + 1e-6)) * len;
  }

  async trackBuffer(id) {
    if (this.buffers.has(id)) return this.buffers.get(id);
    if (!TRACKS[id]) return null;
    const promise = synthTrack(id);
    this.buffers.set(id, promise);
    return promise;
  }

  /**
   * Load a track onto a deck, from the library the state holds.
   * @param {number} d The deck.
   * @param {string|null} id The track.
   */
  async load(d, id) {
    const deck = this.decks[d];
    if (deck.trackId === id) return;
    deck.trackId = id;
    deck.track = this.library.find((t) => t.id === id) ?? null;
    deck.playing = false;
    deck.analysis = null;
    deck.overview = null;
    Object.assign(deck, { cue: 0, cueing: false, held: null, hot: Array(8).fill(null), synced: false, gridOffset: 0 });
    deck.loop = { start: null, end: null, on: false, kind: null, beats: 0 };
    deck.rep = { pos: 0, time: this.now(), rate: 0 };
    this.post(deck, { type: "unload" });
    this.show(deck);
    if (!id) return;
    const buffer = await this.trackBuffer(id);
    if (deck.trackId !== id) return;
    if (!buffer) {
      deck.trackId = null;
      deck.track = null;
      this.show(deck);
      return;
    }
    let analysis = this.analyses.get(id);
    if (!analysis) {
      analysis = analyse(buffer, TRACKS[id]?.bpm ?? deck.track?.bpm ?? null);
      this.analyses.set(id, analysis);
      if (!TRACKS[id] && analysis.bpm) this.bridge.onTrackAnalyzed?.(id, analysis.bpm);
    }
    deck.analysis = analysis;
    deck.overview = renderOverview(analysis);
    this.updateSpeed(deck);
    this.updateFx(deck);
    await this.attach(deck);
    this.show(deck);
  }

  setLibrary(library) {
    this.library = library ?? [];
    for (const d of DECKS) {
      const deck = this.decks[d];
      if (deck.trackId) deck.track = this.library.find((t) => t.id === deck.trackId) ?? deck.track;
    }
    this.apply("browse");
  }

  setDecks(ids) {
    DECKS.forEach((d, i) => this.load(d, ids?.[i] ?? null));
  }

  /**
   * Apply the settings the state kept, once, after the page loads.
   * @param {object} settings The settings.
   */
  restore(settings) {
    if (this.restored || !settings) return;
    this.restored = true;
    for (const [name, value] of Object.entries(settings.params ?? {})) {
      if (name in this.params) this.set(name, value);
    }
    for (const d of DECKS) {
      const s = settings.decks?.[d - 1];
      if (!s) continue;
      const deck = this.decks[d];
      if (RANGES.includes(s.range)) deck.range = s.range;
      deck.keylock = !!s.keylock;
      if (MODES.includes(s.mode)) deck.mode = s.mode;
      this.post(deck, { type: "keylock", on: deck.keylock });
      this.updateSpeed(deck);
      this.show(deck);
    }
  }

  settingsChanged(deck) {
    this.bridge.onDeckSettings?.(deck.n, { range: deck.range, keylock: deck.keylock, mode: deck.mode });
  }

  play(d, on) {
    const deck = this.decks[d];
    if (!deck.analysis) return;
    deck.playing = on;
    deck.cueing = false;
    deck.held = null;
    this.post(deck, { type: "play", playing: on });
    this.show(deck);
  }

  togglePlay(d) {
    this.play(d, !this.decks[d].playing);
  }

  /**
   * After a toggle bound to client state asked for `pressed`, make sure it shows
   * the truth. rx.ui keeps showing a reported value until the bound value
   * answers it, for five seconds, so a request the engine refused (Shift+SYNC
   * turning sync off, PLAY with nothing loaded) would stay shown: answer it,
   * then put the real value back on the next frame.
   * @param {number} d The deck.
   * @param {string} key The client state, without the deck's prefix.
   * @param {unknown} reported What the toggle reported.
   */
  settle(d, key, reported) {
    const name = `d${d}_${key}`;
    if (JSON.stringify(getClientState(name)) === JSON.stringify(reported)) return;
    setClientState(name, reported);
    requestAnimationFrame(() => this.show(this.decks[d]));
  }

  playPressed(d, pressed) {
    this.play(d, pressed);
    this.settle(d, "playing", pressed);
  }

  syncPressed(d, pressed) {
    this.sync(d);
    this.settle(d, "synced", pressed);
  }

  keylockPressed(d, pressed) {
    this.keylock(d);
    this.settle(d, "keylock", pressed);
  }

  fxPressed(d, i, pressed) {
    this.toggleFx(d, i);
    const fx = [...this.decks[d].fx];
    fx[i] = pressed;
    this.settle(d, "fx", fx);
  }

  modeClick(d, mode) {
    const deck = this.decks[d];
    if (!this.shiftOf(deck)) return;
    // The second functions of the mode buttons.
    if (mode === "hot-cue") deck.bank = 1 - deck.bank;
    else if (mode === "auto-loop") deck.roll = !deck.roll;
    else if (mode === "sampler") deck.sampleBank = 1 - deck.sampleBank;
    this.show(deck);
  }

  setTab(value) {
    setClientState("tab", value);
  }

  cueDown(d) {
    const deck = this.decks[d];
    if (!deck.analysis) return;
    if (this.shiftOf(deck)) {
      this.seek(deck, 0);
      if (!deck.playing) deck.cue = 0;
      this.show(deck);
      return;
    }
    if (deck.playing) {
      this.play(d, false);
      this.seek(deck, deck.cue);
      return;
    }
    const pos = this.position(deck);
    if (Math.abs(pos - deck.cue) > 0.01) deck.cue = this.snap(deck, pos);
    this.seek(deck, deck.cue);
    deck.cueing = true;
    this.post(deck, { type: "play", playing: true });
    this.show(deck);
  }

  cueUp(d) {
    const deck = this.decks[d];
    if (!deck.cueing) return;
    deck.cueing = false;
    this.post(deck, { type: "play", playing: false });
    this.seek(deck, deck.cue);
    this.show(deck);
  }

  /** Snap a position to a beat within a 16th of one. */
  snap(deck, t) {
    const beat = this.beatAt(deck, t, true);
    return Math.abs(beat - t) < this.beatLength(deck) / 16 ? beat : t;
  }

  sync(d) {
    const deck = this.decks[d];
    if (this.shiftOf(deck)) {
      deck.synced = false;
      this.updateSpeed(deck);
      this.show(deck);
      return;
    }
    const other = this.decks[3 - d];
    if (!deck.analysis?.bpm || !other.analysis?.bpm) {
      this.show(deck);
      return;
    }
    if (deck.synced) {
      deck.synced = false;
      this.updateSpeed(deck);
    } else {
      other.synced = false;
      deck.synced = true;
      this.matchTempo(deck, true);
    }
    this.show(deck);
    this.show(other);
  }

  /**
   * Follow the other deck's tempo, and line the beats up.
   * @param {object} deck The synced deck.
   * @param {boolean} phase Whether to line up the beats too.
   */
  matchTempo(deck, phase) {
    const other = this.decks[3 - deck.n];
    const target = this.bpmOf(other);
    if (!target || !deck.analysis?.bpm) return;
    deck.syncSpeed = target / deck.analysis.bpm;
    const fader = clamp(((deck.syncSpeed - 1) * 10000) / deck.range, -100, 100);
    this.params[`${deck.n}.tempo`] = fader;
    setClientState(sliderState(`${deck.n}.tempo`), fader);
    this.post(deck, { type: "speed", speed: this.speedOf(deck) });
    if (phase && other.playing) {
      const frac = (dk) => {
        const t = this.position(dk);
        const len = this.beatLength(dk);
        const first = (dk.analysis.firstBeat ?? 0) + dk.gridOffset;
        return ((((t - first) / len) % 1) + 1) % 1;
      };
      let diff = frac(other) - frac(deck);
      if (diff > 0.5) diff -= 1;
      if (diff < -0.5) diff += 1;
      this.seek(deck, this.position(deck) + diff * this.beatLength(deck));
    }
  }

  /** The tempo fader moved by hand: a synced deck lets go. */
  tempoTouched(d) {
    const deck = this.decks[d];
    if (deck.synced) {
      deck.synced = false;
      this.show(deck);
    }
  }

  keylock(d) {
    const deck = this.decks[d];
    if (this.shiftOf(deck)) {
      deck.range = RANGES[(RANGES.indexOf(deck.range) + 1) % RANGES.length];
      this.updateSpeed(deck);
    } else {
      deck.keylock = !deck.keylock;
      this.post(deck, { type: "keylock", on: deck.keylock });
    }
    this.settingsChanged(deck);
    this.show(deck);
  }

  bend(d, amount) {
    const deck = this.decks[d];
    deck.bend = amount;
    this.post(deck, { type: "speed", speed: this.speedOf(deck) });
  }

  // Jog wheel

  jogTouch(d, on) {
    const deck = this.decks[d];
    deck.scratching = on;
    this.jogVelocity = 0;
    this.post(deck, { type: "scratch", rate: on ? 0 : null });
  }

  /**
   * Turn the platter by hand: the record follows the hand.
   * @param {number} d The deck.
   * @param {number} degPerSecond How fast the hand turns it.
   */
  scratch(d, degPerSecond) {
    const deck = this.decks[d];
    if (!deck.analysis) return;
    if (this.shiftOf(deck)) {
      // Search: a fast seek, not a scratch.
      this.seek(deck, this.position(deck) + (degPerSecond / DEG_PER_SECOND) * 0.06);
      return;
    }
    this.post(deck, { type: "scratch", rate: clamp(degPerSecond / DEG_PER_SECOND, -6, 6) });
  }

  /**
   * Turn the edge of the platter, by the wheel or a key: a nudge while playing,
   * a seek while stopped, a fast search with shift.
   * @param {number} d The deck.
   * @param {number} degrees How far.
   */
  jogNudge(d, degrees) {
    const deck = this.decks[d];
    if (!deck.analysis) return;
    const search = this.shiftOf(deck);
    if (deck.playing && !search) {
      this.bend(d, clamp(degrees / 90, -0.25, 0.25));
      clearTimeout(deck.bendTimer);
      deck.bendTimer = setTimeout(() => this.bend(d, 0), 140);
    } else {
      this.seek(deck, this.position(deck) + (degrees / DEG_PER_SECOND) * (search ? 8 : 1));
    }
  }

  seekFraction(d, fraction) {
    const deck = this.decks[d];
    if (deck.analysis) this.seek(deck, clamp(fraction, 0, 1) * deck.analysis.duration);
  }

  jogHome(d, end) {
    const deck = this.decks[d];
    if (deck.analysis) this.seek(deck, end ? deck.analysis.duration - 0.05 : 0);
  }

  angle(d) {
    const deck = this.decks[d];
    return (((this.position(deck) * DEG_PER_SECOND) % 360) + 360) % 360;
  }

  // Pads

  shiftOf(deck) {
    return this.keyShift || deck.shiftLatch;
  }

  toggleShift(d) {
    const deck = this.decks[d];
    deck.shiftLatch = !deck.shiftLatch;
    this.showShift();
  }

  setMode(d, value) {
    const deck = this.decks[d];
    const mode = Array.isArray(value) ? value[0] : value;
    if (!MODES.includes(mode)) return;
    deck.mode = mode;
    this.settingsChanged(deck);
    this.show(deck);
  }

  setLoop(deck, loop) {
    deck.loop = loop;
    const sr = deck.analysis?.sr ?? 44100;
    this.post(deck, {
      type: "loop",
      loop: loop.on ? { start: loop.start * sr, end: loop.end * sr } : null,
    });
  }

  pad(d, i, down) {
    const deck = this.decks[d];
    if (!deck.analysis && deck.mode !== "sampler") return;
    const shift = this.shiftOf(deck);
    const pos = this.position(deck);
    if (deck.mode === "hot-cue") {
      const slot = deck.bank * 4 + i;
      if (!down) {
        if (deck.held === slot) {
          deck.held = null;
          this.post(deck, { type: "play", playing: false });
          this.seek(deck, deck.hot[slot]);
        }
        return;
      }
      if (shift) deck.hot[slot] = null;
      else if (deck.hot[slot] === null) deck.hot[slot] = this.snap(deck, pos);
      else {
        this.seek(deck, deck.hot[slot]);
        if (!deck.playing) {
          deck.held = slot;
          this.post(deck, { type: "play", playing: true });
        }
      }
    } else if (deck.mode === "auto-loop") {
      const beats = LOOP_BEATS[i];
      if (deck.roll) {
        if (down) {
          deck.rollFrom = { pos, time: this.now() };
          const start = this.beatAt(deck, pos);
          this.setLoop(deck, { start, end: start + beats * this.beatLength(deck), on: true, kind: "roll", beats });
        } else if (deck.loop.kind === "roll" && deck.loop.beats === beats) {
          const from = deck.rollFrom;
          this.setLoop(deck, { ...deck.loop, on: false, kind: null });
          if (from && deck.playing) this.seek(deck, from.pos + (this.now() - from.time) * this.baseSpeed(deck));
        }
      } else if (down) {
        if (deck.loop.on && deck.loop.kind === "auto" && deck.loop.beats === beats) {
          this.setLoop(deck, { ...deck.loop, on: false });
        } else {
          const start = deck.loop.on && deck.loop.kind === "auto" ? deck.loop.start : this.beatAt(deck, pos);
          this.setLoop(deck, { start, end: start + beats * this.beatLength(deck), on: true, kind: "auto", beats });
        }
      }
    } else if (deck.mode === "manual-loop") {
      if (!down) return;
      const loop = deck.loop;
      if (i === 0) this.setLoop(deck, { start: this.snap(deck, pos), end: null, on: false, kind: "manual", beats: 0 });
      else if (i === 1 && loop.start !== null && pos > loop.start + 0.05) {
        this.setLoop(deck, { ...loop, end: this.snap(deck, pos), on: true, kind: "manual" });
      } else if (i === 2 && loop.start !== null && loop.end !== null) {
        if (loop.on) this.setLoop(deck, { ...loop, on: false });
        else {
          this.setLoop(deck, { ...loop, on: true });
          this.seek(deck, loop.start);
        }
      } else if (i === 3 && loop.on) {
        const len = loop.end - loop.start;
        const next = shift ? len * 2 : len / 2;
        if (next > 0.03) this.setLoop(deck, { ...loop, end: loop.start + next });
      }
    } else if (deck.mode === "sampler" && down) {
      this.playSample(deck, i);
    }
    this.show(deck);
  }

  playSample(deck, i) {
    const buffer = this.samples?.[deck.sampleBank]?.[i];
    if (!buffer || !this.ctx) return;
    const src = this.ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(deck.nodes.sampler);
    const key = `${deck.sampleBank}:${i}`;
    deck.samples.add(key);
    src.onended = () => {
      deck.samples.delete(key);
      this.show(deck);
    };
    src.start();
  }

  // Effects, headphones, misc

  toggleFx(d, i) {
    const deck = this.decks[d];
    if (this.shiftOf(deck)) {
      deck.fxBeat = (deck.fxBeat + 1) % FX_BEATS.length;
    } else {
      deck.fx[i] = !deck.fx[i];
    }
    this.updateFx(deck);
    this.show(deck);
  }

  updateFx(deck) {
    if (!deck.nodes) return;
    const level = this.params[`${deck.n}.fxlevel`] / 100;
    const beat = this.beatLength(deck) * FX_BEATS[deck.fxBeat] / this.baseSpeed(deck);
    deck.nodes.fx.forEach((fx, i) => {
      this.ramp(fx.wet.gain, deck.fx[i] ? level * (i === 1 ? 1.6 : 1) : 0);
      fx.retime(clamp(beat, 0.01, 3.9));
    });
  }

  toggleHeadphoneCue(d) {
    const deck = this.decks[d];
    deck.hpCue = !deck.hpCue;
    if (deck.nodes) this.ramp(deck.nodes.cue.gain, deck.hpCue ? 1 : 0);
    this.show(deck);
  }

  toggleFilterFade() {
    this.filterFade = !this.filterFade;
    setClientState("filterfade", this.filterFade);
    this.updateCrossfader();
  }

  toggleGrid(d) {
    const deck = this.decks[d];
    deck.grid = !deck.grid;
    this.show(deck);
  }

  /** Move the beat grid, or halve or double the tempo, while editing it. */
  gridEdit(d, action) {
    const deck = this.decks[d];
    if (!deck.analysis) return;
    if (action === "earlier") deck.gridOffset -= 0.01;
    else if (action === "later") deck.gridOffset += 0.01;
    else if (action === "half") deck.analysis.bpm /= 2;
    else if (action === "double") deck.analysis.bpm *= 2;
    this.updateSpeed(deck);
    this.show(deck);
  }

  async setCueDevice(id) {
    await this.ensureAudio();
    this.cueDevice = id;
    if (!this.hpAudio) {
      this.hpAudio = new Audio();
      this.hpAudio.srcObject = this.hpOut.stream;
    }
    if (id === "off") {
      this.hpAudio.pause();
      return;
    }
    try {
      await this.hpAudio.setSinkId?.(id === "default" ? "" : id);
      await this.hpAudio.play();
    } catch {
      this.cueDevice = "off";
    }
  }

  async listDevices(ask) {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    if (ask) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        stream.getTracks().forEach((t) => t.stop());
      } catch {
        // Without permission the outputs stay unnamed.
      }
    }
    const devices = await navigator.mediaDevices.enumerateDevices();
    const outputs = devices
      .filter((dv) => dv.kind === "audiooutput")
      .map((dv, i) => ({ id: dv.deviceId || "default", label: dv.label || `Output ${i + 1}` }));
    setClientState("outputs", outputs);
  }

  xfaderStep(delta) {
    this.nudge("xfader", delta);
  }

  browse(step) {
    this.nudge("browse", step, 0, Math.max(0, this.library.length - 1));
  }

  loadSelected(d) {
    const i = getClientState("lib_sel") ?? 0;
    const track = this.library[i];
    if (track) this.bridge.onLoad?.(d, track.id);
  }

  /** Turn the panel: Back shows the library, Shift+Back the next tab. */
  back() {
    const tabs = ["library", "fx", "setup"];
    const now = getClientState("tab") ?? "library";
    const shift = this.keyShift || this.decks[1].shiftLatch || this.decks[2].shiftLatch;
    setClientState("tab", shift ? tabs[(tabs.indexOf(now) + 1) % 3] : "library");
  }

  toggleFxPanel() {
    setClientState("tab", (getClientState("tab") ?? "library") === "fx" ? "library" : "fx");
  }

  /**
   * Add audio files the person chose or dropped to the library.
   * @param {FileList|File[]} files The files.
   * @param {number} [deck] A deck to load the first onto.
   */
  async addFiles(files, deck) {
    await this.ensureAudio();
    const added = [];
    for (const file of files) {
      if (!file.type.startsWith("audio/") && !/\.(mp3|wav|ogg|m4a|flac|aac)$/i.test(file.name)) continue;
      try {
        const data = await file.arrayBuffer();
        const buffer = await this.ctx.decodeAudioData(data);
        const id = `file:${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
        this.buffers.set(id, Promise.resolve(buffer));
        const analysis = analyse(buffer, null);
        this.analyses.set(id, analysis);
        added.push({
          id,
          title: file.name.replace(/\.[^.]+$/, ""),
          artist: "Local file",
          bpm: analysis.bpm,
          duration: Math.round(buffer.duration * 10) / 10,
        });
      } catch {
        // A file the browser cannot decode is left out.
      }
    }
    if (added.length) {
      this.bridge.onTracksAdded?.(added);
      if (deck) this.bridge.onLoad?.(deck, added[0].id);
    }
  }

  pickFiles() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "audio/*,.mp3";
    input.multiple = true;
    input.onchange = () => this.addFiles(input.files);
    input.click();
  }

  installDrops() {
    // Library rows drag onto a deck; files drop onto a deck or the browser.
    const target = (e) => e.target.closest?.("[data-drop-deck], [data-drop-library]");
    document.addEventListener("dragstart", (e) => {
      const row = e.target.closest?.("[data-track-id]");
      if (row) e.dataTransfer.setData("text/x-dj-track", row.dataset.trackId);
    });
    document.addEventListener("dragover", (e) => {
      const el = target(e);
      if (!el) return;
      e.preventDefault();
      document.querySelectorAll("[data-drag-over]").forEach((n) => n !== el && n.removeAttribute("data-drag-over"));
      el.setAttribute("data-drag-over", "");
    });
    const clear = () => document.querySelectorAll("[data-drag-over]").forEach((n) => n.removeAttribute("data-drag-over"));
    document.addEventListener("dragleave", (e) => {
      if (!e.relatedTarget) clear();
    });
    document.addEventListener("drop", (e) => {
      const el = target(e);
      clear();
      if (!el) return;
      e.preventDefault();
      const deck = el.dataset.dropDeck ? Number(el.dataset.dropDeck) : undefined;
      const id = e.dataTransfer.getData("text/x-dj-track");
      if (id && deck) this.bridge.onLoad?.(deck, id);
      else if (e.dataTransfer.files?.length) this.addFiles(e.dataTransfer.files, deck);
    });
  }

  /**
   * The keys that are held rather than pressed: Shift, cue preview, pitch
   * bend and the pads, whose release matters. rx.ui.shortcuts runs the rest.
   */
  installKeys() {
    const held = {
      w: (on) => (on ? this.cueDown(1) : this.cueUp(1)),
      o: (on) => (on ? this.cueDown(2) : this.cueUp(2)),
      a: (on) => this.bend(1, on ? -0.04 : 0),
      s: (on) => this.bend(1, on ? 0.04 : 0),
      k: (on) => this.bend(2, on ? -0.04 : 0),
      l: (on) => this.bend(2, on ? 0.04 : 0),
    };
    const pads = { 1: [1, 0], 2: [1, 1], 3: [1, 2], 4: [1, 3], 7: [2, 0], 8: [2, 1], 9: [2, 2], 0: [2, 3] };
    const typing = (e) => e.target.closest?.("input:not([type=range]):not([type=hidden]), textarea, [contenteditable]");
    const handle = (e, on) => {
      if (e.key === "Shift") {
        this.keyShift = on;
        this.showShift();
        return;
      }
      if (typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (on && e.repeat) return;
      const code = e.code.startsWith("Digit") ? e.code.slice(5) : e.code.startsWith("Key") ? e.code.slice(3).toLowerCase() : null;
      if (code === null) return;
      if (held[code]) {
        held[code](on);
        e.preventDefault();
      } else if (pads[code]) {
        const [d, i] = pads[code];
        this.flashPad(d, i, on);
        this.pad(d, i, on);
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", (e) => handle(e, true));
    window.addEventListener("keyup", (e) => handle(e, false));
    window.addEventListener("blur", () => {
      this.keyShift = false;
      this.showShift();
    });
  }

  /**
   * Controls whose release matters, the pads and CUE, are pressed through
   * pointer events: Reflex's DOM events have none, so they are delegated here
   * from the `data-hold` attribute of the rx.ui button.
   */
  installHolds() {
    let held = null;
    const act = (spec, on) => {
      const [kind, d, i] = spec.split(":");
      if (kind === "pad") this.pad(Number(d), Number(i), on);
      else if (kind === "cue") (on ? this.cueDown(Number(d)) : this.cueUp(Number(d)));
    };
    document.addEventListener("pointerdown", (e) => {
      const el = e.target.closest?.("[data-hold]");
      if (!el || e.button > 0) return;
      held = el.dataset.hold;
      act(held, true);
    });
    const release = () => {
      if (held) act(held, false);
      held = null;
    };
    document.addEventListener("pointerup", release);
    document.addEventListener("pointercancel", release);
    // Space and Enter on a focused pad press it too.
    const keyed = new Set();
    document.addEventListener("keydown", (e) => {
      const el = e.target.closest?.("[data-hold]");
      if (!el || (e.key !== " " && e.key !== "Enter") || e.repeat) return;
      e.preventDefault();
      keyed.add(el.dataset.hold);
      act(el.dataset.hold, true);
    });
    document.addEventListener("keyup", (e) => {
      const el = e.target.closest?.("[data-hold]");
      if (!el || !keyed.has(el.dataset.hold)) return;
      keyed.delete(el.dataset.hold);
      act(el.dataset.hold, false);
    });
  }

  flashPad(d, i, on) {
    const el = document.querySelector(`[data-pad="${d}-${i}"]`);
    if (el) el.toggleAttribute("data-hit", on);
  }

  // What the page shows

  showShift() {
    for (const d of DECKS) setClientState(`shift${d}`, this.shiftOf(this.decks[d]));
  }

  /** Push a deck's discrete state into client state, for the controls that show it. */
  show(deck) {
    const d = deck.n;
    const set = (name, value) => {
      const key = `d${d}_${name}`;
      const now = getClientState(key);
      if (JSON.stringify(now) !== JSON.stringify(value)) setClientState(key, value);
    };
    set("playing", deck.playing);
    set("cueing", deck.cueing);
    set("synced", deck.synced);
    set("keylock", deck.keylock);
    set("mode", deck.mode);
    set("hpcue", deck.hpCue);
    set("fx", [...deck.fx]);
    set("grid", deck.grid);
    set("loaded", !!deck.analysis);
    let labels;
    let lit;
    if (deck.mode === "hot-cue") {
      labels = [0, 1, 2, 3].map((i) => String(deck.bank * 4 + i + 1));
      lit = [0, 1, 2, 3].map((i) => deck.hot[deck.bank * 4 + i] !== null);
    } else if (deck.mode === "auto-loop") {
      labels = LOOP_BEATS.map((b) => (deck.roll ? `${b} roll` : String(b)));
      lit = LOOP_BEATS.map((b) => deck.loop.on && deck.loop.kind !== "manual" && deck.loop.beats === b);
    } else if (deck.mode === "manual-loop") {
      labels = ["In", "Out", "Reloop", "½×"];
      lit = [deck.loop.kind === "manual" && deck.loop.start !== null, deck.loop.kind === "manual" && deck.loop.on, deck.loop.kind === "manual" && deck.loop.on, false];
    } else {
      labels = SAMPLES[deck.sampleBank];
      lit = [0, 1, 2, 3].map((i) => deck.samples.has(`${deck.sampleBank}:${i}`));
    }
    set("labels", labels);
    set("pads", lit);
    this.views[d].dirty = true;
  }

  /**
   * Register an element that shows a deck's live value.
   * @param {number} d The deck.
   * @param {string} part What it shows.
   * @param {HTMLElement|null} el The element, or null to unregister.
   */
  view(d, part, el) {
    if (el) this.views[d][part] = el;
    else delete this.views[d][part];
    this.views[d].dirty = true;
  }

  jogView(d, fn) {
    this.views[d].jog = fn;
  }

  loop() {
    const tick = () => {
      this.frame++;
      for (const d of DECKS) this.paint(this.decks[d]);
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  paint(deck) {
    const v = this.views[deck.n];
    const a = deck.analysis;
    const t = this.position(deck);
    const moving = Math.abs(deck.rep.rate) > 1e-4 || deck.playing || deck.scratching;
    if (!moving && !v.dirty && this.frame % 30 !== 0) return;
    v.dirty = false;
    const text = (part, value) => {
      const el = v[part];
      if (el && el.textContent !== value) el.textContent = value;
    };
    const attr = (part, name, on) => {
      const el = v[part];
      if (el && el.hasAttribute(name) !== on) el.toggleAttribute(name, on);
    };
    const bpm = this.bpmOf(deck);
    text("bpm", bpm ? bpm.toFixed(1) : "···");
    text("time", formatTime(t));
    text("remain", `−${formatTime(a ? a.duration - t : 0)}`);
    const pitch = (this.baseSpeed(deck) - 1) * 100;
    text("pitch", `${pitch >= 0 ? "+" : "−"}${Math.abs(pitch).toFixed(2)}%`);
    text("range", `±${deck.range}`);
    attr("key", "data-on", deck.keylock);
    attr("sync", "data-on", deck.synced);
    attr("loop", "data-on", deck.loop.on);
    const fxOn = deck.fx.map((on, i) => (on ? FX_NAMES[deck.n][i] : null)).filter(Boolean);
    text("fx", fxOn.length ? fxOn.join(" + ").toUpperCase() : "FX OFF");
    text("fxbeat", FX_BEAT_TEXT[deck.fxBeat]);
    if (v.beat) {
      const beat = a?.bpm && (deck.playing || t > 0) ? Math.floor((t - a.firstBeat - deck.gridOffset) / (60 / a.bpm)) : null;
      const value = beat === null ? "" : String(((beat % 4) + 4) % 4);
      if (v.beat.dataset.beat !== value) v.beat.dataset.beat = value;
    }
    if (v.zoom) drawZoom(v.zoom, deck, t);
    if (v.overview) drawOverview(v.overview, deck, t);
    v.jog?.(this.angle(deck.n), deck.scratching);
  }

  // The read-only debug hook the tests use.

  state() {
    const decks = DECKS.map((d) => {
      const deck = this.decks[d];
      const n = deck.nodes;
      return {
        track: deck.trackId,
        loaded: !!deck.analysis,
        playing: deck.playing,
        position: this.position(deck),
        bpm: this.bpmOf(deck),
        speed: this.speedOf(deck),
        cue: deck.cue,
        hotCues: [...deck.hot],
        loop: { ...deck.loop },
        mode: deck.mode,
        synced: deck.synced,
        keylock: deck.keylock,
        range: deck.range,
        graph: n && {
          highDb: n.high.gain.value,
          midDb: n.mid.gain.value,
          lowDb: n.low.gain.value,
          lowpassHz: n.lp.frequency.value,
          highpassHz: n.hp.frequency.value,
          channelGain: n.channel.gain.value,
          crossfaderGain: n.xf.gain.value,
          fxWet: n.fx.map((f) => f.wet.gain.value),
        },
      };
    });
    return {
      context: this.ctx?.state ?? "none",
      params: { ...this.params },
      decks,
      masterGain: this.masterGain?.gain.value,
      filterFade: this.filterFade,
      shift: this.keyShift,
    };
  }
}

// One engine per page: in development Vite can serve this module under two
// URLs (with and without its `?v=` hash), which would make two engines.
export const dj = isBrowser ? (globalThis.__djEngine ??= new Engine()) : new Engine();
// The read-only debug hook: a snapshot of the decks, the params and the graph.
if (isBrowser) window.__dj = Object.freeze({ state: () => dj.state() });
