/**
 * Feedback recording, for the FeedbackPlugin: records the current tab (with the
 * microphone when the user allows it), lets the user pin comments to regions of
 * the page, and sends the recording to the app's backend.
 *
 * The plugin wraps the app in `FeedbackLauncher`, the button that starts a
 * recording, and puts its settings in `env.json` as `FEEDBACK`. The recording UI
 * is plain DOM appended to the body, so navigating between pages keeps it.
 *
 * Reloading the page ends the tab's capture. The recording is kept in the
 * browser as it is made, so the reloaded page offers to continue it, as another
 * video of the same submission, or to send it.
 */

import env from "$/env.json";
import { getBackendURL, getToken, waitForSession } from "$/utils/state";
import {
  createElement,
  Fragment,
  useEffect,
  useSyncExternalStore,
} from "react";

/**
 * @typedef {object} Frame
 * @property {Blob} blob The image.
 * @property {Record<string, unknown> & {text: string, filename: string}} record
 *   What is reported about it.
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
 * A video of the tab. A recording has one for each time the tab was captured:
 * reloading the page ends a capture, and continuing the recording starts the
 * next.
 * @typedef {object} Part
 * @property {number} timeMs When it started, from the start of the recording.
 * @property {number} durationMs
 * @property {string} mimeType
 * @property {boolean} microphone Whether the user's microphone was recorded.
 * @property {boolean} tabAudio Whether the tab's sound was recorded.
 * @property {boolean} incomplete Whether the browser failed to keep some of
 *   it, which a reload then loses.
 * @property {Blob[]} chunks
 */

/**
 * The tab being captured, and what records it.
 * @typedef {object} Capture
 * @property {MediaStream} display The captured tab.
 * @property {MediaStream | null} mic
 * @property {string} micProblem Why the microphone is off, when it is.
 * @property {Promise<void> | null} micRequest The request for the microphone,
 *   while the browser asks for it.
 * @property {AudioContext} audioContext
 * @property {MediaStreamAudioDestinationNode} mix Every audio source, mixed into
 *   the recording's one audio track.
 * @property {MediaRecorder} recorder
 * @property {HTMLVideoElement} preview Plays the capture, for frames to be drawn from.
 * @property {Part} part The video it records.
 * @property {number} startedAt
 */

/**
 * The comments and videos the user is making, kept in the browser across
 * reloads; and its toolbar.
 * @typedef {object} Session
 * @property {string} id Names the recording where it is kept.
 * @property {() => void} release Lets another tab take the recording.
 * @property {Capture | null} capture The tab's capture, while recording.
 * @property {Part[]} parts
 * @property {number} startedAt
 * @property {number} limitMs The longest the videos may run together.
 * @property {number} limitTimer
 * @property {Comment[]} comments
 * @property {number} nextId
 * @property {{time_ms: number, url: string}[]} navigations
 * @property {string} title The title of the page the recording started on.
 * @property {{width: number, height: number}} viewport
 * @property {boolean} stopping
 * @property {boolean} sent Whether the backend received the recording.
 * @property {() => void} unwatch Stops following the page.
 * @property {number} shownSeconds The seconds the clock shows.
 * @property {(() => void) | null} cancelDrawing Leaves drawing mode, while in it.
 * @property {Ui} ui
 */

/**
 * What is kept of a session: everything but its blobs, which are kept apart.
 * @typedef {object} SavedState
 * @property {number} startedAt
 * @property {string} title
 * @property {{width: number, height: number}} viewport
 * @property {{time_ms: number, url: string}[]} navigations
 * @property {number} nextId
 * @property {boolean} stopped Whether the user had stopped the recording.
 * @property {Omit<Part, "chunks" | "durationMs">[]} parts Each chunk keeps
 *   the video's duration up to its end, so a video runs to its last kept chunk.
 * @property {SavedComment[]} comments
 */

/**
 * A kept chunk of a video.
 * @typedef {object} SavedChunk
 * @property {Blob} blob
 * @property {number} durationMs How long the video runs up to the chunk's end.
 */

/**
 * @typedef {object} SavedComment
 * @property {number} id
 * @property {string} url
 * @property {string} selector
 * @property {{x: number, y: number}} offset
 * @property {{width: number, height: number}} size
 * @property {Record<string, unknown>} record
 * @property {string} text The note, kept apart from its frame, which is kept
 *   with its own record.
 */

