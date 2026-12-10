/**
 * Feedback recording, for the FeedbackPlugin: records the current tab (with the
 * microphone when the user allows it), lets the user pin comments to regions of
 * the page, and sends the recording to the app's backend.
 *
 * The plugin wraps the app in `FeedbackLauncher`, the button that starts a
 * recording, and puts its settings in `env.json` as `FEEDBACK`. The recording UI
 * is plain DOM appended to the body, so navigating between pages keeps it.
 */

import env from "$/env.json";
import { getBackendURL, getToken, waitForSession } from "$/utils/state";
import { createElement, Fragment, useSyncExternalStore } from "react";

/**
 * @typedef {object} Frame
 * @property {Blob} blob The image.
 * @property {Record<string, unknown> & {filename: string}} record What is reported about it.
 */

/**
 * @typedef {object} Comment
 * @property {number} id
 * @property {HTMLElement} anchor The page element the box moves with.
 * @property {string} url The page the comment was made on.
 * @property {string} selector Finds the anchor again, when the page replaced it.
 * @property {{x: number, y: number}} offset Box position relative to the anchor's top left.
 * @property {{width: number, height: number}} size
 * @property {Record<string, unknown>} record What is reported about the comment.
 * @property {HTMLElement} el
 * @property {HTMLTextAreaElement} input
 * @property {string} placed The transform last written, to skip identical writes.
 * @property {boolean} above Whether the note is shown above the box.
 * @property {Frame | null} frame The latest frame captured for the comment.
 * @property {string | null} capturedText The text when the frame was captured.
 * @property {Promise<void>} capturing Settles once the latest capture is encoded.
 */

/**
 * @typedef {ReturnType<typeof buildUi>} Ui
 */

/**
 * A recording in progress.
 * @typedef {object} Session
 * @property {MediaStream} display The captured tab.
 * @property {MediaStream | null} mic
 * @property {boolean} micUsed Whether the microphone was ever recorded.
 * @property {string} micProblem Why the microphone is off, when it is.
 * @property {Promise<void> | null} micRequest The request for the microphone,
 *   while the browser asks for it.
 * @property {AudioContext} audioContext
 * @property {MediaStreamAudioDestinationNode} mix Every audio source, mixed into
 *   the recording's one audio track.
 * @property {boolean} tabAudio Whether the tab's sound is recorded.
 * @property {MediaRecorder} recorder
 * @property {Blob[]} chunks
 * @property {HTMLVideoElement} preview Plays the capture, for frames to be drawn from.
 * @property {number} startedAt
 * @property {number} limitMs
 * @property {number} limitTimer
 * @property {Comment[]} comments
 * @property {number} nextId
 * @property {{time_ms: number, url: string}[]} navigations
 * @property {string} title The title of the page the recording started on.
 * @property {{width: number, height: number}} viewport
 * @property {boolean} stopping
 * @property {() => void} unwatch Stops following the page.
 * @property {number} shownSeconds The seconds the clock shows.
 * @property {(() => void) | null} cancelDrawing Leaves drawing mode, while in it.
 * @property {Ui} ui
 */

// VP8 before VP9: encoding VP9 takes about half again the CPU, which the page
// being recorded needs.
const MIME_TYPES = [
  "video/webm;codecs=vp8,opus",
  "video/webm;codecs=vp9,opus",
  "video/webm",
  "video/mp4",
];
// Smaller drags are treated as stray clicks.
const MIN_BOX_SIZE = 8;
// Room the note under a box needs before it flips above the box.
const NOTE_HEIGHT = 120;
const DONE_DELAY_MS = 2500;
const NOTICE_MS = 15000;
const DISPLAY_OPTIONS = {
  // At most 1920 pixels a side: a high-density screen captures a tab at twice
  // its CSS size, which costs the encoder far more than text needs.
  video: {
    displaySurface: "browser",
    frameRate: 30,
    width: { max: 1920 },
    height: { max: 1920 },
  },
  audio: true,
  // Chromium hints: offer this tab first and keep the capture on it.
  preferCurrentTab: true,
  selfBrowserSurface: "include",
  surfaceSwitching: "exclude",
  systemAudio: "exclude",
};
const VIDEO_ONLY_OPTIONS = { ...DISPLAY_OPTIONS, audio: false };
// Lucide's mic and mic-off icons.
const MIC_ICON =
  '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" x2="12" y1="19" y2="22"/></svg>';
const MIC_OFF_ICON =
  '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="2" x2="22" y1="2" y2="22"/><path d="M18.89 13.23A7.12 7.12 0 0 0 19 12v-2"/><path d="M5 10v2a7 7 0 0 0 12 5"/><path d="M15 9.34V5a3 3 0 0 0-5.68-1.33"/><path d="M9 9v3a3 3 0 0 0 5.12 2.12"/><line x1="12" x2="12" y1="19" y2="22"/></svg>';
