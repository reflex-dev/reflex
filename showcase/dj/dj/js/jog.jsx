// The jog wheel, built as a UI SDK primitive: a slider role whose value is the
// platter's angle. A hand on the platter scratches, the outer ring and the wheel
// nudge, the keys turn it (arrows a little, Page Up/Down more, Home/End to the
// ends of the track). It acts on the DJ engine directly, and follows the deck
// as it plays without rendering again.

import { createElement, useEffect } from "react";
import { createChange, createCommit, definePrimitive, dispatch, live } from "@ui-sdk/core";
import { createVelocityTracker } from "@ui-sdk/core/gesture";
import { wrap } from "@ui-sdk/core/number";
import { usePart, usePrimitive } from "@ui-sdk/react/primitive";
import { dj } from "./engine.js";

const KEY_STEPS = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5, PageUp: 45, PageDown: -45 };

/** The jog wheel's behaviour. */
export const jogWheel = definePrimitive({
  name: "jog-wheel",
  options: {
    disabled: "boolean",
    onValueChange: "callback",
    onValueCommit: "callback",
    onTurn: "callback",
    onTouchChange: "callback",
  },
  live: ["value"],
  commits: ["value"],
  state: () => ({ value: 0, touched: false }),
  api: (context) => {
    const change = createChange(context);
    const commit = createCommit(context);
    let drag = null;
    const angleOf = (event, el) => {
      const box = el.getBoundingClientRect();
      const dx = event.clientX - (box.left + box.width / 2);
      const dy = event.clientY - (box.top + box.height / 2);
      return { deg: (Math.atan2(dy, dx) * 180) / Math.PI, r: Math.hypot(dx, dy) / (box.width / 2) };
    };
    const turn = (delta, reason, event, extra) => {
      const next = wrap(context.store.get().value + delta, 0, 360);
      change("value", next, { reason, event });
      dispatch(context, "onTurn", { delta, ...extra }, { reason, event });
    };
    return {
      /** Follow the deck, without reporting a change. */
      follow: (angle) => {
        if (!drag) context.store.set({ value: angle });
      },
      keydown: (event) => {
        const o = context.options();
        if (o.disabled) return;
        if (event.key === "Home" || event.key === "End") {
          event.preventDefault();
          dispatch(context, "onTurn", { to: event.key === "Home" ? "start" : "end" }, { reason: "keyboard", event });
          commit("value", context.store.get().value, { reason: "keyboard", event });
          return;
        }
        const step = KEY_STEPS[event.key];
        if (step === undefined) return;
        event.preventDefault();
        turn(step * (event.shiftKey ? 4 : 1), "keyboard", event, { edge: true });
        commit("value", context.store.get().value, { reason: "keyboard", event });
      },
      wheel: (event) => {
        if (context.options().disabled) return;
        event.preventDefault();
        turn(-Math.sign(event.deltaY || -event.deltaX) * 6, "wheel", event, { edge: true });
      },
      dragStart: (event, el) => {
        if (context.options().disabled || event.button > 0) return false;
        const { deg, r } = angleOf(event, el);
        // The outer ring bends the pitch; the platter itself scratches.
        const edge = r > 0.86;
        const tracker = createVelocityTracker({ horizon: 50, staleAfter: 40, maxSpeed: 20 });
        drag = { last: deg, edge, tracker, total: 0, t0: event.timeStamp };
        tracker.add(0, 0);
        if (!edge) {
          context.store.set({ touched: true });
          dispatch(context, "onTouchChange", true, { reason: "drag", event });
        }
        return true;
      },
      dragMove: (event, el) => {
        if (!drag) return;
        const { deg } = angleOf(event, el);
        let delta = deg - drag.last;
        if (delta > 180) delta -= 360;
        if (delta < -180) delta += 360;
        drag.last = deg;
        drag.total += delta;
        drag.tracker.add(event.timeStamp - drag.t0, drag.total);
        const speed = drag.tracker.velocity(event.timeStamp - drag.t0) * 1000;
        turn(delta, "drag", event, { edge: drag.edge, speed });
      },
      /** How fast the hand turns the platter now, in degrees a second; 0 once it stops. */
      handSpeed: (now) => (drag ? drag.tracker.velocity(now - drag.t0) * 1000 : 0),
      dragging: () => !!drag && !drag.edge,
      dragEnd: (event) => {
        if (!drag) return;
        const { edge } = drag;
        drag = null;
        if (!edge) {
          context.store.set({ touched: false });
          dispatch(context, "onTouchChange", false, { reason: "drag", event });
        }
        commit("value", context.store.get().value, { reason: "drag", event });
      },
    };
  },
  agent: { actions: [] },
  slots: (slot) => ({
    root: slot({
      role: "slider",
      focus: "tab-stop",
      keys: ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End"],
      attrs: () => ({
        tabindex: "0",
        "aria-valuemin": "0",
        "aria-valuemax": "359",
        "aria-valuenow": undefined,
        "aria-valuetext": undefined,
      }),
      live: live((state) => ({
        "aria-valuenow": String(Math.round(state.value) % 360),
        "aria-valuetext": `${Math.round(state.value) % 360} degrees`,
        "data-touched": state.touched ? "" : undefined,
      })),
      on: {
        keydown: (event, { api }) => api.keydown(event),
      },
      bind: (el, part) => {
        const paint = () => el.style.setProperty("--jog-angle", `${part.store.get().value.toFixed(2)}deg`);
        paint();
        const unsubscribe = part.store.subscribe(paint);
        const down = (event) => {
          if (!part.api.dragStart(event, el)) return;
          el.setPointerCapture?.(event.pointerId);
          el.focus({ preventScroll: true });
          event.preventDefault();
        };
        const move = (event) => part.api.dragMove(event, el);
        const up = (event) => part.api.dragEnd(event);
        const wheel = (event) => part.api.wheel(event);
        el.addEventListener("pointerdown", down);
        el.addEventListener("pointermove", move);
        el.addEventListener("pointerup", up);
        el.addEventListener("pointercancel", up);
        el.addEventListener("wheel", wheel, { passive: false });
        return () => {
          unsubscribe();
          el.removeEventListener("pointerdown", down);
          el.removeEventListener("pointermove", move);
          el.removeEventListener("pointerup", up);
          el.removeEventListener("pointercancel", up);
          el.removeEventListener("wheel", wheel);
        };
      },
    }),
  }),
});