/**
 * @typedef {ReturnType<typeof buildUi>} Ui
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
.rxfb-status, .rxfb-actions { display: flex; gap: 6px; align-items: center; padding: 0 6px; font-variant-numeric: tabular-nums; }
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

// The tab's sessionStorage names the recording it is making, which IndexedDB
// holds: both outlive a reload, and the name is the tab's own.
const STORAGE_KEY = "reflex-feedback";
const DB_NAME = "reflex-feedback";
// A recording's state by its id; its videos' chunks by [id, video, chunk]; and
// its comments' frames by [id, comment].
const RECORDINGS = "recordings";
const CHUNKS = "chunks";
const FRAMES = "frames";
const DB_STORES = [RECORDINGS, CHUNKS, FRAMES];
// A recording left behind, as by closing its tab, is deleted after a day.
const STALE_MS = 24 * 60 * 60 * 1000;
// How long a reloaded page waits for the page it replaced to let go of the
// recording. A tab duplicated from one still making it waits this long too,
// then leaves the recording to that tab.
const LOCK_WAIT_MS = 2000;
// Too little left of the time limit to continue the recording.
const MIN_CONTINUE_MS = 1000;

/** @type {Session | null} */
let session = null;
let starting = false;
// Set while a recording the tab kept across a reload is read back, so the
// launcher does not flash before the toolbar returns.
let restoring = savedId() !== null;
// Whether a launcher has begun bringing back the kept recording: once per page.
let restoreStarted = false;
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
  return !session && !starting && !restoring && supported();
}

/**
 * The app, and a button that starts recording feedback on it.
 *
 * The button is not rendered on the server or in browsers that cannot record
 * a tab, and hides while a recording is in progress. Once mounted, it brings
 * back a recording the tab was making before the page reloaded.
 * @param {{children?: import("react").ReactNode}} props
 */
export function FeedbackLauncher({ children }) {
  const shown = useSyncExternalStore(subscribe, launcherShown, () => false);
  useEffect(() => {
    if (restoreStarted) return;
    restoreStarted = true;
    void restoreFeedback();
  }, []);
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
  if (session || starting || restoring || !supported()) return;
  starting = true;
  changed();
  try {
    const display = await requestDisplay(startFeedback, showNotice);
    if (!display) return;
    // Here rather than on every page load, so the database is only opened
    // for the users who record.
    void deleteStale();
    const id = crypto.randomUUID();
    const release = (await claim(id, 0)) ?? (() => {});
    const s = createSession(id, release, {
      startedAt: Date.now(),
      title: document.title,
      viewport: { width: window.innerWidth, height: window.innerHeight },
      navigations: [{ time_ms: 0, url: location.href }],
      nextId: 1,
      stopped: false,
      parts: [],
      comments: [],
    });
    session = s;
    try {
      startCapture(s, display);
    } catch (err) {
      console.error("Feedback recording could not start:", err);
      for (const track of display.getTracks()) track.stop();
      teardown(s);
      showNotice(`Recording could not start: ${err}`);
    }
  } finally {
    starting = false;
    changed();
  }
}

/**
 * Stop the recording in progress, or the one the page kept, and submit it.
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
    // A note still being edited has not had its frame taken, nor has one a
    // reload cut short: on another page, a frame would not show it.
    if (
      s.capture &&
      comment.url === location.href &&
      comment.input.value !== comment.capturedText
    )
      captureFrame(s, comment);
  }
  setStatus(s, "Finishing…", []);
  await Promise.all(s.comments.map((comment) => comment.capturing));
  await finishCapture(s);
  void save(s);
  await submit(s);
}

/**
 * Bring back the recording the tab was making before the page reloaded, with
 * its comments, and offer to continue or send it.
 * @returns {Promise<void>}
 */
async function restoreFeedback() {
  const id = savedId();
  if (!id) return;
  try {
    const release = await claim(id, LOCK_WAIT_MS);
    if (!release) {
      // The tab this one was duplicated from, whose sessionStorage it copied,
      // is making the recording.
      forgetId();
      return;
    }
    const saved = await load(id);
    if (!saved || session) {
      release();
      if (!saved) forgetId();
      return;
    }
    const s = createSession(
      id,
      release,
      saved.state,
      saved.parts,
      saved.frames,
    );
    session = s;
    offerToResume(s, saved.state.stopped ? "stopped" : "reloaded");
  } finally {
    restoring = false;
    changed();
  }
}

/**
 * Record the tab again, as the next video of a recording the page kept.
 * @param {Session} s
 * @returns {Promise<void>}
 */