// Lucide's video icon.
const VIDEO_ICON = createElement(
  "svg",
  {
    viewBox: "0 0 24 24",
    width: 16,
    height: 16,
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 2,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": true,
  },
  createElement("path", {
    d: "m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5",
  }),
  createElement("rect", { x: 2, y: 6, width: 14, height: 12, rx: 2 }),
);
// Events after which comment boxes may need to follow their anchors.
const MOVE_EVENTS = [
  "scroll",
  "resize",
  "load",
  "transitionend",
  "animationend",
];
// The clock turns red when this little time is left.
const WARN_REMAINING_SECONDS = 60;
// About a page's CSS width: a Retina capture is twice that, which text does not need.
const FRAME_MAX_WIDTH = 1280;
// WebP is about half the size of JPEG for screenshots. Browsers that cannot
// encode it (Safari) hand back PNG instead, so they fall back to JPEG.
const FRAME_TYPES = ["image/webp", "image/jpeg"];
const FRAME_QUALITY = 0.75;
const FRAME_EXTENSIONS = { "image/webp": "webp", "image/jpeg": "jpg" };
// A frame is taken from the first video frame after FRAME_SETTLE_MS, or at
// FRAME_WAIT_MS when the tab delivers none.
const FRAME_SETTLE_MS = 100;
const FRAME_WAIT_MS = 300;

const STYLES = `
.rxfb-launcher { position: fixed; right: 16px; bottom: 16px; z-index: 2147482999; display: flex; gap: 6px; align-items: center; border: 0; border-radius: 999px; padding: 8px 14px; cursor: pointer; font: 13px/1.4 system-ui, sans-serif; background: #0f172a; color: #f8fafc; box-shadow: 0 8px 30px rgba(15, 23, 42, 0.35); }
.rxfb-launcher:hover { background: #1e293b; }
.rxfb-launcher svg { display: block; }
.rxfb-root, .rxfb-root * { box-sizing: border-box; font: 13px/1.4 system-ui, sans-serif; }
.rxfb-root [hidden] { display: none !important; }
.rxfb-layer { position: fixed; inset: 0; pointer-events: none; z-index: 2147483000; }
.rxfb-surface { position: fixed; inset: 0; cursor: crosshair; pointer-events: auto; z-index: 2147483001; background: rgba(15, 23, 42, 0.08); }
.rxfb-ghost, .rxfb-comment { position: fixed; left: 0; top: 0; border: 2px solid #f97316; border-radius: 4px; background: rgba(249, 115, 22, 0.08); }
/* The box lets clicks through to the page; only its badge and note take them. */
.rxfb-badge, .rxfb-note { pointer-events: auto; }
.rxfb-badge { position: absolute; left: -11px; top: -11px; width: 22px; height: 22px; border-radius: 50%; background: #f97316; color: #fff; font-weight: 600; display: flex; align-items: center; justify-content: center; }
.rxfb-note { position: absolute; left: -2px; top: calc(100% + 6px); width: 260px; padding: 8px; border-radius: 8px; background: #fff; color: #0f172a; box-shadow: 0 6px 24px rgba(15, 23, 42, 0.25); display: flex; gap: 6px; align-items: flex-start; }
.rxfb-comment.rxfb-above .rxfb-note { top: auto; bottom: calc(100% + 6px); }
.rxfb-note textarea { flex: 1; min-height: 64px; resize: vertical; padding: 6px; border: 1px solid #cbd5e1; border-radius: 6px; color: inherit; background: #fff; }
.rxfb-toolbar { position: fixed; left: 50%; bottom: 16px; transform: translateX(-50%); z-index: 2147483002; display: flex; gap: 8px; align-items: center; padding: 8px 10px; max-width: calc(100vw - 32px); border-radius: 22px; background: #0f172a; color: #f8fafc; box-shadow: 0 8px 30px rgba(15, 23, 42, 0.35); }
.rxfb-status { display: flex; gap: 6px; align-items: center; padding: 0 6px; font-variant-numeric: tabular-nums; }
.rxfb-ending { color: #fca5a5; }
/* Still: an animation in the recorded tab would have every frame encoded. */
.rxfb-dot { width: 10px; height: 10px; border-radius: 50%; background: #ef4444; }
.rxfb-button { border: 0; border-radius: 999px; padding: 6px 12px; cursor: pointer; background: #334155; color: #f8fafc; }
.rxfb-button:hover { background: #475569; }
.rxfb-button[aria-pressed="true"] { background: #f97316; }
.rxfb-button.rxfb-danger { background: #dc2626; }
.rxfb-button.rxfb-danger:hover { background: #b91c1c; }
.rxfb-button svg { display: block; }
.rxfb-mic { display: flex; gap: 4px; align-items: center; }
.rxfb-mic.rxfb-muted { background: #7f1d1d; color: #fecaca; }
.rxfb-mic.rxfb-muted:hover { background: #991b1b; }
.rxfb-remove { border: 0; background: none; color: #64748b; cursor: pointer; font-size: 16px; line-height: 1; padding: 2px; }
`;

