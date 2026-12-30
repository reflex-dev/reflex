import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import usePasteHandler from "$/utils/helpers/paste";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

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

test("reattaches paste listener when target element is replaced with the same id (#8594)", async () => {
  const handler = vi.fn();
  const container = document.createElement("div");
  document.body.appendChild(container);

  function Listener({ singleLine }) {
    usePasteHandler(["editor"], {}, handler);
    return singleLine
      ? createElement("input", { id: "editor" })
      : createElement("textarea", { id: "editor" });
  }

  const makePasteEvent = (text) =>
    Object.assign(new Event("paste"), {
      clipboardData: {
        items: [
          {
            kind: "string",
            type: "text/plain",
            getAsString: (cb) => cb(text),
          },
        ],
      },
    });

  const root = createRoot(container);
  try {
    await act(() => root.render(createElement(Listener, { singleLine: false })));
    const firstTextarea = document.getElementById("editor");
    expect(firstTextarea?.tagName).toBe("TEXTAREA");

    firstTextarea.dispatchEvent(makePasteEvent("first paste"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenCalledWith([["text/plain", "first paste"]]),
    );

    await act(() => root.render(createElement(Listener, { singleLine: true })));
    const input = document.getElementById("editor");
    expect(input?.tagName).toBe("INPUT");

    // Old detached element must no longer trigger the handler.
    firstTextarea.dispatchEvent(makePasteEvent("stale paste"));
    input.dispatchEvent(makePasteEvent("second paste"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenCalledWith([["text/plain", "second paste"]]),
    );
    expect(handler).toHaveBeenCalledTimes(2);

    await act(() => root.render(createElement(Listener, { singleLine: false })));
    const secondTextarea = document.getElementById("editor");
    expect(secondTextarea?.tagName).toBe("TEXTAREA");

    secondTextarea.dispatchEvent(makePasteEvent("third paste"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenCalledWith([["text/plain", "third paste"]]),
    );
    expect(handler).toHaveBeenCalledTimes(3);
  } finally {
    await act(() => root.unmount());
    container.remove();
  }
});
