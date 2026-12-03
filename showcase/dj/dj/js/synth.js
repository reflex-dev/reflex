// Synthesizes the demo tracks and the sampler's one-shots in an OfflineAudioContext.
// Everything is deterministic: a seeded random source drives the noise.

const SR = 44100;

/**
 * A small seeded random generator (mulberry32).
 * @param {number} seed The seed.
 * @returns {() => number} A function returning numbers in [0, 1).
 */
function random(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * A buffer of white noise.
 * @param {BaseAudioContext} ctx The context.
 * @param {number} seconds Its length.
 * @param {number} seed The seed.
 * @returns {AudioBuffer} The buffer.
 */
function noiseBuffer(ctx, seconds, seed) {
  const buffer = ctx.createBuffer(1, Math.ceil(seconds * ctx.sampleRate), ctx.sampleRate);
  const data = buffer.getChannelData(0);
  const rnd = random(seed);
  for (let i = 0; i < data.length; i++) data[i] = rnd() * 2 - 1;
  return buffer;
}

const midi = (n) => 440 * 2 ** ((n - 69) / 12);

/**
 * Play an enveloped oscillator note.
 * @param {BaseAudioContext} ctx The context.
 * @param {AudioNode} out Where it plays.
 * @param {object} o The note.
 */
function tone(ctx, out, o) {
  const { t, dur, freq, type = "sawtooth", gain = 0.2, attack = 0.005, release = 0.08, cutoff, q = 1, detune = 0, sweep } = o;
  const osc = ctx.createOscillator();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t);
  if (sweep) osc.frequency.exponentialRampToValueAtTime(sweep, t + dur);
  osc.detune.value = detune;
  const env = ctx.createGain();
  env.gain.setValueAtTime(0, t);
  env.gain.linearRampToValueAtTime(gain, t + attack);
  env.gain.setValueAtTime(gain, t + Math.max(attack, dur - release));
  env.gain.linearRampToValueAtTime(0, t + dur);
  let node = osc;
  if (cutoff) {
    const f = ctx.createBiquadFilter();
    f.type = "lowpass";
    f.Q.value = q;
    if (Array.isArray(cutoff)) {
      f.frequency.setValueAtTime(cutoff[0], t);
      f.frequency.exponentialRampToValueAtTime(cutoff[1], t + Math.min(dur, cutoff[2] ?? dur));
    } else {
      f.frequency.value = cutoff;
    }
    osc.connect(f);
    node = f;
  }
  node.connect(env).connect(out);
  osc.start(t);
  osc.stop(t + dur + 0.02);
}

/**
 * Render a short sound to a buffer.
 * @param {number} seconds Its length.
 * @param {(ctx: OfflineAudioContext, out: AudioNode) => void} build Schedules its nodes.
 * @returns {Promise<AudioBuffer>} The rendered buffer.
 */
function renderShot(seconds, build) {
  const ctx = new OfflineAudioContext(2, Math.ceil(seconds * SR), SR);
  build(ctx, ctx.destination);
  return ctx.startRendering();
}

const shots = {
  kick: (ctx, out) => {
    const osc = ctx.createOscillator();
    osc.frequency.setValueAtTime(160, 0);
    osc.frequency.exponentialRampToValueAtTime(48, 0.11);
    const env = ctx.createGain();
    env.gain.setValueAtTime(1, 0);
    env.gain.exponentialRampToValueAtTime(0.001, 0.42);
    osc.connect(env).connect(out);
    osc.start(0);
    const click = ctx.createBufferSource();
    click.buffer = noiseBuffer(ctx, 0.01, 7);
    const cg = ctx.createGain();
    cg.gain.value = 0.25;
    click.connect(cg).connect(out);
    click.start(0);
  },
  hat: (ctx, out, open = false) => {
    const src = ctx.createBufferSource();
    src.buffer = noiseBuffer(ctx, 0.4, 11);
    const hp = ctx.createBiquadFilter();
    hp.type = "highpass";
    hp.frequency.value = 7500;
    const env = ctx.createGain();
    env.gain.setValueAtTime(0.5, 0);
    env.gain.exponentialRampToValueAtTime(0.001, open ? 0.32 : 0.05);
    src.connect(hp).connect(env).connect(out);
    src.start(0);
  },
  clap: (ctx, out) => {
    const src = ctx.createBufferSource();
    src.buffer = noiseBuffer(ctx, 0.4, 23);
    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 1400;
    bp.Q.value = 0.9;
    const env = ctx.createGain();
    env.gain.setValueAtTime(0, 0);
    for (const k of [0, 0.012, 0.024]) {
      env.gain.setValueAtTime(0.9, k);
      env.gain.exponentialRampToValueAtTime(0.15, k + 0.01);
    }
    env.gain.exponentialRampToValueAtTime(0.001, 0.25);
    src.connect(bp).connect(env).connect(out);
    src.start(0);
  },
};