/**
 * The jog wheel of a deck: its ring, platter, hub and cap.
 * @param {object} props The props.
 * @returns {import("react").ReactElement} The jog wheel.
 */
export function JogWheel({ deck, label, disabled, onValueCommit, className, ...props }) {
  const handle = usePrimitive(jogWheel, {
    disabled,
    onValueCommit: (angle, details) => onValueCommit?.(angle, details),
    onTouchChange: (touched) => dj.jogTouch(deck, touched),
    onTurn: (turn) => {
      if (turn.to) dj.jogHome(deck, turn.to === "end");
      else if (turn.edge) dj.jogNudge(deck, turn.delta);
      else dj.scratch(deck, turn.speed ?? 0);
    },
  });
  useEffect(() => {
    // Follow the deck every frame; while a hand holds still, the record stops.
    dj.jogView(deck, (angle) => {
      const api = handle.api;
      if (!api) return;
      if (api.dragging()) dj.scratch(deck, api.handSpeed(performance.now()));
      else api.follow(angle);
    });
    return () => dj.jogView(deck, null);
  }, [deck, handle]);
  return usePart(
    handle,
    "root",
    {},
    {
      ...props,
      className: ["jog", className].filter(Boolean).join(" "),
      children: [
        createElement("span", { key: "r", className: "jog-ring", "aria-hidden": "true" }),
        createElement(
          "span",
          { key: "p", className: "jog-platter", "aria-hidden": "true" },
          createElement("span", { className: "jog-marker" }),
        ),
        createElement("span", { key: "h", className: "jog-hub", "aria-hidden": "true" }),
        createElement("span", { key: "c", className: "jog-cap", "aria-hidden": "true" }, label),
      ],
    },
    "div",
  );
}
