/** Pointer and keyboard interactions for the default Reflex controls. */
import { createElement, useLayoutEffect, useRef } from "react";
import {
  moveFeedbackComment,
  toggleFeedbackDrawing,
  useFeedbackMeter,
} from "./feedback";
import "./feedback.css";

const TOOLS = ".rxfb-tools";
const PALETTE = ".rxfb-palette";
const MORE_BUTTON = ".tool-more";
const PALETTE_BUTTON = ".tool-palette";
const COMMENT = ".rxfb-comment";
const OPEN_COMMENT = `${COMMENT}[data-open]`;
const PIN = ".rxfb-pin";

// Allow extra time to reach Undo before the notice disappears.
const UNDO_NOTICE_MS = 6_500;
const MESSAGE_MS = 4_000;
const TOOLTIP_DELAY_MS = 500;
const SAVED_MARK_MS = 480;
// Keep the note visible through the recorder's 300 ms frame wait.
const EDITOR_HOLD_MS = 320;

/** @param {{children?: import("react").ReactNode}} props */
export function FeedbackControls({ children }) {
  const ref = useRef(null);
  useFeedbackMeter(ref);
  useLayoutEffect(() => {
    const root = ref.current;
    const toolbar = root.querySelector(TOOLS);
    const controller = new AbortController();
    const on = (target, type, listener, capture = false) => {
      target.addEventListener(type, listener, {
        ...(typeof capture === "boolean" ? { capture } : capture),
        signal: controller.signal,
      });
    };
    const stopToolbar = bindToolbar(root, toolbar, on);
    const stopPins = bindPins(root, toolbar, on);
    return () => {
      controller.abort();
      stopPins();
      stopToolbar();
    };
  }, []);
  return createElement("div", { ref, className: "rxfb-controls" }, children);
}

function cancelDrawing(toolbar) {
  if (toolbar.dataset.drawing === "true") toggleFeedbackDrawing();
}