/** The demo tracks: name, tempo, key, chords and style. */
export const TRACKS = {
  "synth:copper-lines": {
    title: "Copper Lines",
    artist: "Reflex Audio Lab",
    bpm: 112,
    bars: 36,
    root: 57, // A
    chords: [0, -4, 3, -2],
    seed: 1,
    style: "deep",
  },
  "synth:glass-circuit": {
    title: "Glass Circuit",
    artist: "Reflex Audio Lab",
    bpm: 124,
    bars: 40,
    root: 52, // E
    chords: [0, 0, -3, -5],
    seed: 2,
    style: "tech",
  },
  "synth:low-tide": {
    title: "Low Tide Run",
    artist: "Reflex Audio Lab",
    bpm: 98,
    bars: 32,
    root: 55, // G
    chords: [0, 5, -2, 3],
    seed: 3,
    style: "broken",
  },
};

/**
 * Add a one-shot to a bus.
 * @param {Float32Array} bus The bus.
 * @param {AudioBuffer} shot The one-shot.
 * @param {number} t When, in seconds.
 * @param {number} gain Its level.
 * @param {number} rate Its playback rate.
 */
function addShot(bus, shot, t, gain = 1, rate = 1) {
  const data = shot.getChannelData(0);
  const start = Math.round(t * SR);
  const n = Math.min(Math.floor(data.length / rate), bus.length - start);
  for (let i = 0; i < n; i++) {
    const p = i * rate;
    const k = p | 0;
    const next = k + 1 < data.length ? data[k + 1] : data[k];
    bus[start + i] += (data[k] + (next - data[k]) * (p - k)) * gain;
  }
}

/**
 * Add an enveloped, filtered oscillator note to a bus, sample by sample.
 * @param {Float32Array} bus The bus.
 * @param {object} o The note.
 */
function addTone(bus, o) {
  const { t, dur, freq, type = "sawtooth", gain = 0.2, attack = 0.005, release = 0.08, cutoff, q = 1, detune = 0, sweep } = o;
  const start = Math.round(t * SR);
  const len = Math.min(Math.round((dur + 0.01) * SR), bus.length - start);
  const f0 = freq * 2 ** (detune / 1200);
  const f1 = sweep ? sweep * 2 ** (detune / 1200) : f0;
  const atk = Math.max(1, attack * SR);
  const rel = Math.max(1, release * SR);
  const hold = Math.max(atk, dur * SR - rel);
  const total = dur * SR;
  let phase = 0;
  let low = 0;
  let band = 0;
  let fc = 0;
  const damp = 1 / q;
  const c0 = Array.isArray(cutoff) ? cutoff[0] : cutoff;
  const c1 = Array.isArray(cutoff) ? cutoff[1] : cutoff;
  const cTime = Array.isArray(cutoff) ? (cutoff[2] ?? dur) * SR : 1;
  for (let i = 0; i < len; i++) {
    const x = i / total;
    const f = f1 === f0 ? f0 : f0 * (f1 / f0) ** Math.min(1, x);
    phase += f / SR;
    phase -= Math.floor(phase);
    let s;
    if (type === "sine") s = Math.sin(2 * Math.PI * phase);
    else if (type === "triangle") s = 4 * Math.abs(phase - 0.5) - 1;
    else if (type === "square") s = phase < 0.5 ? 0.8 : -0.8;
    else s = 2 * phase - 1;
    if (cutoff) {
      if ((i & 31) === 0) {
        const c = c1 === c0 ? c0 : c0 * (c1 / c0) ** Math.min(1, i / cTime);
        fc = 2 * Math.sin((Math.PI * Math.min(c, SR / 7)) / SR);
      }
      // A Chamberlin state-variable low-pass.
      low += fc * band;
      const high = s - low - damp * band;
      band += fc * high;
      s = low;
    }
    const env = i < atk ? i / atk : i < hold ? 1 : Math.max(0, 1 - (i - hold) / rel);
    bus[start + i] += s * env * gain;
  }
}

const yieldNow = () => new Promise((resolve) => setTimeout(resolve, 0));