async function continueFeedback(s) {
  if (s.capture || s.stopping || starting) return;
  starting = true;
  setStatus(s, "Pick this tab to continue…", []);
  let reported = false;
  try {
    const display = await requestDisplay(
      () => continueFeedback(s),
      (message, actions = []) => {
        reported = true;
        setStatus(s, message, [...actions, ...resumeButtons(s, "reloaded")]);
      },
    );
    if (!display) {
      if (!reported) offerToResume(s, "reloaded");
      return;
    }
    try {
      startCapture(s, display);
    } catch (err) {
      console.error("Feedback recording could not continue:", err);
      for (const track of display.getTracks()) track.stop();
      setStatus(s, `Recording could not continue: ${err}`, [
        ...resumeButtons(s, "reloaded"),
      ]);
    }
  } finally {
    starting = false;
  }
}

/**
 * Show what the page kept of a recording, and what can be done with it.
 * @param {Session} s
 * @param {"reloaded" | "stopped"} why The recording was paused by a reload, or
 *   had been stopped.
 */
function offerToResume(s, why) {
  for (const comment of s.comments) comment.input.readOnly = true;
  const message =
    why === "stopped"
      ? "Your feedback was not sent before the page reloaded."
      : "Reloading the page paused the recording.";
  setStatus(
    s,
    s.parts.some((part) => part.incomplete)
      ? `${message} The browser could not keep all of it.`
      : message,
    resumeButtons(s, why),
  );
}

/**
 * The buttons offered for a recording the page kept.
 * @param {Session} s
 * @param {"reloaded" | "stopped"} why
 * @returns {HTMLButtonElement[]}
 */
function resumeButtons(s, why) {
  const buttons = [];
  if (why === "reloaded" && s.limitMs - recordedMs(s) >= MIN_CONTINUE_MS) {
    buttons.push(
      button("Continue recording", "", () => void continueFeedback(s)),
    );
  }
  if (recordedParts(s).length) {
    buttons.push(button("Send", "", () => void stopFeedback()));
  }
  buttons.push(button("Discard", "rxfb-danger", () => teardown(s)));
  return buttons;
}

/**
 * Ask the browser for the current tab.
 * @param {() => void} retry Asks again, for the button offered when the tab's
 *   sound could not be recorded.
 * @param {(message: string, actions?: HTMLButtonElement[]) => void} report
 *   Tells the user why recording did not start.
 * @returns {Promise<MediaStream | null>} The tab, or null when it was not shared.
 */
async function requestDisplay(retry, report) {
  try {
    return await navigator.mediaDevices.getDisplayMedia(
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
      report(`Recording the tab with its sound failed (${name || err}).`, [
        button("Record without sound", "", () => void retry()),
      ]);
    } else {
      console.error("Feedback recording could not start:", err);
      report(
        name === "NotFoundError"
          ? "Your browser found nothing it may record. On macOS, allow it under System Settings → Privacy & Security → Screen & System Audio Recording, then restart the browser."
          : `Recording could not start: ${err}`,
      );
    }
    return null;
  }
}

/**
 * Create a session with its toolbar, from a new or kept recording.
 * @param {string} id
 * @param {() => void} release Lets go of the recording's lock.
 * @param {SavedState} state
 * @param {Part[]} [parts] The kept videos.
 * @param {Map<number, Frame>} [frames] Each kept comment's frame.
 * @returns {Session}
 */
function createSession(id, release, state, parts = [], frames = new Map()) {
  /** @type {Session} */
  const s = {
    id,
    release,
    capture: null,
    parts,
    startedAt: state.startedAt,
    limitMs: env.FEEDBACK.max_duration * 1000,
    limitTimer: 0,
    comments: [],
    nextId: state.nextId,
    navigations: state.navigations,
    title: state.title,
    viewport: state.viewport,
    stopping: false,
    sent: false,
    unwatch: () => {},
    shownSeconds: -1,
    cancelDrawing: null,
    ui: buildUi(),
  };
  s.ui.add.addEventListener("click", () =>
    s.cancelDrawing ? endDrawing(s) : beginDrawing(s),
  );
  s.ui.stop.addEventListener("click", () => void stopFeedback());
  s.ui.mic.addEventListener("click", () => void toggleMic(s));
  for (const saved of state.comments) {
    const comment = showComment(s, {
      id: saved.id,
      // Not in the page, so the comment finds its anchor by its selector.
      anchor: element("div"),
      url: saved.url,
      selector: saved.selector,
      offset: saved.offset,
      size: saved.size,
      record: saved.record,
    });
    comment.input.value = saved.text;
    comment.frame = frames.get(saved.id) ?? null;
    comment.capturedText = comment.frame?.record.text ?? null;
  }
  try {
    sessionStorage.setItem(STORAGE_KEY, id);
  } catch (err) {
    console.warn("The feedback recording will not outlive a reload:", err);
  }
  window.addEventListener("beforeunload", warnBeforeUnload);
  s.unwatch = watch(s);
  return s;
}