function bindToolbar(root, panel, on) {
  const toggle = panel.querySelector(".tool-toggle");
  const controls = panel.querySelector(".tool-row");
  const progress = panel.querySelector(".tool-progress");
  const palette = panel.querySelector(PALETTE);
  const notice = panel.querySelector(".tool-notice");
  const swatches = [...palette.querySelectorAll("button")];
  const prefix = "reflex-feedback:";
  const read = (key) => {
    try {
      return localStorage.getItem(prefix + key);
    } catch {
      return null;
    }
  };
  const write = (key, value) => {
    try {
      localStorage.setItem(prefix + key, value);
    } catch {}
  };
  const open = () => panel.hasAttribute("data-open");
  const recording = () => panel.dataset.status === "recording";
  const compact = () => innerWidth <= 510;
  function options(value) {
    if (value) notice.hidden = true;
    panel.toggleAttribute("data-more", value);
    panel
      .querySelector(MORE_BUTTON)
      ?.setAttribute("aria-expanded", String(value));
    dismissTip(true);
  }
  let noticeTimer, noticeStart, noticeRemaining;
  function pauseNotice() {
    if (!noticeTimer) return;
    clearTimeout(noticeTimer);
    noticeTimer = null;
    noticeRemaining -= performance.now() - noticeStart;
  }
  function resumeNotice() {
    if (
      notice.hidden ||
      noticeTimer ||
      document.hidden ||
      notice.matches(":hover,:focus-within")
    )
      return;
    noticeStart = performance.now();
    noticeTimer = setTimeout(
      () => {
        notice.hidden = true;
        noticeTimer = null;
      },
      Math.max(0, noticeRemaining),
    );
  }
  on(notice, "pointerenter", pauseNotice);
  on(notice, "pointerleave", resumeNotice);
  on(notice, "focusin", pauseNotice);
  on(notice, "focusout", () => queueMicrotask(resumeNotice));
  on(document, "visibilitychange", () =>
    document.hidden ? pauseNotice() : resumeNotice(),
  );
  function show(message, undo = false) {
    pauseNotice();
    dismissTip(true);
    notice.querySelector("span").textContent = message;
    notice.querySelector("button").hidden = !undo;
    notice.hidden = !message;
    noticeRemaining = undo ? UNDO_NOTICE_MS : MESSAGE_MS;
    resumeNotice();
  }

  function color(choice, persist = true) {
    if (!choice) return;
    const hex = choice.dataset.color;
    root.style.setProperty("--note-color", hex);
    root.style.setProperty(
      "--note-ink",
      ["Indigo", "Blue", "Red"].includes(choice.getAttribute("aria-label"))
        ? "white"
        : "#121212",
    );
    for (const swatch of swatches)
      swatch.setAttribute("aria-pressed", String(choice === swatch));
    if (persist) write("color", hex);
  }
  const storedColor = read("color");
  color(
    swatches.find((b) => b.dataset.color === storedColor) ??
      palette.querySelector('[aria-label="Blue"]'),
    false,
  );
  function colors(visible) {
    dismissTip(true);
    if (visible) options(false);
    palette.hidden = !visible;
    palette.inert = !visible;
    panel
      .querySelector(PALETTE_BUTTON)
      ?.setAttribute("aria-expanded", String(visible));
    if (visible) {
      notice.hidden = true;
      palette
        .querySelector('[aria-pressed="true"]')
        .focus({ preventScroll: true });
    }
  }
  const clamp = (n, low, high) => Math.min(high, Math.max(low, n));
  let saved;
  try {
    saved = JSON.parse(read("position"));
  } catch {}
  if (!Number.isFinite(saved?.x) || !Number.isFinite(saved?.y)) saved = null;
  let drag;
  const tooltip = panel.querySelector(".tool-tip");
  let tipTimer, warmTimer, lastButton;
  let warm = false;
  let shownTip = false;
  let suppressed = false;
  function dismissTip(suppress = false) {
    clearTimeout(tipTimer);
    lastButton?.removeAttribute("aria-describedby");
    lastButton = null;
    tooltip.hidden = true;
    if (suppress) suppressed = true;
  }
  function showTip(button) {
    if (
      !button?.isConnected ||
      button.disabled ||
      !open() ||
      suppressed ||
      !palette.hidden ||
      panel.hasAttribute("data-more") ||
      drag?.moving ||
      !notice.hidden ||
      !button.matches(":hover,:focus-visible")
    )
      return;
    const label = button.dataset.tip || button.getAttribute("aria-label");
    if (!label) return;
    tooltip.toggleAttribute(
      "data-instant",
      shownTip || button.matches(":focus-visible"),
    );
    shownTip = true;
    tooltip.textContent = label;
    tooltip.hidden = false;
    const frame = panel.getBoundingClientRect();
    const rect = button.getBoundingClientRect();
    const center = rect.left + rect.width / 2;
    const left = clamp(
      center - tooltip.offsetWidth / 2,
      8,
      innerWidth - tooltip.offsetWidth - 8,
    );
    tooltip.style.left = left - frame.left + "px";
    tooltip.style.setProperty("--arrow", center - left + "px");
    button.setAttribute("aria-describedby", tooltip.id);
  }
  on(panel, "pointerenter", () => {
    suppressed = false;
    warmTimer = setTimeout(() => {
      warm = true;
    }, TOOLTIP_DELAY_MS);
  });
  on(panel, "pointerleave", () => {
    clearTimeout(warmTimer);
    warm = shownTip = suppressed = false;
    dismissTip();
  });
  on(panel, "pointerover", (e) => {
    const button = e.target.closest("button");
    if (
      e.pointerType !== "mouse" ||
      button === lastButton ||
      !button ||
      button.closest(PALETTE)
    )
      return;
    dismissTip();
    if (!button.contains(e.relatedTarget)) suppressed = false;
    lastButton = button;
    if (warm) showTip(button);
    else tipTimer = setTimeout(() => showTip(button), TOOLTIP_DELAY_MS);
  });
  on(panel, "pointerout", (e) => {
    if (!lastButton?.contains(e.relatedTarget)) dismissTip();
  });
  on(panel, "pointerdown", () => dismissTip(true), true);
  on(panel, "click", () => dismissTip(true), true);
  on(panel, "focusin", (e) => {
    if (!e.target.matches("button:focus-visible") || e.target.closest(PALETTE))
      return;
    dismissTip();
    lastButton = e.target;
    suppressed = false;
    showTip(lastButton);
  });
  on(panel, "focusout", () => dismissTip());
  on(window, "blur", () => dismissTip());
  let swallowed;
  const selector = `${TOOLS}, .rxfb-review .rxfb-toolbar`;
  const current = () =>
    [...root.querySelectorAll(selector)].find(
      (el) => el.offsetWidth && el.offsetHeight,
    );
  function place(el, x, y, width = el.offsetWidth) {
    const gap = Math.min(20, Math.max(0, (innerWidth - width) / 2));
    const right = clamp(x, gap, innerWidth - width - gap);
    const top = clamp(y, 20, innerHeight - el.offsetHeight - 20);
    el.style.right = right + "px";
    el.style.top = top + "px";
    el.style.bottom = "auto";
    el.style.left = "auto";
    el.style.translate = "none";
    el.style.transform = "none";
    el.toggleAttribute("data-below", top < 152);
    el.style.setProperty(
      "--menu-inset",
      Math.min(0, innerWidth - right - 212) + "px",
    );
    // Keep popovers inside the viewport even when the closed control is at an edge.
    el.style.setProperty(
      "--inset",
      Math.min(0, innerWidth - right - 292) + "px",
    );
  }

  function layout() {
    if (drag?.moving) return;
    const el = current();
    if (!el) return;
    if (el === panel) {
      if (!compact() && panel.hasAttribute("data-more")) options(false);
      panel.toggleAttribute("data-compact", compact());
      const expanded = Math.min(innerWidth - 24, controls.offsetWidth + 50);
      const width = open()
        ? expanded
        : Math.ceil(parseFloat(getComputedStyle(progress).width));
      panel.style.width = width + "px";
      let right = saved?.x ?? 20;
      if (panel.dataset.status === "sent" && innerWidth - right < width + 20) {
        right -= width - 116;
      }
      place(panel, right, saved?.y ?? innerHeight - 64, width);
      if (!panel.dataset.bound) {
        // The popover has no geometry until the recorder opens it.
        panel.getBoundingClientRect();
        panel.dataset.bound = "true";
      }
    } else if (saved) {
      place(el, saved.x, saved.y);
    }
  }
  let layoutFrame;
  function scheduleLayout() {
    cancelAnimationFrame(layoutFrame);
    layoutFrame = requestAnimationFrame(layout);
  }
  on(window, "resize", scheduleLayout);
  const resize = new ResizeObserver(layout);
  resize.observe(controls);
  resize.observe(progress);

  on(
    root,
    "pointerdown",
    (e) => {
      if (!e.isPrimary || e.button !== 0 || drag) return;
      swallowed = null;
      const el = e.target.closest(selector);
      if (!el || e.target.closest(`${PALETTE},.tool-notice,input,textarea`))
        return;
      const rect = el.getBoundingClientRect();
      drag = {
        id: e.pointerId,
        el,
        x: e.clientX,
        y: e.clientY,
        right: innerWidth - rect.right,
        top: rect.top,
      };
    },
    true,
  );
  on(
    window,
    "pointermove",
    (e) => {
      if (drag?.id !== e.pointerId) return;
      const { el, x, y, right, top } = drag;
      const dx = e.clientX - x,
        dy = e.clientY - y;
      if (!drag.moving) {
        if (Math.hypot(dx, dy) <= 10) return;
        drag.moving = true;
        el.setPointerCapture(e.pointerId);
        el.setAttribute("data-dragging", "");
        options(false);
        colors(false);
      }
      place(el, right - dx, top + dy);
    },
    true,
  );
  // A link under the moving toolbar can otherwise start a native drag.
  on(
    window,
    "dragstart",
    (event) => {
      if (drag) event.preventDefault();
    },
    true,
  );
  function finish(commit, e) {
    if (!drag || (e && e.pointerId !== drag.id)) return;
    const { el, moving, id } = drag;
    drag = null;
    if (!moving) return;
    swallowed = el;
    if (el.hasPointerCapture(id)) el.releasePointerCapture(id);
    if (commit) {
      saved = { x: parseFloat(el.style.right), y: parseFloat(el.style.top) };
      write("position", JSON.stringify(saved));
    } else if (!saved && el !== panel) el.removeAttribute("style");
    el.removeAttribute("data-dragging");
    layout();
  }
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    on(window, type, (e) => finish(type === "pointerup", e), true);
  }
  on(window, "blur", () => finish(false));
  on(
    root,
    "click",
    (e) => {
      if (e.detail && swallowed?.contains(e.target)) {
        e.preventDefault();
        e.stopImmediatePropagation();
        swallowed = null;
      }
    },
    true,
  );
  function expand(value) {
    dismissTip(true);
    panel.toggleAttribute("data-open", value);
    toggle.setAttribute("aria-expanded", String(value));
    toggle.setAttribute(
      "aria-label",
      value
        ? recording()
          ? "Minimize recording toolbar"
          : "Close feedback"
        : "Feedback",
    );
    controls.inert = !value;
    controls.setAttribute("aria-hidden", String(!value));
    if (!value) {
      colors(false);
      options(false);
      cancelDrawing(panel);
      if (panel.dataset.status !== "idle") notice.hidden = true;
    }
    layout();
  }
  on(toggle, "click", (event) => {
    if (panel.dataset.status === "idle") {
      show("");
      return;
    }
    // Only the idle launcher should forward its click to Reflex's recorder.start.
    event.stopPropagation();
    expand(!open());
    if (open()) suppressed = false;
  });
  on(
    document,
    "pointerdown",
    (e) => {
      if (e.target.closest("dialog")) return;
      const outsideMore =
        panel.hasAttribute("data-more") &&
        !e.target.closest(`${MORE_BUTTON},.tool-extra`);
      if (outsideMore) options(false);
      if (
        !outsideMore &&
        (palette.hidden || e.target.closest(`${PALETTE},${PALETTE_BUTTON}`))
      )
        return;
      colors(false);
      if (!panel.contains(e.target) && root.contains(e.target)) {
        e.preventDefault();
        e.stopPropagation();
      }
    },
    true,
  );
  on(
    document,
    "keydown",
    (e) => {
      if (
        (!root.contains(e.target) && document.querySelector("dialog[open]")) ||
        e.key !== "Escape" ||
        e.isComposing ||
        e.target.closest(`textarea,input,${OPEN_COMMENT}`)
      )
        return;
      if (drag) return finish(false);
      const drawing = panel.dataset.drawing === "true";
      dismissTip(true);
      if (panel.hasAttribute("data-more")) {
        options(false);
        panel.querySelector(MORE_BUTTON)?.focus();
        dismissTip(true);
        if (!drawing) e.stopPropagation();
      } else if (!palette.hidden) {
        colors(false);
        const trigger = panel.querySelector(PALETTE_BUTTON);
        const restore = trigger?.offsetWidth
          ? trigger
          : panel.querySelector(MORE_BUTTON);
        restore?.focus({ preventScroll: true });
        dismissTip(true);
        if (!drawing) e.stopPropagation();
      } else if (open() && !drawing) expand(false);
    },
    true,
  );
  on(panel, "click", (e) => {
    const swatch = e.target.closest("[data-color]");
    if (swatch) {
      color(swatch);
      return;
    }
    const tool = e.target.closest("[data-tool]")?.dataset.tool;
    if (tool === "clear") show("Annotations cleared", true);
    if (notice.contains(e.target)) show("Annotations restored");
    if (tool === "more") {
      options(!panel.hasAttribute("data-more"));
      return;
    }
    if (tool === "palette") {
      colors(palette.hidden);
      return;
    }
    if (panel.hasAttribute("data-more")) options(false);
  });
  let prior;
  function sync() {
    const status = panel.dataset.status;
    if (prior !== status) {
      dismissTip(true);
      options(false);
      colors(false);
      if (status === "recording" || status === "starting") expand(true);
      if (panel.dataset.progress === "true" || status === "idle") expand(false);
      if (status === "starting" || status === "recording") show("");
      if (prior === "starting" && status === "idle" && !panel.dataset.problem)
        show(
          "Recording didn't start. Choose this tab and share it to try again.",
        );
      prior = status;
    }
    layout();
  }
  const observer = new MutationObserver(sync);
  observer.observe(root, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["data-status", "data-count", "data-drawing"],
  });
  expand(false);
  sync();

  return () => {
    observer.disconnect();
    resize.disconnect();
    cancelAnimationFrame(layoutFrame);
    clearTimeout(warmTimer);
    clearTimeout(tipTimer);
    clearTimeout(noticeTimer);
  };
}

