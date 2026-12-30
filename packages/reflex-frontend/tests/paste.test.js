import { act, createElement, useState } from "react";
import { createRoot } from "react-dom/client";
import { expect, test, vi } from "vitest";
import usePasteHandler from "$/utils/helpers/paste";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function makePasteEvent(text) {
  return Object.assign(
    new Event("paste", { bubbles: true, cancelable: true }),
    {
      clipboardData: {
        items: [
          {
            kind: "string",
            type: "text/plain",
            getAsString: (cb) => cb(text),
          },
        ],
      },
    },
  );
}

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
    document.dispatchEvent(makePasteEvent("abc"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenCalledWith([["text/plain", "abc"]]),
    );
    expect(then).not.toHaveBeenCalled();
  } finally {
    await act(() => root.unmount());
  }
});

test("reattaches paste listener when a target element is replaced with the same ID", async () => {
  const handler = vi.fn();
  const targets = ["editor"];
  let toggleEditor;

  function App() {
    const [singleLine, setSingleLine] = useState(false);
    toggleEditor = () => setSingleLine((prev) => !prev);
    usePasteHandler(targets, {}, handler);
    return singleLine
      ? createElement("input", { id: "editor" })
      : createElement("textarea", { id: "editor" });
  }

  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  try {
    await act(() => root.render(createElement(App)));
    const firstTextarea = document.getElementById("editor");
    expect(firstTextarea?.tagName).toBe("TEXTAREA");

    firstTextarea.dispatchEvent(makePasteEvent("first paste"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenLastCalledWith([["text/plain", "first paste"]]),
    );
    expect(handler).toHaveBeenCalledTimes(1);

    await act(() => toggleEditor());
    await Promise.resolve();
    const replacementInput = document.getElementById("editor");
    expect(replacementInput?.tagName).toBe("INPUT");

    // Detached element should no longer invoke the handler.
    firstTextarea.dispatchEvent(makePasteEvent("stale paste"));
    replacementInput.dispatchEvent(makePasteEvent("second paste"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenLastCalledWith([
        ["text/plain", "second paste"],
      ]),
    );
    expect(handler).toHaveBeenCalledTimes(2);

    // Toggling back to a new textarea with the same ID also reattaches once.
    await act(() => toggleEditor());
    await Promise.resolve();
    const secondTextarea = document.getElementById("editor");
    expect(secondTextarea?.tagName).toBe("TEXTAREA");
    expect(secondTextarea).not.toBe(firstTextarea);

    secondTextarea.dispatchEvent(makePasteEvent("third paste"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenLastCalledWith([["text/plain", "third paste"]]),
    );
    expect(handler).toHaveBeenCalledTimes(3);
  } finally {
    await act(() => root.unmount());
    container.remove();
  }
});

test("tracks late-mounted, partially mounted, and re-identified targets without duplicates", async () => {
  const handler = vi.fn();
  const targets = ["slot-a", "slot-b"];
  let setMode;

  function App() {
    const [mode, updateMode] = useState("only-a");
    setMode = updateMode;
    usePasteHandler(targets, {}, handler);
    return createElement(
      "div",
      null,
      mode === "replaced-a"
        ? createElement("input", { id: "slot-a" })
        : createElement("textarea", { id: "slot-a" }),
      mode !== "only-a" ? createElement("input", { id: "slot-b" }) : null,
    );
  }

  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  try {
    await act(() => root.render(createElement(App)));
    document.getElementById("slot-a").dispatchEvent(makePasteEvent("on-a-1"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenLastCalledWith([["text/plain", "on-a-1"]]),
    );
    expect(handler).toHaveBeenCalledTimes(1);

    await act(() => setMode("both"));
    await Promise.resolve();
    document.getElementById("slot-b").dispatchEvent(makePasteEvent("on-b-1"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenLastCalledWith([["text/plain", "on-b-1"]]),
    );
    expect(handler).toHaveBeenCalledTimes(2);

    // Replacing slot-a reattaches slot-a and leaves slot-b attached once.
    await act(() => setMode("replaced-a"));
    await Promise.resolve();
    document.getElementById("slot-a").dispatchEvent(makePasteEvent("on-a-2"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenLastCalledWith([["text/plain", "on-a-2"]]),
    );
    expect(handler).toHaveBeenCalledTimes(3);

    document.getElementById("slot-b").dispatchEvent(makePasteEvent("on-b-2"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenLastCalledWith([["text/plain", "on-b-2"]]),
    );
    expect(handler).toHaveBeenCalledTimes(4);

    // Moving an id attribute onto a different element reattaches cleanly.
    const slotB = document.getElementById("slot-b");
    const other = document.createElement("input");
    container.appendChild(other);
    slotB.removeAttribute("id");
    other.setAttribute("id", "slot-b");
    await Promise.resolve();

    slotB.dispatchEvent(makePasteEvent("stale-b"));
    other.dispatchEvent(makePasteEvent("moved-b"));
    await vi.waitFor(() =>
      expect(handler).toHaveBeenLastCalledWith([["text/plain", "moved-b"]]),
    );
    expect(handler).toHaveBeenCalledTimes(5);
  } finally {
    await act(() => root.unmount());
    container.remove();
  }
});

test("cleans up listeners and stops observing after unmount", async () => {
  const handler = vi.fn();
  const targets = ["cleanup-target"];

  function Listener() {
    usePasteHandler(targets, {}, handler);
    return null;
  }

  const target = document.createElement("textarea");
  target.id = "cleanup-target";
  document.body.appendChild(target);

  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  try {
    await act(() => root.render(createElement(Listener)));
    await act(() => root.unmount());

    target.dispatchEvent(makePasteEvent("after-unmount"));
    await Promise.resolve();
    expect(handler).not.toHaveBeenCalled();

    // Replacing the target after unmount must not attach a leaked listener.
    target.remove();
    const replacement = document.createElement("input");
    replacement.id = "cleanup-target";
    document.body.appendChild(replacement);
    await Promise.resolve();
    replacement.dispatchEvent(makePasteEvent("after-unmount-replace"));
    await Promise.resolve();
    expect(handler).not.toHaveBeenCalled();
    replacement.remove();
  } finally {
    target.remove();
    container.remove();
  }
});