/** @type {Session | null} */
let session = null;
let starting = false;
// Cleared once asking for the tab with its sound fails, so later recordings on
// the page ask for video only.
let withTabAudio = true;
/** @type {Set<() => void>} */
const listeners = new Set();

/** Tell the launchers that a recording started or ended. */
function changed() {
  for (const listener of listeners) listener();
}

/**
 * @param {() => void} listener
 * @returns {() => void} Unsubscribes.
 */
function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** @returns {boolean} Whether the browser can record a tab. */
function supported() {
  return (
    typeof navigator !== "undefined" &&
    typeof navigator.mediaDevices?.getDisplayMedia === "function" &&
    typeof MediaRecorder !== "undefined"
  );
}

/** @returns {boolean} Whether the launcher is shown: not while recording. */
function launcherShown() {
  return !session && !starting && supported();
}

/**
 * The app, and a button that starts recording feedback on it.
 *
 * The button is not rendered on the server or in browsers that cannot record
 * a tab, and hides while a recording is in progress.
 * @param {{children?: import("react").ReactNode}} props
 */
export function FeedbackLauncher({ children }) {
  const shown = useSyncExternalStore(subscribe, launcherShown, () => false);
  return createElement(
    Fragment,
    null,
    children,
    createElement(
      "style",
      { href: "reflex-feedback", precedence: "default" },
      STYLES,
    ),
    shown &&
      createElement(
        "button",
        {
          type: "button",
          className: "rxfb-launcher",
          title: "Record this tab and comment on it",
          onClick: () => void startFeedback(),
        },
        VIDEO_ICON,
        "Feedback",
      ),
  );
}

/**
 * Ask to record the current tab and, once allowed, show the feedback toolbar.
 *
 * Does nothing while a recording is in progress or being started, or when the
 * user dismisses the browser's capture prompt.
 * @returns {Promise<void>}
 */
export async function startFeedback() {
  if (session || starting || !supported()) return;
  starting = true;
  changed();
  try {
    session = await createSession();
  } finally {
    starting = false;
    changed();
  }
}

/**
 * Stop the recording in progress and submit it.
 * @returns {Promise<void>}
 */
export async function stopFeedback() {
  const s = session;
  if (!s || s.stopping) return;
  s.stopping = true;
  clearTimeout(s.limitTimer);
  endDrawing(s);
  for (const comment of s.comments) {
    comment.input.readOnly = true;
    // A note still being edited has not had its frame taken.
    if (comment.input.value !== comment.capturedText) captureFrame(s, comment);
  }
  setStatus(s, "Finishing…", []);
  await Promise.all(s.comments.map((comment) => comment.capturing));
  const blob = await finishRecording(s);
  await submit(s, blob, describe(s, blob));
}

/**
 * Acquire the media streams and start recording.
 * @returns {Promise<Session | null>} The recording, or null when it did not start.
 */
async function createSession() {
  const config = env.FEEDBACK;
  let display;
  try {
    display = await navigator.mediaDevices.getDisplayMedia(
      withTabAudio ? DISPLAY_OPTIONS : VIDEO_ONLY_OPTIONS,
    );
  } catch (err) {
    const name = err instanceof DOMException ? err.name : "";
    if (name === "NotAllowedError") {
      // The user dismissed the prompt; nothing to tell them.
      console.info("Feedback recording was not started:", err);
    } else if (withTabAudio) {
      // Some browsers fail outright rather than leave out sound they cannot
      // capture. Firefox spends the click on the failed request, so asking
      // again without sound takes another one.
      console.warn("Recording the tab with its sound failed:", err);
      withTabAudio = false;
      showNotice(`Recording the tab with its sound failed (${name || err}).`, [
        button("Record without sound", "", () => void startFeedback()),
      ]);
    } else {
      console.error("Feedback recording could not start:", err);
      showNotice(
        name === "NotFoundError"
          ? "Your browser found nothing it may record. On macOS, allow it under System Settings → Privacy & Security → Screen & System Audio Recording, then restart the browser."
          : `Recording could not start: ${err}`,
      );
    }
    return null;
  }
  try {
    return startRecording(display, config);
  } catch (err) {
    console.error("Feedback recording could not start:", err);
    for (const track of display.getTracks()) track.stop();
    showNotice(`Recording could not start: ${err}`);
    return null;
  }
}

/**
 * Start recording a captured tab, with the toolbar to comment and stop.
 * @param {MediaStream} display The captured tab.
 * @param {typeof env.FEEDBACK} config
 * @returns {Session}
 */
