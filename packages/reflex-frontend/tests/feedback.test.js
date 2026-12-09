/**
 * Unit tests for reflex-feedback's `utils/feedback.js`, the launcher its plugin
 * wraps the app in. The module lives in that package and runs against this
 * one's runtime, as it does in an app's `.web`. Recording itself needs a real
 * browser's capture APIs, which the Playwright test exercises.
 */
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, test, vi } from "vitest";

import { FeedbackLauncher } from "$/utils/feedback";

// React 19 wants this set when driving roots manually.
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const app = createElement("main", null, "the app");

/** Render the launcher around the app, returning the container. */
const mount = () => {
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  act(() => root.render(createElement(FeedbackLauncher, null, app)));
  return { container, unmount: () => act(() => root.unmount()) };
};

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

describe("FeedbackLauncher", () => {
  test("renders the app and the styles on the server, but no button", () => {
    const rendered = document.createElement("template");
    rendered.innerHTML = renderToString(
      createElement(FeedbackLauncher, null, app),
    );
    const [style, main, ...rest] = rendered.content.children;
    expect(rest).toEqual([]);
    expect(style.getAttribute("data-href")).toBe("reflex-feedback");
    expect(main.outerHTML).toBe("<main>the app</main>");
  });

  test("renders only the app where a tab cannot be recorded", () => {
    const { container, unmount } = mount();
    expect(container.innerHTML).toBe("<main>the app</main>");
    unmount();
  });

  test("adds the button where a tab can be recorded", async () => {
    /** @type {(error: Error) => void} */
    let dismiss = () => {};
    vi.stubGlobal("MediaRecorder", class {});
    vi.stubGlobal("navigator", {
      ...navigator,
      mediaDevices: {
        getDisplayMedia: () =>
          new Promise((_, reject) => {
            dismiss = reject;
          }),
      },
    });
    const { container, unmount } = mount();
    const button = container.querySelector("button");
    expect(container.innerHTML).toBe(`<main>the app</main>${button.outerHTML}`);
    expect(button.className).toBe("rxfb-launcher");
    expect(button.textContent).toBe("Feedback");
    // The button hides while the browser asks which tab to record.
    act(() => button.click());
    expect(container.innerHTML).toBe("<main>the app</main>");
    // And comes back when the user dismisses the prompt.
    await act(async () => dismiss(new DOMException("", "NotAllowedError")));
    expect(container.innerHTML).toBe(`<main>the app</main>${button.outerHTML}`);
    unmount();
  });
});
