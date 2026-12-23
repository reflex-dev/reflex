/**
 * Unit tests for reflex-feedback's `utils/feedback.js`, the recorder the UI its
 * plugin renders is written over. The module lives in that package and runs
 * against this one's runtime, as it does in an app's `.web`. Recording itself
 * needs a real browser's capture APIs, which the Playwright test exercises.
 */
import { act, createElement, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, test, vi } from "vitest";

import {
  dismissFeedback,
  FeedbackDrawingSurface,
  FeedbackRoot,
  startFeedback,
  toggleFeedbackDrawing,
  useFeedback,
} from "$/utils/feedback";

vi.mock(import("react"), async (importOriginal) => {
  const react = await importOriginal();
  return { ...react, useSyncExternalStore: vi.fn(react.useSyncExternalStore) };
});

// React 19 wants this set when driving roots manually.
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

/** A UI that shows what the recorder tells it. */
const Probe = () => {
  const shown = [
    useFeedback("status"),
    useFeedback("problem"),
    useFeedback("error"),
    useFeedback("comments").length,
  ];
  return createElement("output", null, shown.join("|"));
};

const ui = createElement(
  FeedbackRoot,
  null,
  createElement(Probe),
  createElement(FeedbackDrawingSurface, { className: "surface" }),
);

/** Render the UI, returning its container. */
const mount = () => {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  act(() => root.render(ui));
  return {
    container,
    shown: () => container.querySelector("output").textContent,
    unmount: () => act(() => root.unmount()),
  };
};

/** Let the browser record a tab, returning how to fail each request for one. */
const allowCapture = () => {
  /** @type {{options: any, fail: (error: unknown) => void}[]} */
  const requests = [];
  vi.stubGlobal("MediaRecorder", class {});
  vi.stubGlobal("navigator", {
    ...navigator,
    mediaDevices: {
      getDisplayMedia: (/** @type {any} */ options) =>
        new Promise((_, fail) => requests.push({ options, fail })),
    },
  });
  return requests;
};

afterEach(() => {
  act(() => dismissFeedback());
  vi.unstubAllGlobals();
  vi.useRealTimers();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

describe("FeedbackRoot", () => {
  test("holds the UI, where recording is not available yet, on the server", () => {
    const rendered = document.createElement("template");
    rendered.innerHTML = renderToString(ui);
    const [root, ...rest] = rendered.content.children;
    expect(rest).toEqual([]);
    expect(root.getAttribute("popover")).toBe("manual");
    expect(/** @type {HTMLElement} */ (root).style.pointerEvents).toBe("auto");
    expect(root.hasAttribute("data-feedback-capture")).toBe(true);
    expect(root.innerHTML).toBe("<output>unavailable|||0</output>");
  });

  test("is shown in the browser's top layer once mounted", () => {
    const showPopover = vi.fn();
    const matches = vi.fn(() => false);
    const proto = HTMLElement.prototype;
    Object.assign(proto, { showPopover });
    vi.spyOn(proto, "matches").mockImplementation(matches);
    const { container, unmount } = mount();
    expect(showPopover.mock.contexts).toEqual([container.firstElementChild]);
    unmount();
    // @ts-expect-error jsdom has no popovers.
    delete proto.showPopover;
  });
});

describe("the recorder", () => {
  test("is unavailable, and does nothing, where a tab cannot be recorded", async () => {
    const { shown, unmount } = mount();
    await act(() => startFeedback());
    act(() => toggleFeedbackDrawing());
    expect(shown()).toBe("unavailable|||0");
    expect(document.querySelector(".surface")).toBe(null);
    unmount();
  });

  test("goes back to idle when the user dismisses the prompt", async () => {
    vi.spyOn(console, "info").mockImplementation(() => {});
    const requests = allowCapture();
    const { shown, unmount } = mount();
    expect(shown()).toBe("idle|||0");
    act(() => {
      void startFeedback();
      // The browser is asked once, however often the button is clicked.
      void startFeedback();
    });
    expect(shown()).toBe("starting|||0");
    expect(requests.length).toBe(1);
    await act(async () =>
      requests[0].fail(new DOMException("", "NotAllowedError")),
    );
    expect(shown()).toBe("idle|||0");
    unmount();
  });

  test("tells why a tab was not recorded, and leaves out sound it cannot record", async () => {
    vi.useFakeTimers();
    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.spyOn(console, "error").mockImplementation(() => {});
    const requests = allowCapture();
    const { shown, unmount } = mount();

    act(() => void startFeedback());
    await act(async () =>
      requests[0].fail(new DOMException("No sound", "NotReadableError")),
    );
    expect(shown()).toBe("idle|no_sound|NotReadableError|0");

    // Trying again takes the problem back, and asks for the video only.
    act(() => void startFeedback());
    expect(shown()).toBe("starting|||0");
    expect(requests.map(({ options }) => options.audio)).toEqual([true, false]);
    await act(async () =>
      requests[1].fail(new DOMException("None", "NotFoundError")),
    );
    expect(shown()).toBe("idle|no_source|NotFoundError: None|0");

    act(() => void startFeedback());
    await act(async () => requests[2].fail(new Error("Broken")));
    expect(shown()).toBe("idle|failed|Error: Broken|0");
    act(() => void vi.advanceTimersByTime(14_999));
    expect(shown()).toBe("idle|failed|Error: Broken|0");
    act(() => void vi.advanceTimersByTime(1));
    expect(shown()).toBe("idle|||0");
    unmount();
  });
});

test("the drawing surface forwards pointer events while drawing the box", () => {
  // Expose the drawing surface without starting a tab capture in jsdom.
  vi.mocked(useSyncExternalStore).mockReturnValueOnce(true);
  const container = document.createElement("div");
  const root = createRoot(container);
  const onPointerDown = vi.fn();
  const onPointerMove = vi.fn();
  const onPointerUp = vi.fn();
  act(() => {
    root.render(
      createElement(FeedbackDrawingSurface, {
        onPointerDown,
        onPointerMove,
        onPointerUp,
      }),
    );
  });
  const surface = /** @type {HTMLElement} */ (container.firstElementChild);
  surface.setPointerCapture = vi.fn();
  /** @param {string} type */
  const dispatch = (type, pointerId = 1, button = 0) => {
    act(() => {
      const event = new MouseEvent(type, { bubbles: true, button });
      surface.dispatchEvent(
        Object.assign(event, { pointerId, isPrimary: true }),
      );
    });
  };
  dispatch("pointerdown");
  dispatch("pointermove");
  expect(surface.setPointerCapture).toHaveBeenCalledWith(1);
  expect(surface.childElementCount).toBe(1);
  dispatch("pointerup");
  expect(surface.childElementCount).toBe(0);
  expect(onPointerDown).toHaveBeenCalledTimes(1);
  expect(onPointerMove).toHaveBeenCalledTimes(1);
  expect(onPointerUp).toHaveBeenCalledTimes(1);

  dispatch("pointerdown", 2, 2);
  expect(surface.childElementCount).toBe(0);
  dispatch("pointerdown", 3);
  dispatch("pointerup", 2);
  expect(surface.childElementCount).toBe(1);
  dispatch("lostpointercapture", 3);
  expect(surface.childElementCount).toBe(0);
  dispatch("pointerdown", 4);
  expect(surface.setPointerCapture).toHaveBeenLastCalledWith(4);
  dispatch("pointerup", 4);
  expect(surface.childElementCount).toBe(0);
  act(() => root.unmount());
});