function bindPins(root, toolbar, on) {
  let origin;
  let moving;
  let swallow;
  on(
    root,
    "pointerdown",
    (e) => {
      swallow = null;
      const pin = e.target.closest(PIN);
      if (!pin || e.button !== 0 || !e.isPrimary || moving) return;
      const box = pin.closest(COMMENT);
      if (
        box.hasAttribute("data-open") ||
        toolbar.dataset.status !== "recording" ||
        toolbar.dataset.paused === "true"
      )
        return;
      moving = { pin, box, x: e.clientX, y: e.clientY, id: e.pointerId };
      pin.setPointerCapture(e.pointerId);
    },
    true,
  );
  on(root, "pointermove", (e) => {
    if (moving?.id !== e.pointerId) return;
    const { box, x, y } = moving;
    const dx = e.clientX - x,
      dy = e.clientY - y;
    if (!moving.active && Math.hypot(dx, dy) < 5) return;
    moving.active = true;
    moving.dx = Math.min(innerWidth - 16 - x, Math.max(16 - x, dx));
    moving.dy = Math.min(innerHeight - 16 - y, Math.max(16 - y, dy));
    box.dataset.moving = "";
    box.style.translate = moving.dx + "px " + moving.dy + "px";
  });
  function drop(commit) {
    if (!moving) return;
    const { pin, box, dx, dy, id, active } = moving;
    moving = null;
    if (pin.hasPointerCapture(id)) pin.releasePointerCapture(id);
    if (!active) return;
    swallow = pin;
    box.style.translate = "";
    delete box.dataset.moving;
    if (commit) {
      keepNoteForFrame(box);
      moveFeedbackComment(Number(box.dataset.noteId), dx, dy);
    }
    place(box);
  }
  on(root, "pointerup", () => drop(true), true);
  on(root, "pointercancel", () => drop(false), true);
  on(root, "lostpointercapture", () => drop(false), true);
  on(window, "blur", () => drop(false));
  on(
    root,
    "click",
    (e) => {
      if (e.detail && swallow?.contains(e.target)) {
        e.stopImmediatePropagation();
        e.preventDefault();
        swallow = null;
      }
    },
    true,
  );
  on(
    document,
    "keydown",
    (e) => {
      if (e.key === "Escape" && moving) {
        e.stopImmediatePropagation();
        drop(false);
        cancelDrawing(toolbar);
      }
    },
    true,
  );
  function saveNote(box) {
    if (!box.querySelector("textarea").value.trim()) return;
    if (document.activeElement instanceof HTMLElement)
      document.activeElement.blur();
    box.setAttribute("data-saved-now", "");
    clearTimeout(box.saveTimer);
    box.saveTimer = setTimeout(
      () => box.removeAttribute("data-saved-now"),
      SAVED_MARK_MS,
    );
  }
  let corner = "br";
  on(
    root,
    "pointerdown",
    (event) => {
      if (event.target.closest(".rxfb-draw"))
        origin = [event.clientX, event.clientY];
    },
    true,
  );
  on(
    root,
    "pointerup",
    (event) => {
      if (!origin) return;
      corner =
        (event.clientY >= origin[1] ? "b" : "t") +
        (event.clientX >= origin[0] ? "r" : "l");
      origin = null;
    },
    true,
  );

  const anchors = new WeakMap();
  const place = (box) => {
    anchors.set(box, box.style.transform);
    const rect = box.getBoundingClientRect();
    if (!rect.width) return;
    const [y, x] = box.dataset.corner || "br";
    const anchorX = x === "r" ? rect.right : rect.left;
    const anchorY = y === "b" ? rect.bottom : rect.top;
    const px = Math.min(innerWidth - 16, Math.max(16, anchorX));
    const bar = toolbar.getBoundingClientRect();
    let py = anchorY;
    if (
      px > bar.left - 16 &&
      px < bar.right + 16 &&
      py > bar.top - 16 &&
      py < bar.bottom + 16
    ) {
      py = bar.top > innerHeight / 2 ? bar.top - 20 : bar.bottom + 20;
    }
    const editor = box.querySelector(".rxfb-editor");
    const width = editor.offsetWidth;
    const left = Math.max(
      12,
      Math.min(innerWidth - width - 12, px - width / 2),
    );
    const height = editor.offsetHeight;
    const gap = 27;
    const above = py + gap + height > innerHeight - 12 && py > innerHeight / 2;
    const top = above ? py - gap - height : py + gap;
    const bottom = innerHeight - height - 12;
    let clamped = Math.max(12, Math.min(bottom, top));
    if (
      left < bar.right + 8 &&
      left + width > bar.left - 8 &&
      clamped < bar.bottom + 8 &&
      clamped + height > bar.top - 8
    ) {
      const before = bar.top - height - 8;
      const after = bar.bottom + 8;
      if (before >= 12 && (after > bottom || py < bar.top)) clamped = before;
      else if (after <= bottom) clamped = after;
    }
    editor.style.translate = "0 " + (clamped - top) + "px";
    box.style.setProperty("--pin-x", px - rect.left + "px");
    box.style.setProperty("--pin-y", py - rect.top + "px");
    box.style.setProperty("--editor-x", left - rect.left + "px");
    box.style.setProperty("--origin", px - left + "px");
    box.dataset.side = above ? "above" : "below";
  };
  const positionAll = () => root.querySelectorAll(COMMENT).forEach(place);
  let frame;
  function schedulePlacement() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = null;
      positionAll();
    });
  }
  const observer = new MutationObserver((records) => {
    for (const { type, target } of records) {
      if (type === "childList") {
        positionAll();
        return;
      }
      // A page reflow can move the recorder's anchor after the resize event.
      if (
        target === toolbar ||
        (target instanceof HTMLElement &&
          target.matches(COMMENT) &&
          target.style.transform !== anchors.get(target))
      ) {
        schedulePlacement();
      }
    }
  });
  observer.observe(root, {
    childList: true,
    subtree: true,
    attributeFilter: ["style"],
  });
  on(window, "scroll", schedulePlacement, { passive: true });
  on(window, "resize", schedulePlacement);
  on(toolbar, "transitionend", schedulePlacement);

  function cancel(box) {
    const field = box.querySelector("textarea");
    if (!box.dataset.saved) {
      box.querySelector(".rxfb-remove").click();
      return;
    }
    const setter = Object.getOwnPropertyDescriptor(
      HTMLTextAreaElement.prototype,
      "value",
    ).set;
    setter.call(field, box.dataset.saved);
    field.dispatchEvent(new Event("input", { bubbles: true }));
    if (document.activeElement instanceof HTMLElement)
      document.activeElement.blur();
  }

  on(root, "focusin", (event) => {
    const box = event.target.closest(COMMENT);
    if (!box || event.target.tagName !== "TEXTAREA" || event.target.readOnly)
      return;
    if (!box.dataset.corner) box.dataset.corner = corner;
    if (!box.hasAttribute("data-open")) box.dataset.saved = event.target.value;
    clearTimeout(box.closeTimer);
    box.removeAttribute("data-settling");
    box.setAttribute("data-open", "");
    box.querySelector(PIN).setAttribute("aria-expanded", "true");
    place(box);
  });
  on(root, "focusout", (event) => {
    const box = event.target.closest(OPEN_COMMENT);
    if (!box || box.contains(event.relatedTarget)) return;
    box.removeAttribute("data-open");
    box.querySelector(PIN).setAttribute("aria-expanded", "false");
    keepNoteForFrame(box);
  });
  function keepNoteForFrame(box) {
    clearTimeout(box.closeTimer);
    box.setAttribute("data-settling", "");
    box.closeTimer = setTimeout(
      () => box.removeAttribute("data-settling"),
      EDITOR_HOLD_MS,
    );
  }
  on(root, "click", (event) => {
    const box = event.target.closest(COMMENT);
    if (!box) return;
    if (event.target.closest(PIN) && !box.querySelector("textarea").readOnly)
      box.querySelector("textarea").focus({ preventScroll: true });
    if (event.target.closest(".rxfb-save")) saveNote(box);
    if (event.target.closest(".rxfb-cancel")) cancel(box);
  });
  on(root, "keydown", (event) => {
    const box = event.target.closest(OPEN_COMMENT);
    if (!box || event.isComposing) return;
    if (event.key === "Escape") {
      event.stopPropagation();
      cancelDrawing(toolbar);
      cancel(box);
    }
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      event.target.tagName === "TEXTAREA"
    ) {
      event.preventDefault();
      saveNote(box);
    }
  });

  return () => {
    observer.disconnect();
    cancelAnimationFrame(frame);
    for (const box of root.querySelectorAll(COMMENT)) {
      clearTimeout(box.closeTimer);
      clearTimeout(box.saveTimer);
    }
  };
}