/**
 * Ask before leaving the page while the tab is being recorded: the capture
 * ends with the page.
 * @param {BeforeUnloadEvent} event
 */
function warnBeforeUnload(event) {
  if (!session?.capture || session.stopping) return;
  event.preventDefault();
  // Older browsers ask only when this is set.
  event.returnValue = "";
}

/**
 * Create the recorder of a captured tab, with the audio mix it records.
 *
 * Every audio source goes through one mix, so the recording has a single
 * audio track from the start and the microphone can join or mute later.
 * @param {MediaStream} display The captured tab.
 * @returns {{audioContext: AudioContext, mix: MediaStreamAudioDestinationNode, recorder: MediaRecorder, mimeType: string | undefined}}
 */
function createRecorder(display) {
  const audioContext = new AudioContext();
  try {
    const mix = audioContext.createMediaStreamDestination();
    // Chromium records nothing while the audio track has no source, as when
    // neither the tab's sound nor the microphone is shared: feed it silence.
    const silence = audioContext.createConstantSource();
    silence.offset.value = 0;
    silence.connect(mix);
    silence.start();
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
    return { audioContext, mix, recorder, mimeType };
  } catch (err) {
    // No capture holds the mix yet, to release it.
    void audioContext.close();
    throw err;
  }
}

/**
 * Start recording a captured tab, as the session's next video.
 * @param {Session} s
 * @param {MediaStream} display The captured tab.
 */
function startCapture(s, display) {
  const config = env.FEEDBACK;
  const { audioContext, mix, recorder, mimeType } = createRecorder(display);
  // Plays the captured tab off-screen, for comments' frames to be drawn from.
  const preview = document.createElement("video");
  preview.muted = true;
  preview.srcObject = new MediaStream(display.getVideoTracks());
  void preview.play();
  const startedAt = Date.now();
  // The recording starts with its first video.
  if (!s.parts.length) s.startedAt = startedAt;
  /** @type {Part} */
  const part = {
    timeMs: startedAt - s.startedAt,
    durationMs: 0,
    mimeType: recorder.mimeType || mimeType || "video/webm",
    microphone: false,
    tabAudio: display.getAudioTracks().length > 0,
    incomplete: false,
    chunks: [],
  };
  /** @type {Capture} */
  const c = {
    display,
    mic: null,
    micProblem: "",
    micRequest: null,
    audioContext,
    mix,
    recorder,
    preview,
    part,
    startedAt,
  };
  // Each chunk is kept as it arrives, so a reload loses at most a second.
  recorder.addEventListener("dataavailable", (event) => {
    if (!event.data.size) return;
    part.mimeType = event.data.type || part.mimeType;
    part.chunks.push(event.data);
    part.durationMs = Date.now() - c.startedAt;
    void saveChunk(s, part, part.chunks.length - 1);
  });
  s.parts.push(part);
  s.capture = c;
  showControls(s);
  s.ui.mic.hidden = !config.microphone;
  renderMic(s);
  // Starting the mix may need the user's gesture, which started the recording.
  void audioContext.resume();
  // Not awaited: the toolbar works while the browser asks for the microphone,
  // which joins the mix once allowed.
  if (config.microphone) void enableMic(s);
  // A timer rather than the frame loop, which pauses while the tab is hidden.
  s.limitTimer = window.setTimeout(
    () => void stopFeedback(),
    s.limitMs - recordedMs(s),
  );
  // The browser's own "Stop sharing" button ends the track.
  display.getVideoTracks()[0].addEventListener("ended", () => {
    if (s.capture === c) void stopFeedback();
  });
  recorder.start(1000);
  noteNavigation(s);
  void save(s);
}

/**
 * Ask for the microphone and add it to the recording's audio, once at a time.
 * @param {Session} s
 * @returns {Promise<void>}
 */
function enableMic(s) {
  const c = s.capture;
  if (!c) return Promise.resolve();
  c.micRequest ??= requestMic(s, c).finally(() => {
    c.micRequest = null;
  });
  return c.micRequest;
}

/**
 * Ask for the microphone and add it to the capture's audio.
 * @param {Session} s
 * @param {Capture} c
 */
