/**
 * Feedback recording, for the FeedbackPlugin: records the current tab (with the
 * microphone when the user allows it), lets the user pin comments to regions of
 * the page, and sends the recording to the app's backend.
 *
 * This module has no look of its own: the UI is written in Python, in `ui.py`
 * or by the app. It reads the recorder's state with `useFeedback` and calls the
 * exported actions, which `recorder.py` wraps as Vars, so renaming any of them
 * or a field of `FeedbackState` means changing it there too. An action that the
 * recorder's status does not allow does nothing, as a UI may offer any of them
 * at any time.
 *
 * The plugin renders the UI beside the app's pages, in `FeedbackRoot`, so
 * navigating between them keeps it, and puts its settings in `env.json` as
 * `FEEDBACK`.
 *
 * Reloading the page ends the tab's capture. The recording is kept in the
 * browser as it is made, so the reloaded page offers to continue it, as another
 * video of the same submission, or to send it.
 */

import env from "$/env.json";
import { getBackendURL, getToken, waitForSession } from "$/utils/state";
import {
  createElement,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

/**
 * What the UI shows: the fields `recorder.py` documents.
 * @typedef {object} FeedbackState
 * @property {"unavailable" | "idle" | "starting" | "recording" | "paused" | "resuming" | "unsent" | "finishing" | "uploading" | "failed" | "empty" | "sent"} status
 * @property {"" | "no_sound" | "no_source" | "failed"} problem Why the tab
 *   could not be recorded, when it was last asked for.
 * @property {string} error The browser's description of the problem.
 * @property {"" | "not_accepting" | "sign_in_required" | "too_large" | "refused"} refusal
 *   Why the app refused the last upload, when it did: sending it again soon
 *   would not get past that.
 * @property {number} timeLeft Seconds left of the time limit.
 * @property {"disabled" | "off" | "muted" | "on"} microphone
 * @property {"" | "blocked" | "unavailable" | "ended"} microphoneProblem Why
 *   the microphone is off, when it is.
 * @property {boolean} drawing Whether the user is drawing a comment's box.
 * @property {boolean} paused Whether recording is paused while sharing the tab.
 * @property {{id: number, text: string}[]} comments
 * @property {boolean} canResume Whether enough of the time limit is left to
 *   continue a paused recording.
 * @property {boolean} canSend Whether anything was recorded.
 * @property {boolean} incomplete Whether the browser failed to keep some of
 *   the recording, which a reload then lost.
 */

/**
 * @typedef {object} Frame
 * @property {Blob} blob The image.
 * @property {Record<string, unknown> & {text: string, filename: string}} record
 *   What is reported about it.
 * @property {PagePicture} [page] What the comment's note is painted on when no
 *   frame was taken that shows it. An earlier version's recordings have none.
 */

/**
 * The page as it was when a comment's box was drawn or moved.
 * @typedef {object} PagePicture
 * @property {Blob} blob
 * @property {number} timeMs When it was taken, from the start of the recording.
 * @property {{x: number, y: number, width: number, height: number} | null} box
 *   Where the comment's box is in the picture, unless that is not known.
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
 * @property {string} text The note.
 * @property {HTMLElement | null} el The box, while the UI shows the comment.
 * @property {number} noteHeight Room the note needs under the box before it
 *   flips above.
 * @property {boolean} drawn Whether the user just drew it, so its note takes
 *   the focus when the UI shows it.
 * @property {string} placed The transform last written, to skip identical writes.
 * @property {string} placement Whether the note belongs above or below the box.
 * @property {Frame | null} frame The latest frame captured for the comment.
 * @property {Frame | null} keptFrame The frame last given to the browser to keep.
 * @property {string | null} capturedText The text when the user last finished
 *   the note.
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
 * @property {FeedbackState["microphoneProblem"]} micProblem
 * @property {Promise<void> | null} micRequest The request for the microphone,
 *   while the browser asks for it.
 * @property {AudioContext} audioContext
 * @property {MediaStreamAudioDestinationNode} mix Every audio source, mixed into
 *   the recording's one audio track.
 * @property {MediaRecorder} recorder
 * @property {HTMLVideoElement} preview Plays the capture, for frames to be drawn from.
 * @property {Part} part The video it records.
 */

/**
 * The comments and videos the user is making, kept in the browser across
 * reloads.
 * @typedef {object} Session
 * @property {string} id Names the recording where it is kept.
 * @property {() => void} release Lets another tab take the recording.
 * @property {Capture | null} capture The tab's capture, while recording.
 * @property {Part[]} parts
 * @property {number} startedAt
 * @property {number} limitMs The longest the videos may run together.
 * @property {number} limitTimer
 * @property {number | null} pausedAt
 * @property {number} pausedMs
 * @property {Comment[]} comments
 * @property {number} nextId
 * @property {{time_ms: number, url: string}[]} navigations
 * @property {string} title The title of the page the recording started on.
 * @property {{width: number, height: number}} viewport
 * @property {boolean} muted
 * @property {"resume" | "stay-paused" | null} discardPrompt Action on Keep.
 * @property {boolean} stopping
 * @property {boolean} sent Whether the backend received the recording.
 * @property {() => void} unwatch Stops following the page.
 */

/**
 * What is kept of a session: everything but its blobs, which are kept apart.
 * @typedef {object} SavedState
 * @property {number | null} [pausedAt]
 * @property {number} [pausedMs]
 * @property {boolean} [muted]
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
// Events after which comment boxes may need to follow their anchors.
const MOVE_EVENTS = [
  "scroll",
  "resize",
  "load",
  "transitionend",
  "animationend",
];
// About a page's CSS width: a Retina capture is twice that, which text does not need.
const FRAME_MAX_WIDTH = 1280;
// WebP is about half the size of JPEG for screenshots. Browsers that cannot
// encode it (Safari) hand back PNG instead, so they fall back to JPEG.
const FRAME_TYPES = ["image/webp", "image/jpeg"];
const FRAME_QUALITY = 0.75;
const FRAME_EXTENSIONS = { "image/webp": "webp", "image/jpeg": "jpg" };
// The page's picture is encoded while the user waits, which JPEG does fastest.
const PAGE_TYPE = "image/jpeg";
// A frame is taken from the first video frame after FRAME_SETTLE_MS, or at
// FRAME_WAIT_MS when the tab delivers none.
const FRAME_SETTLE_MS = 100;
const FRAME_WAIT_MS = 300;
// How a note is painted on its page's picture, in the picture's pixels.
const NOTE_COLORS = { box: "#0088ff", card: "#1c1c1e", text: "#ffffff" };
const NOTE_FONT = "16px system-ui, sans-serif";
const NOTE_LINE_HEIGHT = 22;
const NOTE_WIDTH = 264;
const NOTE_PADDING = 12;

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
// The refusals the backend's 4xx answers name.
const REFUSALS = new Set([
  "not_accepting",
  "sign_in_required",
  "too_large",
  "refused",
]);
// Too little left of the time limit to continue the recording.
const MIN_CONTINUE_MS = 1000;

/** @type {Session | null} */
let session = null;
let starting = false;
// Set while a recording the tab kept across a reload is read back, so the
// launcher does not flash before the recording returns.
let restoring = savedId() !== null;
// Whether the UI has begun bringing back the kept recording: once per page.
let restoreStarted = false;
// Cleared once asking for the tab with its sound fails, so later recordings on
// the page ask for video only.
let withTabAudio = true;
/** @type {Set<() => void>} */
const listeners = new Set();

/** @type {Readonly<FeedbackState>} */
const IDLE = {
  status: "idle",
  problem: "",
  error: "",
  refusal: "",
  timeLeft: 0,
  microphone: "off",
  microphoneProblem: "",
  drawing: false,
  paused: false,
  comments: [],
  canResume: false,
  canSend: false,
  incomplete: false,
};
/** @type {Readonly<FeedbackState>} */
let state = IDLE;
// Takes back a problem shown while nothing is being recorded.
let noticeTimer = 0;
// The element the UI is in, whose changes and elements are not the page's.
/** @type {HTMLElement | null} */
let uiRoot = null;

/**
 * Change what the UI shows.
 * @param {Partial<FeedbackState>} patch
 */
function publish(patch) {
  state = { ...state, ...patch };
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

/** @returns {FeedbackState["status"]} */
function currentStatus() {
  return state.status === "idle" && (restoring || !supported())
    ? "unavailable"
    : state.status;
}

/**
 * Read a field of the recorder's state, rendering again when it changes.
 *
 * On the server, and so while the page hydrates, the recorder is unavailable.
 * @template {keyof FeedbackState} K
 * @param {K} field
 * @returns {FeedbackState[K]}
 */
export function useFeedback(field) {
  return useSyncExternalStore(
    subscribe,
    () =>
      field === "status"
        ? /** @type {FeedbackState[K]} */ (currentStatus())
        : state[field],
    () =>
      field === "status"
        ? /** @type {FeedbackState[K]} */ ("unavailable")
        : IDLE[field],
  );
}

// The UI's root is in the browser's top layer, so nothing on the page covers
// it, while it stays in the app's tree, where it takes the app's theme. It has
// no size of its own: what it holds is positioned against the window.
/** @type {import("react").CSSProperties} */
const ROOT_STYLE = {
  // Modal dialogs can disable pointer events on the body.
  pointerEvents: "auto",
  position: "fixed",
  inset: "0 auto auto 0",
  width: 0,
  height: 0,
  margin: 0,
  border: 0,
  padding: 0,
  overflow: "visible",
  background: "none",
  color: "inherit",
  // Where the browser has no popovers.
  zIndex: 2147483000,
};

/**
 * Holds the feedback UI. Once mounted, it brings back a recording the tab was
 * making before the page reloaded.
 * @param {{children?: import("react").ReactNode}} props
 */
export function FeedbackRoot({ children }) {
  const pending = useSyncExternalStore(
    subscribe,
    () => restoring,
    () => true,
  );
  /** @type {import("react").RefObject<HTMLDivElement | null>} */
  const ref = useRef(null);
  useEffect(() => {
    const root = ref.current;
    uiRoot = root;
    if (root?.showPopover && !root.matches(":popover-open")) root.showPopover();
    if (!restoreStarted) {
      restoreStarted = true;
      void restoreFeedback();
    }
    return () => {
      if (uiRoot === root) uiRoot = null;
    };
  }, []);
  return createElement(
    "div",
    {
      ref,
      popover: "manual",
      "data-feedback-capture": "",
      "data-restoring": pending || undefined,
      style: ROOT_STYLE,
    },
    children,
  );
}

/**
 * A comment's box, kept over the part of the page it was drawn on.
 *
 * The box lets clicks through to the page. It is hidden while its part of the
 * page is not shown, and its `data-placement` is "above" while there is no
 * room for a note below it, "below" otherwise. A note the user just drew the
 * box for takes the focus.
 * @param {{commentId: number, noteHeight?: number, onBlur?: (event: import("react").FocusEvent) => void, children?: import("react").ReactNode}
 *   & Omit<import("react").HTMLAttributes<HTMLDivElement>, "onBlur">} props
 */
export function FeedbackCommentBox({
  commentId,
  noteHeight = 120,
  onBlur,
  children,
  ...props
}) {
  /** @type {import("react").RefObject<HTMLDivElement | null>} */
  const ref = useRef(null);
  useLayoutEffect(() => {
    const comment = session?.comments.find(({ id }) => id === commentId);
    const el = ref.current;
    if (!comment || !el) return;
    el.style.width = `${comment.size.width}px`;
    el.style.height = `${comment.size.height}px`;
    Object.assign(comment, { el, noteHeight, placed: "", placement: "" });
    placeAll([comment]);
    if (comment.drawn) {
      comment.drawn = false;
      const input = el.querySelector("textarea, input, [contenteditable]");
      if (input instanceof HTMLElement) input.focus();
    }
    return () => {
      if (comment.el === el) comment.el = null;
    };
  }, [commentId, noteHeight]);
  return createElement(
    "div",
    {
      ...props,
      ref,
      style: { position: "fixed", left: 0, top: 0, pointerEvents: "none" },
      // Leaving the box is when the user is done adding or editing the note.
      onBlur: (/** @type {import("react").FocusEvent} */ event) => {
        onBlur?.(event);
        if (!event.currentTarget.contains(event.relatedTarget))
          finishComment(commentId);
      },
    },
    children,
  );
}

/** @typedef {import("react").HTMLAttributes<HTMLDivElement> & {persistent?: boolean}} SurfaceProps */

/**
 * Covers the page while the user draws a comment's box over it.
 *
 * Its children fill the box as it is drawn.
 * @param {SurfaceProps} props
 */
export function FeedbackDrawingSurface(props) {
  return useFeedback("drawing") ? createElement(Surface, props) : null;
}

/** @param {SurfaceProps} props */
function Surface({ children, persistent = false, ...props }) {
  /** @type {import("react").RefObject<{x: number, y: number, pointerId: number} | null>} */
  const origin = useRef(null);
  const [rect, setRect] = useState(
    /** @type {ReturnType<typeof rectTo> | null} */ (null),
  );
  /** @param {import("react").PointerEvent} event */
  const rectTo = (event) => {
    const { x, y } = /** @type {{x: number, y: number}} */ (origin.current);
    return {
      left: Math.min(x, event.clientX),
      top: Math.min(y, event.clientY),
      width: Math.abs(event.clientX - x),
      height: Math.abs(event.clientY - y),
    };
  };
  const reset = () => {
    origin.current = null;
    setRect(null);
  };
  useEffect(() => {
    /** @param {KeyboardEvent} event */
    const key = (event) => {
      if (event.key === "Escape" && !event.isComposing)
        publish({ drawing: false });
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  return createElement(
    "div",
    {
      ...props,
      style: { position: "fixed", inset: 0, pointerEvents: "auto" },
      onPointerDown: (
        /** @type {import("react").PointerEvent<HTMLDivElement>} */ event,
      ) => {
        props.onPointerDown?.(event);
        if (origin.current || event.button !== 0 || event.isPrimary === false)
          return;
        origin.current = {
          x: event.clientX,
          y: event.clientY,
          pointerId: event.pointerId,
        };
        event.currentTarget.setPointerCapture(event.pointerId);
        setRect(rectTo(event));
      },
      onPointerMove: (
        /** @type {import("react").PointerEvent<HTMLDivElement>} */ event,
      ) => {
        props.onPointerMove?.(event);
        if (origin.current && origin.current.pointerId === event.pointerId)
          setRect(rectTo(event));
      },
      onLostPointerCapture: (
        /** @type {import("react").PointerEvent<HTMLDivElement>} */ event,
      ) => {
        props.onLostPointerCapture?.(event);
        if (origin.current && origin.current.pointerId === event.pointerId)
          reset();
      },
      onPointerUp: (
        /** @type {import("react").PointerEvent<HTMLDivElement>} */ event,
      ) => {
        props.onPointerUp?.(event);
        if (!origin.current || origin.current.pointerId !== event.pointerId)
          return;
        const drawn = rectTo(event);
        reset();
        if (!persistent) publish({ drawing: false });
        if (
          session?.capture &&
          !session.stopping &&
          drawn.width >= MIN_BOX_SIZE &&
          drawn.height >= MIN_BOX_SIZE
        )
          addComment(session, drawn);
      },
    },
    rect &&
      createElement("div", { style: { position: "fixed", ...rect } }, children),
  );
}

/**
 * Record the current tab, once the browser allows it: as a new recording, or
 * as the next video of one that a reload paused.
 *
 * Does nothing while a recording is in progress or being started.
 * @returns {Promise<void>}
 */
export async function startFeedback() {
  const paused = session;
  if (starting || restoring || !supported()) return;
  if (paused && !(state.status === "paused" && state.canResume)) return;
  starting = true;
  clearTimeout(noticeTimer);
  publish({ status: paused ? "resuming" : "starting", problem: "", error: "" });
  try {
    const display = await requestDisplay();
    if (!display) return;
    const s = paused ?? (await newSession());
    try {
      startCapture(s, display);
    } catch (err) {
      console.error("Feedback recording could not start:", err);
      for (const track of display.getTracks()) track.stop();
      if (!paused) teardown(s);
      else if (s.capture) dropCapture(s);
      showProblem("failed", err);
    }
  } finally {
    starting = false;
    if (!session?.capture) publish({ status: paused ? "paused" : "idle" });
  }
}

/**
 * Stop the recording in progress, or take the one the page kept, and submit
 * it; or submit it again when that failed.
 * @returns {Promise<void>}
 */
export async function sendFeedback() {
  const s = session;
  if (!s || starting || s.discardPrompt) return;
  if (state.status === "failed") {
    await submit(s);
    return;
  }
  if (s.stopping || !(s.capture || state.canSend)) return;
  await stopRecording(s);
  await submit(s);
}

/**
 * Finalize the media independently of the user's decision to submit it.
 * @param {Session} s
 */
async function stopRecording(s) {
  s.stopping = true;
  clearTimeout(s.limitTimer);
  // A note may still be being written.
  for (const comment of s.comments) finishNote(s, comment);
  publish({
    status: "finishing",
    drawing: false,
    paused: false,
    problem: "",
    error: "",
  });
  await Promise.all(s.comments.map((comment) => comment.capturing));
  await finishCapture(s);
  await Promise.all(
    s.comments.map((comment) => paintNote(comment, comment.text)),
  );
  void save(s);
}

/**
 * A browser-initiated stop must not resolve an open discard prompt as Send.
 * @param {Session} s
 */
async function sharingEnded(s) {
  if (s.stopping) return;
  if (!s.discardPrompt) return sendFeedback();
  await stopRecording(s);
  s.discardPrompt = null;
  s.stopping = false;
  publish({
    status: "unsent",
    canResume: false,
    canSend: recordedParts(s).length > 0,
    microphone: "off",
  });
}

/**
 * Throw the recording away, unless it is being sent.
 */
export function discardFeedback() {
  if (
    session &&
    !starting &&
    state.status !== "finishing" &&
    state.status !== "uploading"
  )
    teardown(session);
}

/**
 * Download the videos, when they could not be uploaded.
 */
export function saveFeedbackVideos() {
  if (!session || state.status !== "failed") return;
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  videosOf(recordedParts(session)).forEach((video, i) => {
    const url = URL.createObjectURL(video);
    const link = document.createElement("a");
    link.href = url;
    link.download = `feedback-${stamp}-${i + 1}.${extension(video.type)}`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  });
}

/**
 * Tell the user why recording did not start. While there is no recording to
 * show it with, it is taken back after a while.
 * @param {FeedbackState["problem"]} problem
 * @param {unknown} err
 */
function showProblem(problem, err) {
  publish({ problem, error: String(err) });
  if (!session) noticeTimer = window.setTimeout(dismissFeedback, NOTICE_MS);
}

/** Take back the problem shown. */
export function dismissFeedback() {
  clearTimeout(noticeTimer);
  publish({ problem: "", error: "" });
}

/**
 * Create the session of a new recording.
 * @returns {Promise<Session>}
 */
async function newSession() {
  // Here rather than on every page load, so the database is only opened
  // for the users who record.
  void deleteStale();
  const id = crypto.randomUUID();
  const release = (await claim(id, 0)) ?? (() => {});
  return createSession(id, release, {
    startedAt: Date.now(),
    title: document.title,
    viewport: { width: window.innerWidth, height: window.innerHeight },
    navigations: [{ time_ms: 0, url: location.href }],
    nextId: 1,
    stopped: false,
    parts: [],
    comments: [],
  });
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
    if (!saved) {
      release();
      forgetId();
      return;
    }
    const { stopped } = saved.state;
    const s = createSession(
      id,
      release,
      saved.state,
      saved.parts,
      saved.frames,
    );
    publish({
      status: stopped ? "unsent" : "paused",
      canResume: !stopped && s.limitMs - recordedMs(s) >= MIN_CONTINUE_MS,
      canSend: recordedParts(s).length > 0,
      incomplete: s.parts.some((part) => part.incomplete),
    });
  } finally {
    restoring = false;
    publish({});
  }
}

/**
 * Ask the browser for the current tab, showing why when it cannot be recorded.
 * @returns {Promise<MediaStream | null>} The tab, or null when it was not shared.
 */
async function requestDisplay() {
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
      // again, now without sound, takes another one.
      console.warn("Recording the tab with its sound failed:", err);
      withTabAudio = false;
      showProblem("no_sound", name || err);
    } else {
      console.error("Feedback recording could not start:", err);
      showProblem(name === "NotFoundError" ? "no_source" : "failed", err);
    }
    return null;
  }
}

/**
 * Make a new or kept recording the tab's session.
 * @param {string} id
 * @param {() => void} release Lets go of the recording's lock.
 * @param {SavedState} saved
 * @param {Part[]} [parts] The kept videos.
 * @param {Map<number, Frame>} [frames] Each kept comment's frame.
 * @returns {Session}
 */
function createSession(id, release, saved, parts = [], frames = new Map()) {
  /** @type {Session} */
  const s = {
    id,
    release,
    capture: null,
    parts,
    startedAt: saved.startedAt,
    pausedAt: saved.pausedAt ?? null,
    pausedMs: saved.pausedMs ?? 0,
    limitMs: env.FEEDBACK.max_duration * 1000,
    limitTimer: 0,
    comments: [],
    nextId: saved.nextId,
    navigations: saved.navigations,
    title: saved.title,
    viewport: saved.viewport,
    muted: saved.muted ?? false,
    discardPrompt: null,
    stopping: false,
    sent: false,
    unwatch: () => {},
  };
  for (const comment of saved.comments) {
    const frame = frames.get(comment.id) ?? null;
    s.comments.push({
      ...newComment,
      ...comment,
      // Not in the page, so the comment finds its anchor by its selector.
      anchor: document.createElement("div"),
      frame,
      keptFrame: frame,
      // The reload ended the note's editing. A frame taken now would not show
      // it, so it is painted on the page's picture instead, if there is one.
      capturedText: frame?.page ? comment.text : (frame?.record.text ?? null),
    });
  }
  session = s;
  try {
    sessionStorage.setItem(STORAGE_KEY, id);
  } catch (err) {
    console.warn("The feedback recording will not outlive a reload:", err);
  }
  window.addEventListener("beforeunload", warnBeforeUnload);
  s.unwatch = watch(s);
  publish({ comments: shownComments(s), timeLeft: secondsLeft(s) });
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
  resumeClock(s, startedAt);
  /** @type {Part} */
  const part = {
    timeMs: startedAt - s.startedAt - s.pausedMs,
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
  };
  // Each chunk is kept as it arrives, so a reload loses at most a second.
  recorder.addEventListener("dataavailable", (event) => {
    if (!event.data.size) return;
    part.mimeType = event.data.type || part.mimeType;
    part.chunks.push(event.data);
    part.durationMs = elapsed(s) - part.timeMs;
    void saveChunk(s, part, part.chunks.length - 1);
  });
  s.parts.push(part);
  s.capture = c;
  publish({
    status: "recording",
    paused: false,
    timeLeft: secondsLeft(s),
    microphoneProblem: "",
    microphone: !config.microphone ? "disabled" : s.muted ? "muted" : "off",
  });
  // Starting the mix may need the user's gesture, which started the recording.
  void audioContext.resume();
  // Not awaited: the UI works while the browser asks for the microphone,
  // which joins the mix once allowed.
  if (config.microphone && !s.muted) void enableMic(s);
  scheduleLimit(s);
  // The browser's own "Stop sharing" button ends the track.
  display.getVideoTracks()[0].addEventListener("ended", () => {
    if (s.capture === c) void sharingEnded(s);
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
    s.muted = false;
    // The browser ends the track when the device goes away or access is
    // revoked: let the button ask for the microphone again.
    mic.getAudioTracks()[0].addEventListener("ended", () => {
      if (c.mic !== mic) return;
      source.disconnect();
      c.mic = null;
      c.micProblem = "ended";
      showMic(s, c);
    });
    c.part.microphone = true;
    c.micProblem = "";
    void save(s);
  } catch (err) {
    console.info("Recording without the microphone:", err);
    c.micProblem =
      err instanceof DOMException && err.name === "NotAllowedError"
        ? "blocked"
        : "unavailable";
  }
  // Starting the mix may need the user's gesture; most calls come from one.
  void c.audioContext.resume();
  showMic(s, c);
}

/**
 * Mute or unmute the microphone, or ask for it when it is off.
 */
export function toggleFeedbackMicrophone() {
  const s = session;
  const c = s?.capture;
  if (!s || !c || s.stopping || state.microphone === "disabled") return;
  const track = c.mic?.getAudioTracks()[0];
  if (!track) {
    void enableMic(s);
    return;
  }
  track.enabled = !track.enabled;
  s.muted = !track.enabled;
  void save(s);
  showMic(s, c);
}

/**
 * Show whether the user is being heard.
 * @param {Session} s
 * @param {Capture} c
 */
function showMic(s, c) {
  if (s.capture !== c) return;
  const track = c.mic?.getAudioTracks()[0];
  publish({
    microphone: !track ? "off" : track.enabled ? "on" : "muted",
    microphoneProblem: c.micProblem,
  });
}

/**
 * A pause can span a reload and the next tab-sharing prompt.
 * @param {Session} s
 * @param {number} now
 */
function resumeClock(s, now) {
  if (s.pausedAt === null) return;
  s.pausedMs += now - s.pausedAt;
  s.pausedAt = null;
}

/** @param {Session} s */
function scheduleLimit(s) {
  // A timer rather than the frame loop, which pauses while the tab is hidden.
  s.limitTimer = window.setTimeout(() => {
    // The limit can fire before the next clock update.
    publish({ timeLeft: 0 });
    void sendFeedback();
  }, s.limitMs - recordedMs(s));
}

/** Pause while the default controls ask whether to discard the recording. */
export function confirmFeedbackDiscard() {
  const s = session;
  if (!s?.capture || s.stopping || s.discardPrompt) return;
  const resume = s.pausedAt === null;
  if (resume) toggleFeedbackPause();
  s.discardPrompt = resume ? "resume" : "stay-paused";
}

/** Restore the state from before the discard prompt. */
export function keepFeedbackRecording() {
  const s = session;
  if (!s?.discardPrompt || s.stopping) return;
  const action = s.discardPrompt;
  s.discardPrompt = null;
  if (action === "resume") toggleFeedbackPause();
}

/** Pause or resume without ending the browser's sharing session. */
export function toggleFeedbackPause() {
  const s = session;
  const c = s?.capture;
  if (!c || s.stopping || s.discardPrompt || c.recorder.state === "inactive")
    return;
  if (s.pausedAt === null) {
    c.recorder.pause();
    // A paused recorder can hold the last partial chunk until the tab reloads.
    c.recorder.requestData();
    s.pausedAt = Date.now();
    clearTimeout(s.limitTimer);
  } else {
    c.recorder.resume();
    resumeClock(s, Date.now());
    scheduleLimit(s);
    noteNavigation(s);
  }
  publish({
    drawing: false,
    paused: s.pausedAt !== null,
    timeLeft: secondsLeft(s),
  });
  void save(s);
}

/**
 * Measure only the microphone that is already part of the recording.
 * @param {import("react").RefObject<HTMLElement | null>} root
 */
export function useFeedbackMeter(root) {
  const microphone = useFeedback("microphone");
  const paused = useFeedback("paused");
  const status = useFeedback("status");
  useEffect(() => {
    const el = root.current;
    const c = session?.capture;
    if (
      !el ||
      !c?.mic ||
      microphone !== "on" ||
      paused ||
      status !== "recording"
    )
      return;
    const source = c.audioContext.createMediaStreamSource(c.mic);
    const analyser = c.audioContext.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    const timer = setInterval(() => {
      analyser.getFloatTimeDomainData(data);
      const rms = Math.sqrt(
        data.reduce((sum, n) => sum + n * n, 0) / data.length,
      );
      el.style.setProperty("--volume", String(Math.min(1, rms * 8)));
    }, 80);
    return () => {
      clearInterval(timer);
      source.disconnect();
      el.style.removeProperty("--volume");
    };
  }, [root, microphone, paused, status]);
}

/** Start drawing a comment's box over the page, or stop. */
export function toggleFeedbackDrawing() {
  if (state.status === "recording" && !state.paused)
    publish({ drawing: !state.drawing });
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
    if (records.every((record) => uiRoot?.contains(record.target))) return;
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
    const timeLeft = secondsLeft(s);
    if (s.capture && !s.stopping && timeLeft !== state.timeLeft)
      publish({ timeLeft });
    noteNavigation(s);
    timer = window.setTimeout(
      everySecond,
      state.paused ? 1000 : 1000 - (elapsed(s) % 1000),
    );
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
 * @param {Session} s
 * @returns {number} The seconds left of the time limit.
 */
function secondsLeft(s) {
  return Math.ceil(Math.max(0, s.limitMs - recordedMs(s)) / 1000);
}

/**
 * Record a client-side navigation, if the URL changed while recording.
 * @param {Session} s
 */
function noteNavigation(s) {
  if (!s.capture || s.pausedAt !== null || s.stopping) return;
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
    comment.el && anchored(comment)
      ? comment.anchor.getBoundingClientRect()
      : null,
  );
  const viewportHeight = window.innerHeight;
  comments.forEach((comment, i) => {
    const { el } = comment;
    if (!el) return;
    const rect = rects[i];
    // Over any display the UI gives the box.
    const display = rect ? "" : "none";
    if (el.style.display !== display) el.style.display = display;
    if (!rect) return;
    const x = rect.left + comment.offset.x;
    const y = rect.top + comment.offset.y;
    const placed = `translate(${x}px, ${y}px)`;
    if (placed !== comment.placed) {
      comment.placed = placed;
      el.style.transform = placed;
    }
    const placement =
      y + comment.size.height + comment.noteHeight > viewportHeight
        ? "above"
        : "below";
    if (placement !== comment.placement) {
      comment.placement = placement;
      el.dataset.placement = placement;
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

// What a comment starts with, besides what was drawn.
const newComment = {
  text: "",
  el: null,
  noteHeight: 0,
  drawn: false,
  placed: "",
  placement: "",
  frame: null,
  keptFrame: null,
  capturedText: null,
  capturing: Promise.resolve(),
};

/**
 * @param {Session} s
 * @returns {FeedbackState["comments"]} What the UI shows of the comments.
 */
function shownComments(s) {
  return s.comments.map(({ id, text }) => ({ id, text }));
}

/**
 * Locate a new or repositioned comment on the page.
 * @param {{left: number, top: number, width: number, height: number}} rect
 *   The box in viewport coordinates.
 */
function commentPosition(rect) {
  const anchor = findAnchor(rect);
  const target = anchor.getBoundingClientRect();
  const selector = cssPath(anchor);
  const offset = { x: rect.left - target.left, y: rect.top - target.top };
  return {
    anchor,
    selector,
    offset,
    record: {
      rect: {
        x: Math.round(rect.left + window.scrollX),
        y: Math.round(rect.top + window.scrollY),
        width: Math.round(rect.width),
        height: Math.round(rect.height),
      },
      viewport: { width: window.innerWidth, height: window.innerHeight },
      anchor: { selector, x: Math.round(offset.x), y: Math.round(offset.y) },
    },
  };
}

/**
 * Pin a comment to the page element under its box.
 * @param {Session} s
 * @param {{left: number, top: number, width: number, height: number}} rect
 *   The box in viewport coordinates.
 */
function addComment(s, rect) {
  const id = s.nextId++;
  const url = location.href;
  const { record, ...position } = commentPosition(rect);
  /** @type {Comment} */
  const comment = {
    ...newComment,
    ...position,
    drawn: true,
    id,
    url,
    size: { width: rect.width, height: rect.height },
    record: { id, time_ms: elapsed(s), url, ...record },
  };
  s.comments.push(comment);
  picturePage(s, comment, rect);
  publish({ comments: shownComments(s) });
  void save(s);
}

/**
 * The session and one of its comments, while its note may change.
 * @param {number} id
 * @returns {{s: Session, comment: Comment} | null}
 */
function editable(id) {
  const s = session;
  if (!s?.capture || s.stopping) return null;
  const comment = s.comments.find((other) => other.id === id);
  return comment ? { s, comment } : null;
}

/**
 * Change a comment's note.
 * @param {number} id
 * @param {string} text
 */
export function editFeedbackComment(id, text) {
  const found = editable(id);
  if (!found || found.s.pausedAt !== null) return;
  found.comment.text = text;
  publish({ comments: shownComments(found.s) });
  // Kept as it is typed, as a reload does not leave the note first.
  void save(found.s);
}

/**
 * Take a comment's frame, once the user is done with its note.
 * @param {number} id
 */
function finishComment(id) {
  const found = editable(id);
  if (found) finishNote(found.s, found.comment);
}

/**
 * Take a comment's frame, if its note changed since the last one.
 * @param {Session} s
 * @param {Comment} comment
 */
function finishNote(s, comment) {
  if (
    !s.capture ||
    s.pausedAt !== null ||
    comment.text === comment.capturedText
  )
    return;
  if (comment.url === location.href) captureFrame(s, comment);
  // Another page does not show the note: it is painted on its own page's
  // picture, even if the user returns there.
  else comment.capturedText = comment.text;
}

/**
 * Remove a comment.
 * @param {number} id
 */
export function removeFeedbackComment(id) {
  const found = editable(id);
  if (!found) return;
  const { s, comment } = found;
  s.comments.splice(s.comments.indexOf(comment), 1);
  publish({ comments: shownComments(s) });
  void save(s);
}

/**
 * Re-anchor a note after the user drags its pin.
 * @param {number} id
 * @param {number} dx
 * @param {number} dy
 */
export function moveFeedbackComment(id, dx, dy) {
  const found = editable(id);
  if (!found?.comment.el || state.paused) return;
  const { s, comment } = found;
  const box = comment.el.getBoundingClientRect();
  const rect = { left: box.left + dx, top: box.top + dy, ...comment.size };
  const { record, ...position } = commentPosition(rect);
  Object.assign(comment, position);
  Object.assign(comment.record, record);
  placeAll([comment]);
  picturePage(s, comment, rect);
  captureFrame(s, comment);
  void save(s);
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
  // A recording an earlier version kept has no picture of the page.
  if (!comment.frame?.page && comment.el)
    picturePage(s, comment, comment.el.getBoundingClientRect());
  const { pausedMs } = s;
  const { text, offset } = comment;
  const timeMs = elapsed(s);
  const url = location.href;
  comment.capturedText = text;
  const settled = streamCaughtUp(preview);
  // Chained, so an earlier capture that finishes later cannot win.
  comment.capturing = comment.capturing.then(async () => {
    await settled;
    // Leaving the note by following a link changes the page during the wait.
    const canvas =
      location.href === url && s.pausedAt === null && s.pausedMs === pausedMs
        ? drawFrame(preview)
        : null;
    const image = canvas && (await encodeFrame(canvas));
    // The user moved the box meanwhile, and the next capture shows where to.
    if (comment.offset !== offset) return;
    if (image) {
      const page = comment.frame?.page;
      comment.frame = frameOf(comment.id, image, timeMs, text, page);
    } else await paintNote(comment, text);
    void save(s);
  });
}

/**
 * Take a picture of the page as a comment's frame, until one shows its note.
 *
 * Saving the session keeps the two together, so the picture is encoded here
 * rather than in the background: however soon the page reloads, a comment that
 * was kept has a picture for its note to be painted on.
 * @param {Session} s
 * @param {Comment} comment
 * @param {{left: number, top: number, width: number, height: number}} rect
 *   The comment's box in viewport coordinates.
 */
function picturePage(s, comment, rect) {
  const { display, preview } = /** @type {Capture} */ (s.capture);
  const canvas = drawFrame(preview);
  if (!canvas) {
    // The tab was only just shared, and its first frame is still to come.
    preview.addEventListener(
      "loadeddata",
      () => {
        if (!s.capture || comment.frame?.page || comment.url !== location.href)
          return;
        // The user may have moved the box, or scrolled the page, since.
        picturePage(s, comment, comment.el?.getBoundingClientRect() ?? rect);
        void save(s);
      },
      { once: true },
    );
    return;
  }
  const { width, height } = canvas;
  const [, encoded] = canvas.toDataURL(PAGE_TYPE, FRAME_QUALITY).split(",");
  const bytes = Uint8Array.from(atob(encoded), (char) => char.charCodeAt(0));
  const blob = new Blob([bytes], { type: PAGE_TYPE });
  const timeMs = elapsed(s);
  const scale = width / window.innerWidth;
  // A window or screen, which some browsers share instead of the tab, shows
  // the page at a place that is not known.
  const isTab =
    display.getVideoTracks()[0].getSettings().displaySurface === "browser";
  const box = isTab
    ? {
        x: rect.left * scale,
        y: rect.top * scale,
        width: rect.width * scale,
        height: rect.height * scale,
      }
    : null;
  const page = { blob, timeMs, box };
  comment.frame = frameOf(
    comment.id,
    { blob, width, height },
    timeMs,
    "",
    page,
  );
}

/**
 * Paint a comment's box and note on its page's picture, as its frame, unless
 * its frame shows the note already.
 * @param {Comment} comment
 * @param {string} text The note.
 */
async function paintNote(comment, text) {
  const { frame } = comment;
  if (!frame?.page || frame.record.text === text) return;
  const { blob, timeMs, box } = frame.page;
  try {
    const picture = await createImageBitmap(blob);
    const { width, height } = picture;
    const canvas = document.createElement("canvas");
    Object.assign(canvas, { width, height });
    const context = canvas.getContext("2d");
    if (!context) return;
    context.drawImage(picture, 0, 0);
    if (box) {
      context.strokeStyle = NOTE_COLORS.box;
      context.lineWidth = 2;
      context.strokeRect(box.x, box.y, box.width, box.height);
    }
    context.font = NOTE_FONT;
    context.textBaseline = "middle";
    const cardWidth = Math.min(NOTE_WIDTH, width);
    const lines = wrapLines(context, text, cardWidth - 2 * NOTE_PADDING).slice(
      0,
      Math.floor((height - 2 * NOTE_PADDING) / NOTE_LINE_HEIGHT),
    );
    const cardHeight = lines.length * NOTE_LINE_HEIGHT + 2 * NOTE_PADDING;
    // Below the box, or above it where there is no room.
    const over = (box ? box.y : height) - NOTE_PADDING - cardHeight;
    const under = box ? box.y + box.height + NOTE_PADDING : height;
    const left = Math.max(0, Math.min(box?.x ?? 0, width - cardWidth));
    const top = under + cardHeight <= height ? under : Math.max(0, over);
    context.fillStyle = NOTE_COLORS.card;
    context.fillRect(left, top, cardWidth, cardHeight);
    context.fillStyle = NOTE_COLORS.text;
    let middle = top + NOTE_PADDING + NOTE_LINE_HEIGHT / 2;
    for (const line of lines) {
      context.fillText(line, left + NOTE_PADDING, middle);
      middle += NOTE_LINE_HEIGHT;
    }
    const image = await encodeFrame(canvas);
    // Moving the box meanwhile replaced the picture.
    if (image && comment.frame === frame)
      comment.frame = frameOf(comment.id, image, timeMs, text, frame.page);
  } catch (err) {
    // The recording is still worth sending.
    console.warn("A feedback note could not be painted on its page:", err);
  }
}

/**
 * Break a note into lines, at a space where there is one.
 * @param {CanvasRenderingContext2D} context Measures the text in its font.
 * @param {string} text
 * @param {number} width The widest a line may be.
 * @returns {string[]}
 */
function wrapLines(context, text, width) {
  /** @type {string[]} */
  const lines = [];
  for (const paragraph of text.split("\n")) {
    let line = "";
    for (const char of paragraph) {
      if (line && context.measureText(line + char).width > width) {
        const end = line.lastIndexOf(" ") + 1 || line.length;
        lines.push(line.slice(0, end));
        line = line.slice(end);
      }
      line += char;
    }
    lines.push(line);
  }
  return lines;
}

/**
 * @param {number} id The comment's id.
 * @param {{blob: Blob, width: number, height: number}} image
 * @param {number} timeMs When the image was taken, from the start of the
 *   recording.
 * @param {string} text The note the image shows.
 * @param {PagePicture} [page]
 * @returns {Frame} The image as the comment's frame.
 */
function frameOf(id, { blob, width, height }, timeMs, text, page) {
  return {
    blob,
    record: {
      time_ms: timeMs,
      text,
      width,
      height,
      mime_type: blob.type,
      size: blob.size,
      filename: `comment-${id}.${FRAME_EXTENSIONS[blob.type]}`,
    },
    page,
  };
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
  const canvas = document.createElement("canvas");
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
 * the content it was drawn over through scrolling and layout changes. The
 * feedback UI is never an anchor.
 * @param {{left: number, top: number, width: number, height: number}} rect
 * @returns {HTMLElement}
 */
function findAnchor(rect) {
  const hit = document
    .elementsFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
    .find((el) => !uiRoot?.contains(el));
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
  c.part.durationMs = elapsed(s) - c.part.timeMs;
  releaseCapture(c);
  s.capture = null;
}

/**
 * Leave out a capture that failed to start recording.
 * @param {Session} s
 */
function dropCapture(s) {
  releaseCapture(s.capture);
  clearTimeout(s.limitTimer);
  s.parts.splice(s.parts.indexOf(s.capture.part), 1);
  s.capture = null;
}

/**
 * Stop a capture's recorder, tracks and audio graph.
 * @param {Capture} c
 */
function releaseCapture(c) {
  if (c.recorder.state !== "inactive") c.recorder.stop();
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
      part === s.capture?.part ? elapsed(s) - part.timeMs : part.durationMs;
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
      text: comment.text,
      frame: comment.frame?.record ?? null,
    })),
  };
}

/**
 * @param {Part[]} parts
 * @returns {Blob[]} Each video.
 */
function videosOf(parts) {
  return parts.map((part) => new Blob(part.chunks, { type: part.mimeType }));
}

/**
 * Send the recording to the app's backend.
 *
 * On failure it is kept, to be sent again, saved as videos or discarded, so
 * the user's feedback is not lost.
 * @param {Session} s
 */
async function submit(s) {
  const parts = recordedParts(s);
  if (!parts.length) {
    publish({ status: "empty" });
    return;
  }
  const videos = videosOf(parts);
  publish({ status: "uploading", refusal: "" });
  /** @type {FeedbackState["refusal"]} */
  let refusal;
  try {
    refusal = await send(s, videos, describe(s, parts, videos));
  } catch (err) {
    console.error("Feedback upload failed:", err);
    publish({ status: "failed" });
    return;
  }
  if (refusal) {
    publish({ status: "failed", refusal });
    return;
  }
  s.sent = true;
  void forget(s.id);
  publish({ status: "sent" });
  setTimeout(() => teardown(s), DONE_DELAY_MS);
}

/**
 * POST the metadata, the videos and the frames to the backend in one form,
 * with the session cookie and the tab's client token.
 * @param {Session} s
 * @param {Blob[]} videos
 * @param {ReturnType<typeof describe>} metadata
 * @returns {Promise<FeedbackState["refusal"]>} Why the app refused it, or ""
 *   once it has it.
 * @throws {Error} When the backend failed or could not be reached, or a proxy
 *   in front of it refused the upload for another reason than its size.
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
  if (response.ok) return "";
  if (response.status >= 500) {
    throw new Error(`Feedback endpoint answered ${response.status}`);
  }
  const body = await response.json().catch(() => null);
  if (REFUSALS.has(body?.refusal)) return body.refusal;
  // A 4xx naming no refusal is not the backend's, but a proxy's in front of
  // it: sending again may get past it, unless it limits the size.
  if (response.status === 413) return "too_large";
  throw new Error(`Feedback endpoint answered ${response.status}`);
}

/**
 * Forget the session and delete what the page kept of it.
 * @param {Session} s
 */
function teardown(s) {
  if (session !== s) return;
  s.unwatch();
  clearTimeout(s.limitTimer);
  if (s.capture) releaseCapture(s.capture);
  s.capture = null;
  if (!s.sent) void forget(s.id);
  s.release();
  session = null;
  window.removeEventListener("beforeunload", warnBeforeUnload);
  publish(IDLE);
}

/**
 * @param {Session} s
 * @returns {number} Milliseconds since the recording started.
 */
function elapsed(s) {
  return (s.pausedAt ?? Date.now()) - s.startedAt - s.pausedMs;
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
 * Keep a session's state, while it is the tab's and not yet sent. A comment's
 * new frame is kept in the same transaction, so a kept comment always has one.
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
    pausedAt: s.pausedAt,
    pausedMs: s.pausedMs,
    muted: s.muted,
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
      // Reload skips focusout. Preserve a pin's last saved value while its
      // draft is blank, just as leaving the editor would.
      text: comment.text.trim()
        ? comment.text
        : (comment.el?.dataset.saved ?? comment.text),
    })),
  };
  // Until a transaction with a frame is done, the next ones have it too: they
  // may complete without that one.
  const unkept = s.comments.filter(
    ({ frame, keptFrame }) => frame !== keptFrame,
  );
  const frames = unkept.map(({ id, frame }) => ({ id, frame }));
  const kept = await transact("readwrite", (stores) => {
    stores[RECORDINGS].put({ id: s.id, updatedAt: Date.now(), state });
    for (const { id, frame } of frames) stores[FRAMES].put(frame, [s.id, id]);
    put?.(stores);
  });
  if (!frames.length) return kept;
  unkept.forEach((comment, i) => {
    comment.keptFrame = frames[i].frame;
  });
  // Storage too full for the images may still have room for the rest.
  return kept || save(s, put);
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
 * @param {string} mimeType A video's type.
 * @returns {string} The file extension for the video's container.
 */
function extension(mimeType) {
  return mimeType.startsWith("video/mp4") ? "mp4" : "webm";
}
