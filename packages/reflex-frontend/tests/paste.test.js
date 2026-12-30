import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import usePasteHandler from "$/utils/helpers/paste";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

/**
 * Paste text into an element.
 * @param {EventTarget} target Where the paste happens.
 * @param {string} text The pasted text.
 * @returns {void}
 */
const paste = (target, text) => {
  target.dispatchEvent(
    Object.assign(new Event("paste", { bubbles: true }), {
      clipboardData: {
        items: [
          {
            kind: "string",
            type: "text/plain",
            getAsString: (cb) => cb(text),
          },
        ],
      },
    }),
  );
};

/**
 * Render elements next to a paste handler that is never rendered again.
 * @param {string[]} targets The ids the handler listens on.
 * @param {import("react").ReactNode} initial The elements to start with.
 * @returns {Promise<{
 *   pasted: () => Promise<string[]>,
 *   show: (elements: import("react").ReactNode) => Promise<void>,
 *   unmount: () => Promise<void>,
 * }>} The texts the handler got so far, and functions to change the page.
 */
const renderPage = async (targets, initial) => {
  const texts = [];
  const onPaste = (data) => {
    texts.push(...data.map(([, text]) => text));
  };
  function Listener() {
    usePasteHandler(targets, {}, onPaste);
    return null;
  }
  const page = document.body.appendChild(document.createElement("div"));
  const listener = createRoot(document.createElement("div"));
  const root = createRoot(page);
  const show = (elements) => act(async () => root.render(elements));
  await show(initial);
  await act(async () => listener.render(createElement(Listener)));
  return {
    pasted: async () => {
      await new Promise((resolve) => setTimeout(resolve));
      return texts;
    },
    show,
    unmount: async () => {
      await act(async () => listener.unmount());
      await act(async () => root.unmount());
      page.remove();
    },
  };
};

test("pasting dispatches the event without consuming its result stream", async () => {
  const then = vi.fn();
  const handler = vi.fn(() => ({ then }));
  function Listener() {
    usePasteHandler([], {}, handler);
    return null;
  }
  const root = createRoot(document.createElement("div"));
  try {
    await act(() => root.render(createElement(Listener)));
    document.dispatchEvent(
      Object.assign(new Event("paste"), {
        clipboardData: {
          items: [
            {
              kind: "string",
              type: "text/plain",
              getAsString: (cb) => cb("abc"),
            },
          ],
        },
      }),
    );
    await vi.waitFor(() =>
      expect(handler).toHaveBeenCalledWith([["text/plain", "abc"]]),
    );
    expect(then).not.toHaveBeenCalled();
  } finally {
    await act(() => root.unmount());
  }
});

test("a target replaced by another element with the same id still pastes", async () => {
  const page = await renderPage(
    ["editor"],
    createElement("textarea", { id: "editor" }),
  );
  try {
    const textarea = document.getElementById("editor");
    paste(textarea, "first");
    await page.show(createElement("input", { id: "editor" }));
    paste(document.getElementById("editor"), "second");
    paste(textarea, "removed element");
    await page.show(createElement("textarea", { id: "editor" }));
    paste(document.getElementById("editor"), "third");
    expect(await page.pasted()).toEqual(["first", "second", "third"]);
  } finally {
    await page.unmount();
  }
});

test("the handler follows an id that moves to another element", async () => {
  const inputs = (...ids) =>
    ids.map((id, key) => createElement("input", { id, key }));
  const page = await renderPage(["editor"], inputs("editor", "other"));
  try {
    const [first, second] = document.querySelectorAll("input");
    await page.show(inputs("other", "editor"));
    expect(document.getElementById("editor")).toBe(second);
    paste(first, "other");
    paste(second, "editor");
    expect(await page.pasted()).toEqual(["editor"]);
  } finally {
    await page.unmount();
  }
});

test("targets paste as they appear, without waiting for each other", async () => {
  const page = await renderPage(["one", "two"], null);
  try {
    await page.show(createElement("input", { id: "one", key: "one" }));
    paste(document.getElementById("one"), "one");
    await page.show([
      createElement("input", { id: "one", key: "one" }),
      createElement("input", { id: "two", key: "two" }),
    ]);
    paste(document.getElementById("one"), "one again");
    paste(document.getElementById("two"), "two");
    expect(await page.pasted()).toEqual(["one", "one again", "two"]);
  } finally {
    await page.unmount();
  }
});

test("unmounting the handler stops it, also for targets that appear later", async () => {
  const texts = vi.fn();
  function Listener() {
    usePasteHandler(["editor"], {}, texts);
    return null;
  }
  const target = document.body.appendChild(document.createElement("input"));
  target.id = "editor";
  const root = createRoot(document.createElement("div"));
  await act(async () => root.render(createElement(Listener)));
  await act(async () => root.unmount());
  const later = document.createElement("input");
  later.id = "editor";
  try {
    paste(target, "attached before");
    target.replaceWith(later);
    await new Promise((resolve) => setTimeout(resolve));
    paste(later, "appeared later");
    await new Promise((resolve) => setTimeout(resolve));
    expect(texts).not.toHaveBeenCalled();
  } finally {
    later.remove();
  }
});