async function requestMic(s, c) {
  try {
    const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
    if (s.capture !== c || s.stopping) {
      for (const track of mic.getTracks()) track.stop();
      return;
    }
    const source = c.audioContext.createMediaStreamSource(mic);
    source.connect(c.mix);
    c.mic = mic;
    // The browser ends the track when the device goes away or access is
    // revoked: let the button ask for the microphone again.
    mic.getAudioTracks()[0].addEventListener("ended", () => {
      if (c.mic !== mic) return;
      source.disconnect();
      c.mic = null;
      c.micProblem = "The microphone stopped. Click to turn it on again.";
      renderMic(s);
    });
    c.part.microphone = true;
    c.micProblem = "";
    void save(s);
  } catch (err) {
    console.info("Recording without the microphone:", err);
    c.micProblem =
      err instanceof DOMException && err.name === "NotAllowedError"
        ? "Microphone blocked. Allow it in the browser (and on macOS, System Settings → Privacy & Security → Microphone), then click to retry."
        : "No microphone available. Click to retry.";
  }
  // Starting the mix may need the user's gesture; most calls come from one.
  void c.audioContext.resume();
  renderMic(s);
}

/**
 * Mute or unmute the microphone, or ask for it when it is off.
 * @param {Session} s
 */
async function toggleMic(s) {
  const track = s.capture?.mic?.getAudioTracks()[0];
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
  const c = s.capture;
  const heard = c?.mic?.getAudioTracks()[0]?.enabled ?? false;
  const { mic } = s.ui;
  mic.classList.toggle("rxfb-muted", !heard);
  mic.innerHTML = heard ? MIC_ICON : `${MIC_OFF_ICON}<span>Muted</span>`;
  const label = heard
    ? "Mute microphone"
    : c?.mic
      ? "Unmute microphone"
      : c?.micProblem || "Turn on the microphone";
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
  const actions = element("div", "rxfb-actions");
  const mic = button("", "rxfb-mic");
  const add = button("Add comment");
  add.setAttribute("aria-pressed", "false");
  const stop = button("Stop", "rxfb-danger");
  const dot = element("span", "rxfb-dot");
  const clock = element("span");
  clock.title = "Time left";
  toolbar.append(status, actions);
  root.append(layer, surface, toolbar);
  document.body.append(root);
  return {
    root,
    layer,
    surface,
    toolbar,
    status,
    dot,
    clock,
    actions,
    mic,
    add,
    stop,
  };
}

/**
 * Show the recording's clock and controls in the toolbar, and let the user
 * edit their notes.
 * @param {Session} s
 */
