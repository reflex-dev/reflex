// One controller for the page's whiteboard, shared by the canvas and the
// sidebar. `rx.ui.js.once` makes one per memoized component Reflex splits a
// page into, so the sidebar's would never reach the canvas.
import { createController } from "@ui-sdk/core";

export const boardController = createController();