/**
 * Synthesize a demo track: drums, bass, a lead line and pads in sections,
 * computed sample by sample into the track's buffer.
 * @param {string} id The track's id, a key of TRACKS.
 * @returns {Promise<AudioBuffer>} The track.
 */
export async function synthTrack(id) {
  const spec = TRACKS[id];
  const beat = 60 / spec.bpm;
  const bar = beat * 4;
  const step = beat / 4;
  const length = Math.ceil((spec.bars * bar + 1.5) * SR);
  const [kick, hat, ohat, clap] = await Promise.all([
    renderShot(0.5, shots.kick),
    renderShot(0.1, (c, o) => shots.hat(c, o)),
    renderShot(0.4, (c, o) => shots.hat(c, o, true)),
    renderShot(0.3, shots.clap),
  ]);
  const rnd = random(spec.seed * 977);
  const bus = () => new Float32Array(length);
  const drums = bus();
  const hats = bus();
  const bass = bus();
  const lead = bus();
  const pads = bus();

  const sections = (b) => {
    const n = spec.bars;
    const brk = b >= Math.floor(n * 0.5) && b < Math.floor(n * 0.5) + 4;
    return {
      kick: !brk && b < n - 2,
      hats: !brk && b < n - 1,
      clap: b >= 2 && !brk && b < n - 2,
      bass: b >= 2 && !brk && b < n - 4,
      lead: b >= 4 && b < n - 4,
      pads: b >= 6 || brk,
      build: b === Math.floor(n * 0.5) + 3,
    };
  };
  const scale = [0, 2, 3, 5, 7, 8, 10];
  const arp = [0, 2, 4, 2, 0, 4, 6, 4];
  for (let b = 0; b < spec.bars; b++) {
    const s = sections(b);
    const t0 = b * bar;
    const chord = spec.chords[b % spec.chords.length];
    const root = spec.root + chord - 24;
    for (let i = 0; i < 16; i++) {
      const t = t0 + i * step;
      const isBeat = i % 4 === 0;
      if (s.kick) {
        if (spec.style === "broken") {
          if (i === 0 || i === 6 || i === 10 || (i === 14 && b % 2)) addShot(drums, kick, t);
        } else if (isBeat) addShot(drums, kick, t);
      }
      if (s.clap && (i === 4 || i === 12)) addShot(drums, clap, t, 0.55);
      if (s.hats) {
        if (i % 4 === 2) addShot(hats, ohat, t, 0.8);
        else if (spec.style === "tech" || i % 2 === 0) addShot(hats, hat, t, 0.35 + rnd() * 0.25);
      }
      if (s.build && i % 2 === 0) addShot(drums, clap, t, 0.25 + i / 32, 1 + i / 24);
      if (s.bass) {
        if (spec.style === "deep" && (i % 4 === 2 || i === 15)) {
          addTone(bass, { t, dur: step * 1.6, freq: midi(root), gain: 0.5, cutoff: [900, 160, step * 1.4], q: 4 });
        } else if (spec.style === "tech" && i % 2 === 1) {
          addTone(bass, { t, dur: step * 0.9, freq: midi(root + (i % 8 === 7 ? 12 : 0)), type: "square", gain: 0.32, cutoff: [1400, 200, step], q: 6 });
        } else if (spec.style === "broken" && (i === 0 || i === 3 || i === 8 || i === 11)) {
          addTone(bass, { t, dur: step * 2.6, freq: midi(root), type: "sine", gain: 0.85, release: 0.15 });
          addTone(bass, { t, dur: step * 2.6, freq: midi(root + 12), type: "triangle", gain: 0.18 });
        }
      }
      if (s.lead && i % 2 === 0) {
        const deg = arp[(i / 2 + b) % arp.length];
        const note = spec.root + chord + scale[deg % 7] + 12 * Math.floor(deg / 7) + (b % 8 >= 4 && i >= 8 ? 12 : 0);
        addTone(lead, { t, dur: step * 1.7, freq: midi(note), type: spec.style === "tech" ? "square" : "sawtooth", gain: 0.5, cutoff: [3200, 700, step * 1.5], q: 3 });
      }
    }
    if (s.pads) {
      for (const [k, det] of [[0, -8], [3, 6], [7, -4], [10, 9]]) {
        addTone(pads, { t: t0, dur: bar, freq: midi(spec.root + chord + k - 12), gain: 0.35, attack: bar * 0.3, release: bar * 0.3, cutoff: 1500, detune: det });
      }
    }
    if (b % 4 === 3) await yieldNow();
  }

  // Mix: a ping-pong echo on the lead, the buses panned, a soft clip, then normalized.
  const out = new AudioBuffer({ length, numberOfChannels: 2, sampleRate: SR });
  const L = out.getChannelData(0);
  const R = out.getChannelData(1);
  const delay = Math.round(beat * 0.75 * SR);
  const echoL = new Float32Array(length);
  const echoR = new Float32Array(length);
  for (let i = delay; i < length; i++) {
    echoL[i] = (lead[i - delay] + echoR[i - delay] * 0.35) * 0.5;
    echoR[i] = echoL[i - delay] * 0.7;
  }
  let peak = 1e-6;
  for (let i = 0; i < length; i++) {
    const center = drums[i] * 0.9 + bass[i] * 0.55;
    const l = center + hats[i] * 0.27 + lead[i] * 0.18 + pads[i] * 0.11 + echoL[i] * 0.16;
    const r = center + hats[i] * 0.37 + lead[i] * 0.14 + pads[i] * 0.11 + echoR[i] * 0.16;
    L[i] = Math.tanh(l * 1.1);
    R[i] = Math.tanh(r * 1.1);
    peak = Math.max(peak, Math.abs(L[i]), Math.abs(R[i]));
  }
  const norm = 0.89 / peak;
  for (let i = 0; i < length; i++) {
    L[i] *= norm;
    R[i] *= norm;
  }
  return out;
}