function startRecording(display, config) {
  // Every audio source goes through one mix, so the recording has a single
  // audio track from the start and the microphone can join or mute later.
  const audioContext = new AudioContext();
  const mix = audioContext.createMediaStreamDestination();
  if (display.getAudioTracks().length) {
    audioContext.createMediaStreamSource(display).connect(mix);
  }
  const stream = new MediaStream([
    ...display.getVideoTracks(),
    ...mix.stream.getAudioTracks(),
  ]);
  const mimeType = MIME_TYPES.find((type) =>
    MediaRecorder.isTypeSupported(type),
  );
  const recorder = new MediaRecorder(
    stream,
    mimeType ? { mimeType } : undefined,
  );
  /** @type {Blob[]} */
  const chunks = [];
  recorder.addEventListener("dataavailable", (event) => {
    if (event.data.size) chunks.push(event.data);
  });
  // Plays the captured tab off-screen, for comments' frames to be drawn from.
  const preview = document.createElement("video");
  preview.muted = true;
  preview.srcObject = new MediaStream(display.getVideoTracks());
  void preview.play();

  /** @type {Session} */
  const s = {
    display,
    mic: null,
    micUsed: false,
    micProblem: "",
    micRequest: null,
    audioContext,
    mix,
    tabAudio: display.getAudioTracks().length > 0,
    recorder,
    chunks,
    preview,
    startedAt: Date.now(),
    limitMs: config.max_duration * 1000,
    limitTimer: 0,
    comments: [],
    nextId: 1,
    navigations: [{ time_ms: 0, url: location.href }],
    title: document.title,
    viewport: { width: window.innerWidth, height: window.innerHeight },
    stopping: false,
    unwatch: () => {},
    shownSeconds: -1,
    cancelDrawing: null,
    ui: buildUi(),
  };
  s.ui.add.addEventListener("click", () =>
    s.cancelDrawing ? endDrawing(s) : beginDrawing(s),
  );
  s.ui.stop.addEventListener("click", () => void stopFeedback());
  s.ui.mic.hidden = !config.microphone;
  s.ui.mic.addEventListener("click", () => void toggleMic(s));
  renderMic(s);
  // Starting the mix may need the user's gesture, which started the recording.
  void audioContext.resume();
  // Not awaited: the toolbar works while the browser asks for the microphone,
  // which joins the mix once allowed.
  if (config.microphone) void enableMic(s);
  // A timer rather than the frame loop, which pauses while the tab is hidden.
  s.limitTimer = window.setTimeout(() => void stopFeedback(), s.limitMs);
  // The browser's own "Stop sharing" button ends the track.
  display
    .getVideoTracks()[0]
    .addEventListener("ended", () => void stopFeedback());
  recorder.start(1000);
  s.unwatch = watch(s);
  return s;
}

/**
 * Ask for the microphone and add it to the recording's audio, once at a time.
 * @param {Session} s
 * @returns {Promise<void>}
 */
function enableMic(s) {
  s.micRequest ??= requestMic(s).finally(() => {
    s.micRequest = null;
  });
  return s.micRequest;
}

/**
 * Ask for the microphone and add it to the recording's audio.
 * @param {Session} s
 */
async function requestMic(s) {
  try {
    const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
    if (s.stopping) {
      for (const track of mic.getTracks()) track.stop();
      return;
    }
    s.audioContext.createMediaStreamSource(mic).connect(s.mix);
    s.mic = mic;
    s.micUsed = true;
    s.micProblem = "";
  } catch (err) {
    console.info("Recording without the microphone:", err);
    s.micProblem =
      err instanceof DOMException && err.name === "NotAllowedError"
        ? "Microphone blocked. Allow it in the browser (and on macOS, System Settings → Privacy & Security → Microphone), then click to retry."
        : "No microphone available. Click to retry.";
  }
  // Starting the mix may need the user's gesture; most calls come from one.
  void s.audioContext.resume();
  renderMic(s);
}

/**
 * Mute or unmute the microphone, or ask for it when it is off.
 * @param {Session} s
 */
async function toggleMic(s) {
  const track = s.mic?.getAudioTracks()[0];
  if (!track) {
    await enableMic(s);
    return;
  }
  track.enabled = !track.enabled;
  renderMic(s);
}

/**
 * Show whether the user is being heard.
 * @param {Session} s
 */
function renderMic(s) {
  const heard = s.mic?.getAudioTracks()[0]?.enabled ?? false;
  const { mic } = s.ui;
  mic.classList.toggle("rxfb-muted", !heard);
  mic.innerHTML = heard ? MIC_ICON : `${MIC_OFF_ICON}<span>Muted</span>`;
  const label = heard
    ? "Mute microphone"
    : s.mic
      ? "Unmute microphone"
      : s.micProblem || "Turn on the microphone";
  mic.title = label;
  mic.setAttribute("aria-label", label);
  mic.setAttribute("aria-pressed", String(!heard));
}

/**
 * Create the toolbar and the layer comment boxes live in.
 */
function buildUi() {
  // The launcher puts the styles in the document's head.
  const root = element("div", "rxfb-root");
  root.dataset.feedbackCapture = "";
  const layer = element("div", "rxfb-layer");
  const surface = element("div", "rxfb-surface");
  surface.hidden = true;
  const toolbar = element("div", "rxfb-toolbar");
  toolbar.setAttribute("role", "toolbar");
  toolbar.setAttribute("aria-label", "Feedback recording");
  const status = element("div", "rxfb-status");
  const actions = element("div", "rxfb-status");
  const mic = button("", "rxfb-mic");
  const add = button("Add comment");
  add.setAttribute("aria-pressed", "false");
  const stop = button("Stop", "rxfb-danger");
  const clock = element("span");
  clock.title = "Time left";
  status.append(element("span", "rxfb-dot"), clock);
  actions.append(mic, add, stop);
  toolbar.append(status, actions);
  root.append(layer, surface, toolbar);
  document.body.append(root);
  return {
    root,
    layer,
    surface,
    toolbar,
    status,
    clock,
    actions,
    mic,
    add,
    stop,
  };
}