function showControls(s) {
  const { ui } = s;
  ui.status.replaceChildren(ui.dot, ui.clock);
  ui.actions.replaceChildren(ui.mic, ui.add, ui.stop);
  for (const comment of s.comments) comment.input.readOnly = false;
  s.shownSeconds = -1;
  updateClock(s);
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
 * Show the time left, while recording.
 * @param {Session} s
 */
function updateClock(s) {
  if (!s.capture || s.stopping) return;
  const seconds = Math.ceil(Math.max(0, s.limitMs - recordedMs(s)) / 1000);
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
  if (!s.capture || s.stopping) return;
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
  const url = location.href;
  const selector = cssPath(anchor);
  const comment = showComment(s, {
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
  });
  comment.input.focus();
  void save(s);
}

/**
 * Show a comment's box and note over the page.
 * @param {Session} s
 * @param {Pick<Comment, "id" | "anchor" | "url" | "selector" | "offset" | "size" | "record">} fields
 * @returns {Comment}
 */
function showComment(s, fields) {
  const { id, size } = fields;
  const el = element("div", "rxfb-comment");
  el.style.width = `${size.width}px`;
  el.style.height = `${size.height}px`;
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
  /** @type {Comment} */
  const comment = {
    ...fields,
    el,
    input,
    placed: "",
    above: false,
    frame: null,
    capturedText: null,
    capturing: Promise.resolve(),
  };
  // Kept as it is typed, as a reload does not leave the note first.
  input.addEventListener("input", () => void save(s));
  // Leaving the note is when the user is done adding or editing it.
  input.addEventListener("blur", () => {
    if (s.capture && !s.stopping && input.value !== comment.capturedText)
      captureFrame(s, comment);
  });
  remove.addEventListener("click", () => {
    if (!s.capture || s.stopping) return;
    s.comments.splice(s.comments.indexOf(comment), 1);
    el.remove();
    void save(s);
  });
  s.comments.push(comment);
  placeAll([comment]);
  return comment;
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
  const { preview } = /** @type {Capture} */ (s.capture);
  const text = comment.input.value;
  const timeMs = elapsed(s);
  const url = location.href;
  comment.capturedText = text;
  // The stream's frame now, kept for when the page changes before it catches
  // up: leaving the note by following a link navigates during the wait.
  const early = drawFrame(preview);
  const settled = streamCaughtUp(preview);
  // Chained, so an earlier capture that finishes later cannot win.
  comment.capturing = comment.capturing.then(async () => {
    await settled;
    const canvas =
      location.href === url ? (drawFrame(preview) ?? early) : early;
    const image = canvas && (await encodeFrame(canvas));
    if (!image) {
      void save(s);
      return;
    }
    const { blob, width, height } = image;
    /** @type {Frame} */
    const frame = {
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
    comment.frame = frame;
    // With its record, so the two are kept or lost together.
    void save(s, (stores) => stores[FRAMES].put(frame, [s.id, comment.id]));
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
 * Stop recording the tab, if it is, and release the tab, the microphone and
 * the audio graph.
 * @param {Session} s
 * @returns {Promise<void>}
 */
async function finishCapture(s) {
  const c = s.capture;
  if (!c) return;
  const { recorder } = c;
  if (recorder.state !== "inactive") {
    const stopped = new Promise((resolve) =>
      recorder.addEventListener("stop", resolve, { once: true }),
    );
    recorder.stop();
    await stopped;
  }
  c.part.durationMs = Date.now() - c.startedAt;
  releaseCapture(c);
  s.capture = null;
}

/**
 * Stop a capture's tracks and audio graph.
 * @param {Capture} c
 */
function releaseCapture(c) {
  for (const stream of [c.display, c.mic]) {
    for (const track of stream?.getTracks() ?? []) track.stop();
  }
  void c.audioContext.close();
  c.preview.srcObject = null;
}

/**
 * The videos that recorded anything: a capture ended by a reload within its
 * first second has none.
 * @param {Session} s
 * @returns {Part[]}
 */
function recordedParts(s) {
  return s.parts.filter((part) => part.chunks.length);
}

/**
 * @param {Session} s
 * @returns {number} How long the videos run together, the one being recorded
 *   up to now.
 */
function recordedMs(s) {
  let total = 0;
  for (const part of s.parts) {
    total +=
      part === s.capture?.part
        ? Date.now() - s.capture.startedAt
        : part.durationMs;
  }
  return total;
}

/**
 * The metadata POSTed to the feedback endpoint.
 * @param {Session} s
 * @param {Part[]} parts The videos sent.
 * @param {Blob[]} videos
 */
function describe(s, parts, videos) {
  const last = parts[parts.length - 1];
  return {
    started_at: new Date(s.startedAt).toISOString(),
    duration_ms: last.timeMs + last.durationMs,
    page: {
      url: s.navigations[0].url,
      title: s.title,
      user_agent: navigator.userAgent,
      viewport: s.viewport,
      device_pixel_ratio: window.devicePixelRatio,
    },
    recordings: parts.map((part, i) => ({
      time_ms: part.timeMs,
      duration_ms: part.durationMs,
      mime_type: videos[i].type,
      size: videos[i].size,
      microphone: part.microphone,
      tab_audio: part.tabAudio,
      filename: `video-${i + 1}.${extension(videos[i].type)}`,
    })),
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
 * On failure the toolbar offers to retry, to save the videos locally or to
 * discard them, so the user's feedback is not lost.
 * @param {Session} s
 */
async function submit(s) {
  const parts = recordedParts(s);
  if (!parts.length) {
    setStatus(s, "Nothing was recorded.", [
      button("Close", "", () => teardown(s)),
    ]);
    return;
  }
  const videos = parts.map(
    (part) => new Blob(part.chunks, { type: part.mimeType }),
  );
  const metadata = describe(s, parts, videos);
  setStatus(s, "Uploading…", []);
  try {
    await send(s, videos, metadata);
  } catch (err) {
    console.error("Feedback upload failed:", err);
    setStatus(s, "Upload failed.", [
      button("Retry", "", () => void submit(s)),
      button("Save video", "", () => saveVideos(videos)),
      button("Discard", "rxfb-danger", () => teardown(s)),
    ]);
    return;
  }
  s.sent = true;
  void forget(s.id);
  setStatus(s, "Thanks! Your feedback was sent.", []);
  setTimeout(() => teardown(s), DONE_DELAY_MS);
}

/**
 * POST the metadata, the videos and the frames to the backend in one form,
 * with the session cookie and the tab's client token.
 * @param {Session} s
 * @param {Blob[]} videos
 * @param {ReturnType<typeof describe>} metadata
 */
async function send(s, videos, metadata) {
  await waitForSession();
  const form = new FormData();
  form.append("metadata", JSON.stringify(metadata));
  metadata.recordings.forEach((recording, i) => {
    form.append(`video-${i + 1}`, videos[i], recording.filename);
  });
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
 * Download the videos, when they could not be uploaded.
 * @param {Blob[]} videos
 */
function saveVideos(videos) {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  videos.forEach((video, i) => {
    const url = URL.createObjectURL(video);
    const link = document.createElement("a");
    link.href = url;
    link.download = `feedback-${stamp}-${i + 1}.${extension(video.type)}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  });
}

/**
 * Remove the feedback UI, forget the session and delete what the page kept
 * of it.
 * @param {Session} s
 */
function teardown(s) {
  s.unwatch();
  clearTimeout(s.limitTimer);
  if (s.capture) releaseCapture(s.capture);
  s.capture = null;
  s.ui.root.remove();
  if (!s.sent) void forget(s.id);
  s.release();
  if (session === s) {
    session = null;
    window.removeEventListener("beforeunload", warnBeforeUnload);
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

/** @returns {string | null} The recording the tab was making, if any. */
function savedId() {
  try {
    return sessionStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** Forget the recording the tab was making. */
function forgetId() {
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Nothing was kept.
  }
}

/** @type {Promise<IDBDatabase | null> | null} */
let database = null;

/**
 * Open the database recordings are kept in.
 * @returns {Promise<IDBDatabase | null>} The database, or null where the
 *   browser keeps none, as in some private windows.
 */
function openDatabase() {
  database ??= new Promise((resolve) => {
    if (typeof indexedDB === "undefined") {
      resolve(null);
      return;
    }
    /** @param {unknown} err */
    const unavailable = (err) => {
      console.warn("The feedback recording will not outlive a reload:", err);
      resolve(null);
    };
    /** @type {IDBOpenDBRequest} */
    let request;
    try {
      request = indexedDB.open(DB_NAME, 1);
    } catch (err) {
      // Firefox refuses to open one in some private windows.
      unavailable(err);
      return;
    }
    request.onupgradeneeded = () => {
      const db = request.result;
      db.createObjectStore(RECORDINGS, { keyPath: "id" });
      db.createObjectStore(CHUNKS);
      db.createObjectStore(FRAMES);
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => unavailable(request.error);
  });
  return database;
}

/**
 * Run a transaction on the recordings' stores.
 * @param {IDBTransactionMode} mode
 * @param {(stores: Record<string, IDBObjectStore>) => void} body Makes the
 *   transaction's requests.
 * @returns {Promise<boolean>} Whether it completed.
 */
async function transact(mode, body) {
  const db = await openDatabase();
  if (!db) return false;
  return new Promise((resolve) => {
    try {
      const transaction = db.transaction(DB_STORES, mode);
      transaction.oncomplete = () => resolve(true);
      transaction.onerror = transaction.onabort = () => {
        console.warn(
          "Keeping the feedback recording failed:",
          transaction.error,
        );
        resolve(false);
      };
      body(
        Object.fromEntries(
          DB_STORES.map((name) => [name, transaction.objectStore(name)]),
        ),
      );
    } catch (err) {
      console.warn("Keeping the feedback recording failed:", err);
      resolve(false);
    }
  });
}

/**
 * The keys of a recording's chunks or frames.
 * @param {string} id
 * @returns {IDBKeyRange}
 */
function keysOf(id) {
  // An array key sorts after every number, so [id, []] follows [id, ...].
  return IDBKeyRange.bound([id], [id, []]);
}

/**
 * Keep a session's state, while it is the tab's and not yet sent.
 * @param {Session} s
 * @param {(stores: Record<string, IDBObjectStore>) => void} [put] Keeps more
 *   in the same transaction, so it is kept only with the state.
 * @returns {Promise<boolean>} Whether it was kept.
 */
async function save(s, put) {
  if (session !== s || s.sent) return false;
  /** @type {SavedState} */
  const state = {
    startedAt: s.startedAt,
    title: s.title,
    viewport: s.viewport,
    navigations: s.navigations,
    nextId: s.nextId,
    stopped: s.stopping,
    parts: s.parts.map(({ chunks, durationMs, ...part }) => part),
    comments: s.comments.map((comment) => ({
      id: comment.id,
      url: comment.url,
      selector: comment.selector,
      offset: comment.offset,
      size: comment.size,
      record: comment.record,
      text: comment.input.value,
    })),
  };
  return transact("readwrite", (stores) => {
    stores[RECORDINGS].put({ id: s.id, updatedAt: Date.now(), state });
    put?.(stores);
  });
}

/**
 * Keep a video's latest chunk, with the session's state. Once one cannot be
 * kept, as when the browser's storage is full, the video's later chunks are
 * not either: they would not play without it.
 * @param {Session} s
 * @param {Part} part
 * @param {number} index The chunk's index.
 * @returns {Promise<void>}
 */
async function saveChunk(s, part, index) {
  if (part.incomplete) return;
  /** @type {SavedChunk} */
  const chunk = { blob: part.chunks[index], durationMs: part.durationMs };
  const key = [s.id, s.parts.indexOf(part), index];
  const kept = await save(s, (stores) => stores[CHUNKS].put(chunk, key));
  if (!kept && session === s && !s.sent) {
    part.incomplete = true;
    void save(s);
  }
}

/**
 * Read back a kept recording. A video runs to the chunk before the first one
 * missing.
 * @param {string} id
 * @returns {Promise<{state: SavedState, parts: Part[], frames: Map<number, Frame>} | null>}
 */
async function load(id) {
  /** @type {Record<string, IDBRequest>} */
  const requests = {};
  const done = await transact("readonly", (stores) => {
    requests.recording = stores[RECORDINGS].get(id);
    requests.chunks = stores[CHUNKS].getAll(keysOf(id));
    requests.chunkKeys = stores[CHUNKS].getAllKeys(keysOf(id));
    requests.frames = stores[FRAMES].getAll(keysOf(id));
    requests.frameKeys = stores[FRAMES].getAllKeys(keysOf(id));
  });
  const recording = done ? requests.recording.result : undefined;
  if (!recording) return null;
  /** @type {SavedState} */
  const state = recording.state;
  /** @type {Part[]} */
  const parts = state.parts.map((part) => ({
    ...part,
    durationMs: 0,
    chunks: [],
  }));
  // Keys sort by video, then chunk.
  requests.chunkKeys.result.forEach(
    (/** @type {[string, number, number]} */ [, video, index], i) => {
      const part = parts[video];
      if (!part) return;
      if (index !== part.chunks.length) {
        part.incomplete = true;
        return;
      }
      /** @type {SavedChunk} */
      const chunk = requests.chunks.result[i];
      part.chunks.push(chunk.blob);
      part.durationMs = chunk.durationMs;
    },
  );
  /** @type {Map<number, Frame>} */
  const frames = new Map(
    requests.frameKeys.result.map(
      (/** @type {[string, number]} */ key, /** @type {number} */ i) => [
        key[1],
        requests.frames.result[i],
      ],
    ),
  );
  return { state, parts, frames };
}

/**
 * Delete a kept recording, and the tab's name for it.
 * @param {string} id
 * @returns {Promise<void>}
 */
async function forget(id) {
  if (savedId() === id) forgetId();
  await transact("readwrite", (stores) => {
    stores[RECORDINGS].delete(id);
    stores[CHUNKS].delete(keysOf(id));
    stores[FRAMES].delete(keysOf(id));
  });
}

/**
 * Delete the recordings no tab has kept for a day, as those of closed tabs.
 * @returns {Promise<void>}
 */
async function deleteStale() {
  /** @type {IDBRequest | null} */
  let request = null;
  if (
    !(await transact("readonly", (stores) => {
      request = stores[RECORDINGS].getAll();
    }))
  ) {
    return;
  }
  // A tab left open on a recording it kept may still send it.
  const held = new Set(
    ((await navigator.locks?.query())?.held ?? []).map((lock) => lock.name),
  );
  const cutoff = Date.now() - STALE_MS;
  for (const recording of request?.result ?? []) {
    if (recording.updatedAt < cutoff && !held.has(lockName(recording.id))) {
      await forget(recording.id);
    }
  }
}

/**
 * @param {string} id A recording's id.
 * @returns {string} The name of the lock the tab making the recording holds.
 */
function lockName(id) {
  return `${DB_NAME}:${id}`;
}

/**
 * Take a recording for this tab, so that a tab duplicated from it, which
 * copies its sessionStorage, does not make the same recording.
 * @param {string} id
 * @param {number} waitMs How long to wait for the lock while another page
 *   holds it.
 * @returns {Promise<(() => void) | null>} Lets go of the recording, or null
 *   when another page held it throughout.
 */
function claim(id, waitMs) {
  // Only secure contexts have locks, as only they can record a tab.
  if (!navigator.locks) return Promise.resolve(() => {});
  return new Promise((resolve) => {
    navigator.locks
      .request(
        lockName(id),
        waitMs
          ? { signal: AbortSignal.timeout(waitMs) }
          : { ifAvailable: true },
        (lock) =>
          lock && new Promise((release) => resolve(() => release(undefined))),
      )
      // Settles once the lock is let go of, when resolving changes nothing;
      // or at once, when it was not granted.
      .then(
        () => resolve(null),
        () => resolve(null),
      );
  });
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
 * @param {number} seconds
 * @returns {string} `m:ss`
 */
function formatClock(seconds) {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

/**
 * @param {string} mimeType A video's type.
 * @returns {string} The file extension for the video's container.
 */
function extension(mimeType) {
  return mimeType.startsWith("video/mp4") ? "mp4" : "webm";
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