/** The sampler's one-shots, two banks of four. */
export const SAMPLES = [
  ["Air horn", "Kick", "Clap", "Riser"],
  ["Laser", "Sub drop", "Snare roll", "Noise up"],
];

/**
 * Synthesize the sampler's one-shots.
 * @returns {Promise<AudioBuffer[][]>} The banks.
 */
export async function synthSamples() {
  const horn = (ctx, out) => {
    for (const [t, d] of [[0, 0.16], [0.2, 0.16], [0.4, 0.7]]) {
      for (const f of [466, 470, 233, 699]) tone(ctx, out, { t, dur: d, freq: f, type: "sawtooth", gain: 0.12, cutoff: 3000, sweep: f * 0.94 });
    }
  };
  const riser = (ctx, out) => {
    const src = ctx.createBufferSource();
    src.buffer = noiseBuffer(ctx, 2.2, 41);
    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.Q.value = 3;
    bp.frequency.setValueAtTime(300, 0);
    bp.frequency.exponentialRampToValueAtTime(9000, 2);
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.05, 0);
    g.gain.linearRampToValueAtTime(0.9, 2);
    g.gain.linearRampToValueAtTime(0, 2.2);
    src.connect(bp).connect(g).connect(out);
    src.start(0);
    tone(ctx, out, { t: 0, dur: 2.1, freq: 200, sweep: 1600, type: "sawtooth", gain: 0.08, cutoff: 4000 });
  };
  const laser = (ctx, out) => {
    for (let i = 0; i < 3; i++) tone(ctx, out, { t: i * 0.12, dur: 0.12, freq: 2400, sweep: 300, type: "square", gain: 0.2 });
  };
  const subdrop = (ctx, out) => tone(ctx, out, { t: 0, dur: 1.5, freq: 110, sweep: 30, type: "sine", gain: 0.9, release: 0.4 });
  const roll = (ctx, out) => {
    for (let i = 0; i < 16; i++) {
      const src = ctx.createBufferSource();
      src.buffer = noiseBuffer(ctx, 0.12, 50 + i);
      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.value = 1800;
      const g = ctx.createGain();
      const t = i * 0.075;
      g.gain.setValueAtTime(0.15 + i * 0.04, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.07);
      src.connect(bp).connect(g).connect(out);
      src.start(t);
    }
  };
  const noiseup = (ctx, out) => {
    const src = ctx.createBufferSource();
    src.buffer = noiseBuffer(ctx, 1.2, 61);
    const hp = ctx.createBiquadFilter();
    hp.type = "highpass";
    hp.frequency.setValueAtTime(200, 0);
    hp.frequency.exponentialRampToValueAtTime(12000, 1.2);
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.6, 0);
    g.gain.linearRampToValueAtTime(0, 1.2);
    src.connect(hp).connect(g).connect(out);
    src.start(0);
  };
  return Promise.all([
    Promise.all([renderShot(1.2, horn), renderShot(0.5, shots.kick), renderShot(0.3, shots.clap), renderShot(2.3, riser)]),
    Promise.all([renderShot(0.4, laser), renderShot(1.6, subdrop), renderShot(1.3, roll), renderShot(1.3, noiseup)]),
  ]);
}