/**
 * Keep comment boxes on their anchors, run the clock and note client-side
 * navigations, working only when the page may have changed.
 *
 * The boxes are placed at the next frame after the page scrolls, resizes or
 * changes, or after a load, transition or animation ends.
 * @param {Session} s
 * @returns {() => void} Stops watching.
 */
function watch(s) {
  let queued = 0;
  const place = () => {
    if (queued || !s.comments.length) return;
    queued = requestAnimationFrame(() => {
      queued = 0;
      placeAll(s.comments);
    });
  };
  const mutations = new MutationObserver((records) => {
    // Placing the boxes changes the feedback UI, which moves no anchor.
    if (records.every((record) => s.ui.root.contains(record.target))) return;
    noteNavigation(s);
    place();
  });
  mutations.observe(document.body, {
    subtree: true,
    childList: true,
    attributes: true,
    characterData: true,
  });
  // The page growing or shrinking, as when an image loads.
  const resizes = new ResizeObserver(place);
  resizes.observe(document.documentElement);
  for (const type of MOVE_EVENTS) {
    window.addEventListener(type, place, { capture: true, passive: true });
  }
  let timer = 0;
  const everySecond = () => {
    updateClock(s);
    noteNavigation(s);
    timer = window.setTimeout(everySecond, 1000 - (elapsed(s) % 1000));
  };
  everySecond();
  return () => {
    cancelAnimationFrame(queued);
    clearTimeout(timer);
    mutations.disconnect();
    resizes.disconnect();
    for (const type of MOVE_EVENTS) {
      window.removeEventListener(type, place, { capture: true });
    }
  };
}

/**
 * Show the time left, unless the recording is stopping.
 * @param {Session} s
 */
function updateClock(s) {
  if (s.stopping) return;
  const seconds = Math.ceil(Math.max(0, s.limitMs - elapsed(s)) / 1000);
  if (seconds === s.shownSeconds) return;
  s.shownSeconds = seconds;
  s.ui.clock.textContent = formatClock(seconds);
  s.ui.clock.classList.toggle("rxfb-ending", seconds <= WARN_REMAINING_SECONDS);
}

/**
 * Record a client-side navigation, if the URL changed while recording.
 * @param {Session} s
 */
function noteNavigation(s) {
  if (s.stopping) return;
  const last = s.navigations[s.navigations.length - 1];
  if (last.url !== location.href) {
    s.navigations.push({ time_ms: elapsed(s), url: location.href });
  }
}

/**
 * Move comment boxes to where their anchors are now, hiding a box while its
 * anchor is not in the page.
 *
 * Every anchor is measured before any box moves: measuring after a move would
 * make the browser lay out the page again, once per comment.
 * @param {Comment[]} comments
 */
function placeAll(comments) {
  const rects = comments.map((comment) =>
    anchored(comment) ? comment.anchor.getBoundingClientRect() : null,
  );
  const viewportHeight = window.innerHeight;
  comments.forEach((comment, i) => {
    const rect = rects[i];
    if (comment.el.hidden !== !rect) comment.el.hidden = !rect;
    if (!rect) return;
    const x = rect.left + comment.offset.x;
    const y = rect.top + comment.offset.y;
    const placed = `translate(${x}px, ${y}px)`;
    if (placed !== comment.placed) {
      comment.placed = placed;
      comment.el.style.transform = placed;
    }
    const above = y + comment.size.height + NOTE_HEIGHT > viewportHeight;
    if (above !== comment.above) {
      comment.above = above;
      comment.el.classList.toggle("rxfb-above", above);
    }
  });
}

/**
 * Whether the user is on a comment's page and its anchor is in the page,
 * finding the anchor again by its selector when the page replaced it.
 *
 * An anchor every page keeps, such as the body, stays connected on other
 * pages, so the page is checked first.
 * @param {Comment} comment
 * @returns {boolean}
 */
function anchored(comment) {
  if (location.href !== comment.url) return false;
  if (comment.anchor.isConnected) return true;
  const found = document.querySelector(comment.selector);
  if (!(found instanceof HTMLElement)) return false;
  comment.anchor = found;
  return true;
}

/**
 * Let the user drag out a box for a new comment.
 * @param {Session} s
 */
