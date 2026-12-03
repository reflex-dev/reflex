// A rotary knob, built as a UI SDK primitive: a slider role turned by a vertical
// drag, the wheel, or the keys of a slider (arrows, Page Up/Down, Home/End).
// Given a `param`, it reads and sets that control of the DJ engine directly, so
// the sound follows the hand with no round trip; it still reports each change
// and the value at release to Reflex.

import { createElement, useCallback, useLayoutEffect, useSyncExternalStore } from "react";
import { createChange, createCommit, definePrimitive } from "@ui-sdk/core";
import { clamp, fractionOf, roundTo, stepBy, stepFromKey } from "@ui-sdk/core/number";
import { usePart, usePrimitive } from "@ui-sdk/react/primitive";
import { dj } from "./engine.js";

const SWEEP = 270;

/** The knob's behaviour. */
export const knob = definePrimitive({
  name: "knob",
  options: {
    defaultValue: "number",
    min: "number",
    max: "number",
    step: "number",
    largeStep: "number",
    center: "number",
    resetValue: "number",
    disabled: "boolean",
    onValueChange: "callback",
    onValueCommit: "callback",
    read: "value",
  },
  commits: ["value"],
  state: (options) => ({
    value: options.value ?? options.defaultValue ?? options.min ?? 0,
    min: options.min ?? 0,
    max: options.max ?? 100,
    dragging: false,
    disabled: !!options.disabled,
  }),
  sync: (options) => ({
    min: options.min ?? 0,
    max: options.max ?? 100,
    disabled: !!options.disabled,
  }),
  api: (context) => {
    const change = createChange(context);
    const commit = createCommit(context);
    let drag = null;
    let wheelTimer;
    context.onDestroy(() => clearTimeout(wheelTimer));
    const range = () => {
      const o = context.options();
      const min = o.min ?? 0;
      const max = o.max ?? 100;
      return { min, max, step: o.step ?? 1, largeStep: o.largeStep ?? (max - min) / 10 };
    };
    const snap = (v) => {
      const r = range();
      const stepped = r.step ? r.min + Math.round((v - r.min) / r.step) * r.step : v;
      return roundTo(clamp(stepped, r.min, r.max), 6);
    };
    // Where a step starts: the engine's value when the knob turns one of its params.
    const value = () => context.options().read?.() ?? context.store.get().value;
    const ask = (v, reason, event, commitNow) => {
      const next = snap(v);
      if (next !== value()) change("value", next, { reason, event });
      if (commitNow) commit("value", next, { reason, event });
    };
    return {
      /** Follow a value set elsewhere, without reporting a change. */
      follow: (v) => {
        if (typeof v === "number" && v !== value()) context.store.set({ value: v });
      },
      setValue: (v, event) => ask(v, "set", event, true),
      reset: (event) => {
        const o = context.options();
        ask(o.resetValue ?? o.center ?? o.defaultValue ?? range().min, "reset", event, true);
      },
      keydown: (event) => {
        const move = stepFromKey(event);
        if (!move || context.store.get().disabled) return;
        event.preventDefault();
        ask(stepBy(value(), move, range()), "keyboard", event, true);
      },
      wheel: (event) => {
        if (context.store.get().disabled) return;
        event.preventDefault();
        const r = range();
        const direction = event.deltaY > 0 || event.deltaX < 0 ? -1 : 1;
        ask(value() + direction * Math.max(r.step, (r.max - r.min) / 50), "wheel", event, false);
        clearTimeout(wheelTimer);
        wheelTimer = setTimeout(() => commit("value", value(), { reason: "wheel", event }), 300);
      },
      dragStart: (event) => {
        if (context.store.get().disabled || event.button > 0) return false;
        drag = { x: event.clientX, y: event.clientY, value: value() };
        context.store.set({ dragging: true });
        return true;
      },
      dragMove: (event) => {
        if (!drag) return;
        const r = range();
        // Up and right turn it clockwise; 200px is the whole sweep, Shift is finer.
        const travel = drag.y - event.clientY + (event.clientX - drag.x);
        const fine = event.shiftKey ? 0.2 : 1;
        ask(drag.value + (travel / 200) * (r.max - r.min) * fine, "drag", event, false);
      },
      dragEnd: (event) => {
        if (!drag) return;
        drag = null;
        context.store.set({ dragging: false });
        commit("value", value(), { reason: "drag", event });
      },
    };
  },
  agent: { actions: ["setValue", "reset"] },
  slots: (slot) => ({
    root: slot({
      role: "slider",
      focus: "tab-stop",
      keys: ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End"],
      attrs: (state) => ({
        tabindex: state.disabled ? "-1" : "0",
        "aria-valuenow": String(state.value),
        "aria-valuemin": String(state.min),
        "aria-valuemax": String(state.max),
        "aria-disabled": state.disabled ? "true" : undefined,
        "data-dragging": state.dragging ? "" : undefined,
      }),
      on: {
        keydown: (event, { api }) => api.keydown(event),
        dblclick: (event, { api }) => api.reset(event),
      },
      bind: (el, part) => {
        const down = (event) => {
          if (!part.api.dragStart(event)) return;
          el.setPointerCapture?.(event.pointerId);
          el.focus({ preventScroll: true });
          event.preventDefault();
        };
        const move = (event) => part.api.dragMove(event);
        const up = (event) => part.api.dragEnd(event);
        const wheel = (event) => part.api.wheel(event);
        el.addEventListener("pointerdown", down);
        el.addEventListener("pointermove", move);
        el.addEventListener("pointerup", up);
        el.addEventListener("pointercancel", up);
        el.addEventListener("wheel", wheel, { passive: false });
        return () => {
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

const noop = () => () => {};

/**
 * The value of an engine param, kept current.
 * @param {string|undefined} param The param.
 * @returns {number|undefined} Its value.
 */
export function useParam(param) {
  const subscribe = useCallback((fn) => (param ? dj.subscribe(param, fn) : noop()), [param]);
  const read = () => (param ? dj.get(param) : undefined);
  return useSyncExternalStore(subscribe, read, read);
}

/**
 * The knob, drawn as the controller's: a scale of ticks, a spectrum or an arc
 * around a knurled body whose cap points at the value.
 * @param {object} props The props.
 * @returns {import("react").ReactElement} The knob.
 */
export function Knob({
  param,
  value,
  defaultValue,
  min = 0,
  max = 100,
  step = 1,
  largeStep,
  center,
  resetValue,
  disabled,
  scale = "ticks",
  onChange,
  onValueCommit,
  className,
  style,
  ...props
}) {
  const engineValue = useParam(param);
  const current = param ? engineValue : value;
  // The knob holds its own value and follows the engine's (or the `value`
  // given), so a fast run of changes never waits on an echo.
  const handle = usePrimitive(knob, {
    defaultValue: current ?? defaultValue,
    min,
    max,
    step,
    largeStep,
    center,
    resetValue,
    disabled,
    onValueChange: (next, details) => {
      if (param) dj.set(param, next);
      onChange?.(next, details);
    },
    onValueCommit: (next, details) => onValueCommit?.(next, details),
    read: param ? () => dj.get(param) : undefined,
  });
  useLayoutEffect(() => {
    handle.api?.follow(current);
  }, [handle, current]);
  const v = current ?? defaultValue ?? min;
  const at = fractionOf(v, { min, max }) * SWEEP;
  const mid = center === undefined ? 0 : fractionOf(center, { min, max }) * SWEEP;
  const children = [
    createElement("span", { key: "s", className: "knob-scale", "aria-hidden": "true" }),
    createElement(
      "span",
      { key: "b", className: "knob-body", "aria-hidden": "true" },
      createElement("span", { className: "knob-cap" }),
    ),
  ];
  if (scale === "spectrum") children.push(createElement("span", { key: "m", className: "knob-marker", "aria-hidden": "true" }));
  return usePart(
    handle,
    "root",
    {},
    {
      ...props,
      className: ["knob", className].filter(Boolean).join(" "),
      "aria-valuenow": String(v),
      "data-scale": scale,
      "data-at-center": center !== undefined && v === center ? "" : undefined,
      style: {
        ...style,
        "--knob-angle": `${at - SWEEP / 2}deg`,
        "--lit-start": `${Math.min(at, mid)}deg`,
        "--lit-end": `${Math.max(at, mid)}deg`,
      },
      children,
    },
    "div",
  );
}
