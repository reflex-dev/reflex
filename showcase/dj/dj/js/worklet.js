// The deck player, as the source of an AudioWorklet module.
// It plays a buffer at any rate, backwards too (a scratch), wraps loops sample
// accurately, and with key lock on keeps the pitch while the tempo changes by
// overlapping windowed grains. It reports where it is every few blocks.

export const WORKLET_SOURCE = `
const GRAIN = 2048;
const HOP = GRAIN / 2;
const HANN = new Float32Array(GRAIN);
for (let i = 0; i < GRAIN; i++) HANN[i] = 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / GRAIN);

class DeckPlayer extends AudioWorkletProcessor {
  constructor() {
    super();
    this.left = null;
    this.right = null;
    this.length = 0;
    this.pos = 0;
    this.rate = 0;
    this.target = 0;
    this.playing = false;
    this.speed = 1;
    this.scratch = null;
    this.keylock = false;
    this.loop = null;
    this.gain = 0;
    this.blocks = 0;
    this.grains = [0, 0];
    this.phase = 0;
    this.seq = 0;
    this.port.onmessage = ({ data }) => this.message(data);
  }

  message(m) {
    switch (m.type) {
      case "load":
        this.left = m.left;
        this.right = m.right;
        this.length = m.left.length;
        this.pos = 0;
        this.rate = 0;
        this.playing = false;
        this.loop = null;
        break;
      case "unload":
        this.left = this.right = null;
        this.length = 0;
        this.playing = false;
        break;
      case "play":
        this.playing = m.playing;
        break;
      case "speed":
        this.speed = m.speed;
        break;
      case "scratch":
        this.scratch = m.rate;
        break;
      case "seek":
        this.seq = m.seq ?? this.seq;
        this.pos = Math.max(0, Math.min(this.length - 1, m.pos));
        this.grains = [this.pos, this.pos];
        this.report();
        break;
      case "loop":
        this.loop = m.loop;
        break;
      case "keylock":
        this.keylock = m.on;
        break;
    }
  }

  report() {
    // The last seek it heard, so a report sent before a seek arrived is ignored.
    this.port.postMessage({ pos: this.pos, time: currentTime + 128 / sampleRate, rate: this.rate, seq: this.seq });
  }

  sample(data, p) {
    const i = Math.floor(p);
    if (i < 0 || i + 1 >= this.length) return 0;
    const f = p - i;
    return data[i] + (data[i + 1] - data[i]) * f;
  }

  process(_inputs, outputs) {
    const out = outputs[0];
    const L = out[0];
    const R = out[1] || out[0];
    if (!this.left) {
      return true;
    }
    // The motor: a quick spin up and a slower brake; a hand on the platter takes over.
    const target = this.scratch !== null ? this.scratch : this.playing ? this.speed : 0;
    const k = this.scratch !== null ? 0.02 : target === 0 ? 0.0016 : 0.004;
    let ended = false;
    for (let n = 0; n < L.length; n++) {
      this.rate += (target - this.rate) * k;
      const moving = Math.abs(this.rate) > 1e-4;
      const wantGain = moving ? 1 : 0;
      this.gain += (wantGain - this.gain) * 0.01;
      let l = 0;
      let r = 0;
      if (this.gain > 1e-4) {
        if (this.keylock && this.scratch === null && Math.abs(this.rate - 1) > 0.002 && this.rate > 0.2) {
          // Two grains half a grain apart, each read at the original pitch.
          for (let g = 0; g < 2; g++) {
            const ph = (this.phase + g * HOP) % GRAIN;
            const w = HANN[ph];
            const p = this.grains[g] + ph;
            l += w * this.sample(this.left, p);
            r += w * this.sample(this.right, p);
          }
          this.phase++;
          if (this.phase % HOP === 0) {
            // The grain whose window just closed starts again where the deck is now.
            const g = this.phase / HOP % 2 === 1 ? 1 : 0;
            this.grains[g] = this.pos - ((this.phase + g * HOP) % GRAIN);
            if (this.phase >= GRAIN) this.phase = 0;
          }
        } else {
          l = this.sample(this.left, this.pos);
          r = this.sample(this.right, this.pos);
        }
      }
      L[n] = l * this.gain;
      R[n] = r * this.gain;
      const before = this.pos;
      this.pos += this.rate;
      const loop = this.loop;
      if (loop) {
        const span = loop.end - loop.start;
        if (this.rate > 0 && before < loop.end && this.pos >= loop.end) this.pos -= span;
        else if (this.rate < 0 && before >= loop.start && this.pos < loop.start) this.pos += span;
      }
      if (this.pos >= this.length - 1) {
        this.pos = this.length - 1;
        if (this.playing) ended = true;
        this.playing = false;
        this.rate = 0;
      } else if (this.pos < 0) {
        this.pos = 0;
      }
    }
    if (ended) this.port.postMessage({ ended: true });
    if (++this.blocks % 3 === 0) this.report();
    return true;
  }
}

registerProcessor("deck-player", DeckPlayer);
`;