function beginDrawing(s) {
  const { surface, add, layer } = s.ui;
  surface.hidden = false;
  add.setAttribute("aria-pressed", "true");
  /** @type {{x: number, y: number} | null} */
  let origin = null;
  const ghost = element("div", "rxfb-ghost");

  /** @param {PointerEvent} event */
  const rectTo = (event) => ({
    left: Math.min(origin.x, event.clientX),
    top: Math.min(origin.y, event.clientY),
    width: Math.abs(event.clientX - origin.x),
    height: Math.abs(event.clientY - origin.y),
  });
  /** @param {PointerEvent} event */
  const down = (event) => {
    origin = { x: event.clientX, y: event.clientY };
    surface.setPointerCapture(event.pointerId);
    layer.append(ghost);
    move(event);
  };
  /** @param {PointerEvent} event */
  const move = (event) => {
    if (!origin) return;
    const rect = rectTo(event);
    ghost.style.transform = `translate(${rect.left}px, ${rect.top}px)`;
    ghost.style.width = `${rect.width}px`;
    ghost.style.height = `${rect.height}px`;
  };
  /** @param {PointerEvent} event */
  const up = (event) => {
    if (!origin) return;
    const rect = rectTo(event);
    endDrawing(s);
    if (rect.width >= MIN_BOX_SIZE && rect.height >= MIN_BOX_SIZE) {
      addComment(s, rect);
    }
  };
  /** @param {KeyboardEvent} event */
  const key = (event) => {
    if (event.key === "Escape") endDrawing(s);
  };
  surface.addEventListener("pointerdown", down);
  surface.addEventListener("pointermove", move);
  surface.addEventListener("pointerup", up);
  document.addEventListener("keydown", key);
  s.cancelDrawing = () => {
    surface.removeEventListener("pointerdown", down);
    surface.removeEventListener("pointermove", move);
    surface.removeEventListener("pointerup", up);
    document.removeEventListener("keydown", key);
    ghost.remove();
    surface.hidden = true;
    add.setAttribute("aria-pressed", "false");
  };
}

/**
 * Leave drawing mode, if active.
 * @param {Session} s
 */
function endDrawing(s) {
  s.cancelDrawing?.();
  s.cancelDrawing = null;
}

/**
 * Pin a comment box to the page element under it and open its note.
 * @param {Session} s
 * @param {{left: number, top: number, width: number, height: number}} rect
 *   The box in viewport coordinates.
 */
function addComment(s, rect) {
  const anchor = findAnchor(rect, s.ui.root);
  const anchorRect = anchor.getBoundingClientRect();
  const id = s.nextId++;
  const el = element("div", "rxfb-comment");
  el.style.width = `${rect.width}px`;
  el.style.height = `${rect.height}px`;
  const badge = element("span", "rxfb-badge");
  badge.textContent = String(id);
  const note = element("div", "rxfb-note");
  const input = document.createElement("textarea");
  input.placeholder = "What should we know about this?";
  input.setAttribute("aria-label", `Comment ${id}`);
  const remove = element("button", "rxfb-remove");
  remove.type = "button";
  remove.textContent = "×";
  remove.title = "Remove comment";
  remove.setAttribute("aria-label", `Remove comment ${id}`);
  note.append(input, remove);
  el.append(badge, note);
  s.ui.layer.append(el);

  const url = location.href;
  const selector = cssPath(anchor);
  /** @type {Comment} */
  const comment = {
    id,
    anchor,
    url,
    selector,
    offset: { x: rect.left - anchorRect.left, y: rect.top - anchorRect.top },
    size: { width: rect.width, height: rect.height },
    record: {
      id,
      time_ms: elapsed(s),
      url,
      rect: {
        x: Math.round(rect.left + window.scrollX),
        y: Math.round(rect.top + window.scrollY),
        width: Math.round(rect.width),
        height: Math.round(rect.height),
      },
      viewport: { width: window.innerWidth, height: window.innerHeight },
      anchor: {
        selector,
        x: Math.round(rect.left - anchorRect.left),
        y: Math.round(rect.top - anchorRect.top),
      },
    },
    el,
    input,
    placed: "",
    above: false,
    frame: null,
    capturedText: null,
    capturing: Promise.resolve(),
  };
  // Leaving the note is when the user is done adding or editing it.
  input.addEventListener("blur", () => {
    if (!s.stopping && input.value !== comment.capturedText)
      captureFrame(s, comment);
  });
  remove.addEventListener("click", () => {
    if (s.stopping) return;
    s.comments.splice(s.comments.indexOf(comment), 1);
    el.remove();
  });
  s.comments.push(comment);
  placeAll([comment]);
  input.focus();
}

/**
 * Grab the recording's current frame for a comment, replacing its earlier one.
 *
 * The frame shows the page with the comment's box and note, so the comments
 * can be laid out on a timeline without extracting frames from the video.
 * @param {Session} s
 * @param {Comment} comment
 */
