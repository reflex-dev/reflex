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