function captureFrame(s, comment) {
  const text = comment.input.value;
  const timeMs = elapsed(s);
  const url = location.href;
  comment.capturedText = text;
  // The stream's frame now, kept for when the page changes before it catches
  // up: leaving the note by following a link navigates during the wait.
  const early = drawFrame(s.preview);
  const settled = streamCaughtUp(s.preview);
  // Chained, so an earlier capture that finishes later cannot win.
  comment.capturing = comment.capturing.then(async () => {
    await settled;
    const canvas =
      location.href === url ? (drawFrame(s.preview) ?? early) : early;
    const image = canvas && (await encodeFrame(canvas));
    if (image) {
      const { blob, width, height } = image;
      comment.frame = {
        blob,
        record: {
          time_ms: timeMs,
          text,
          width,
          height,
          mime_type: blob.type,
          size: blob.size,
          filename: `comment-${comment.id}.${FRAME_EXTENSIONS[blob.type]}`,
        },
      };
    }
  });
}

/**
 * Wait for the captured stream to show what the page shows now.
 *
 * The stream runs a few frames behind the page, so the next frame delivered
 * after the page has painted is awaited. A tab that does not change delivers
 * no frames, and then the frame already shown is current.
 * @param {HTMLVideoElement} preview
 * @returns {Promise<void>}
 */
function streamCaughtUp(preview) {
  return new Promise((resolve) => {
    setTimeout(resolve, FRAME_WAIT_MS);
    setTimeout(
      () => preview.requestVideoFrameCallback?.(() => resolve()),
      FRAME_SETTLE_MS,
    );
  });
}

/**
 * Draw the preview's current frame on a canvas.
 * @param {HTMLVideoElement} preview
 * @returns {HTMLCanvasElement | null} The frame, or null when the stream has
 *   no frame yet.
 */
function drawFrame(preview) {
  if (!preview.videoWidth) return null;
  const scale = Math.min(1, FRAME_MAX_WIDTH / preview.videoWidth);
  const canvas = element("canvas");
  canvas.width = Math.round(preview.videoWidth * scale);
  canvas.height = Math.round(preview.videoHeight * scale);
  canvas
    .getContext("2d")
    ?.drawImage(preview, 0, 0, canvas.width, canvas.height);
  return canvas;
}

/**
 * Encode a frame as an image.
 * @param {HTMLCanvasElement} canvas
 * @returns {Promise<{blob: Blob, width: number, height: number} | null>}
 *   The image, or null when the browser encodes none of the frame types.
 */
async function encodeFrame(canvas) {
  for (const type of FRAME_TYPES) {
    /** @type {Blob | null} */
    const blob = await new Promise((resolve) =>
      canvas.toBlob(resolve, type, FRAME_QUALITY),
    );
    if (blob?.type === type)
      return { blob, width: canvas.width, height: canvas.height };
  }
  return null;
}

/**
 * The innermost page element that contains the whole box, so the box follows
 * the content it was drawn over through scrolling and layout changes.
 * @param {{left: number, top: number, width: number, height: number}} rect
 * @param {HTMLElement} ignore The feedback UI, which is never an anchor.
 * @returns {HTMLElement}
 */
function findAnchor(rect, ignore) {
  const hit = document
    .elementsFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
    .find((el) => !ignore.contains(el));
  let el = /** @type {HTMLElement} */ (hit ?? document.body);
  while (el.parentElement) {
    const r = el.getBoundingClientRect();
    if (
      r.left <= rect.left &&
      r.top <= rect.top &&
      r.right >= rect.left + rect.width &&
      r.bottom >= rect.top + rect.height
    ) {
      break;
    }
    el = el.parentElement;
  }
  return el;
}

/**
 * A CSS selector for an element, from its closest ancestor with an id.
 * @param {Element} el
 * @returns {string}
 */
function cssPath(el) {
  const parts = [];
  for (
    let node = el;
    node && node !== document.documentElement;
    node = node.parentElement
  ) {
    if (node.id) {
      parts.unshift(`#${CSS.escape(node.id)}`);
      break;
    }
    let part = node.localName;
    const siblings = node.parentElement
      ? Array.from(node.parentElement.children).filter(
          (child) => child.localName === node.localName,
        )
      : [];
    if (siblings.length > 1)
      part += `:nth-of-type(${siblings.indexOf(node) + 1})`;
    parts.unshift(part);
  }
  return parts.join(" > ") || "html";
}

/**
 * Stop the recorder and release the camera, microphone and audio graph.
 * @param {Session} s
 * @returns {Promise<Blob>} The recording.
 */
async function finishRecording(s) {
  const { recorder } = s;
  if (recorder.state !== "inactive") {
    const stopped = new Promise((resolve) =>
      recorder.addEventListener("stop", resolve, { once: true }),
    );
    recorder.stop();
    await stopped;
  }
  for (const stream of [s.display, s.mic]) {
    for (const track of stream?.getTracks() ?? []) track.stop();
  }
  void s.audioContext.close();
  return new Blob(s.chunks, { type: recorder.mimeType || "video/webm" });
}

/**
 * The metadata POSTed to the feedback endpoint.
 * @param {Session} s
 * @param {Blob} blob
 */
function describe(s, blob) {
  return {
    started_at: new Date(s.startedAt).toISOString(),
    duration_ms: elapsed(s),
    page: {
      url: s.navigations[0].url,
      title: s.title,
      user_agent: navigator.userAgent,
      viewport: s.viewport,
      device_pixel_ratio: window.devicePixelRatio,
    },
    recording: {
      mime_type: blob.type,
      size: blob.size,
      microphone: s.micUsed,
      tab_audio: s.tabAudio,
      filename: `video.${extension(blob)}`,
    },
    navigations: s.navigations,
    comments: s.comments.map((comment) => ({
      ...comment.record,
      text: comment.input.value,
      frame: comment.frame?.record ?? null,
    })),
  };
}

/**
 * Send the recording to the app's backend.
 *
 * On failure the toolbar offers to retry, to save the video locally or to
 * discard it, so the user's feedback is not lost.
 * @param {Session} s
 * @param {Blob} blob
 * @param {ReturnType<typeof describe>} metadata
 */
async function submit(s, blob, metadata) {
  setStatus(s, "Uploading…", []);
  try {
    await send(s, blob, metadata);
  } catch (err) {
    console.error("Feedback upload failed:", err);
    setStatus(s, "Upload failed.", [
      button("Retry", "", () => void submit(s, blob, metadata)),
      button("Save video", "", () => saveVideo(blob)),
      button("Discard", "rxfb-danger", () => teardown(s)),
    ]);
    return;
  }
  setStatus(s, "Thanks! Your feedback was sent.", []);
  setTimeout(() => teardown(s), DONE_DELAY_MS);
}

/**
 * POST the metadata, the video and the frames to the backend in one form,
 * with the session cookie and the tab's client token.
 * @param {Session} s
 * @param {Blob} blob The video.
 * @param {ReturnType<typeof describe>} metadata
 */
async function send(s, blob, metadata) {
  await waitForSession();
  const form = new FormData();
  form.append("metadata", JSON.stringify(metadata));
  form.append("video", blob, metadata.recording.filename);
  for (const comment of s.comments) {
    if (!comment.frame) continue;
    const { blob: image, record } = comment.frame;
    form.append(`frame-${comment.id}`, image, record.filename);
  }
  const response = await fetch(getBackendURL(env.FEEDBACK.endpoint), {
    method: "POST",
    // Partitioned and cross-site session cookies included.
    credentials: "include",
    headers: { "Reflex-Client-Token": getToken() },
    body: form,
  });
  if (!response.ok) {
    throw new Error(`Feedback endpoint answered ${response.status}`);
  }
}

/**
 * Download the recording, when it could not be uploaded.
 * @param {Blob} blob
 */
function saveVideo(blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `feedback-${new Date().toISOString().replace(/[:.]/g, "-")}.${extension(blob)}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/**
 * Replace the toolbar's content with a message and the given buttons.
 * @param {Session} s
 * @param {string} message
 * @param {HTMLButtonElement[]} buttons
 */
function setStatus(s, message, buttons) {
  showMessage(s.ui, message, buttons);
}

/**
 * Replace a toolbar's content with a message and the given buttons.
 * @param {Ui} ui
 * @param {string} message
 * @param {HTMLButtonElement[]} buttons
 */
function showMessage(ui, message, buttons) {
  ui.status.textContent = message;
  ui.actions.replaceChildren(...buttons);
}

/**
 * Tell the user why recording did not start, in the toolbar's place.
 * @param {string} message
 * @param {HTMLButtonElement[]} [actions] Buttons offered besides Dismiss; any
 *   of them also dismisses the notice.
 */
function showNotice(message, actions = []) {
  const ui = buildUi();
  const dismiss = () => {
    clearTimeout(timer);
    ui.root.remove();
  };
  const timer = setTimeout(dismiss, NOTICE_MS);
  for (const action of actions) action.addEventListener("click", dismiss);
  showMessage(ui, message, [...actions, button("Dismiss", "", dismiss)]);
}

/**
 * Remove the feedback UI and forget the session.
 * @param {Session} s
 */
function teardown(s) {
  s.unwatch();
  s.preview.srcObject = null;
  s.ui.root.remove();
  if (session === s) {
    session = null;
    changed();
  }
}

/**
 * @param {Session} s
 * @returns {number} Milliseconds since the recording started.
 */
function elapsed(s) {
  return Date.now() - s.startedAt;
}

/**
 * @param {number} seconds
 * @returns {string} `m:ss`
 */
function formatClock(seconds) {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

/**
 * @param {Blob} blob
 * @returns {string} The file extension for the recording's container.
 */
function extension(blob) {
  return blob.type.startsWith("video/mp4") ? "mp4" : "webm";
}

/**
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string} [className]
 * @returns {HTMLElementTagNameMap[K]}
 */
function element(tag, className) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  return el;
}

/**
 * @param {string} label
 * @param {string} [variant] An extra class name.
 * @param {() => void} [onClick]
 * @returns {HTMLButtonElement}
 */
function button(label, variant = "", onClick) {
  const el = element("button", `rxfb-button ${variant}`.trim());
  el.type = "button";
  el.textContent = label;
  if (onClick) el.addEventListener("click", onClick);
  return el;
}
