// The small React pieces the page needs around the engine: what a deck's display
// shows live, the stage that scales the controller to the viewport, and the
// bridge between the engine and Reflex state.

import { createElement, useEffect, useLayoutEffect, useRef, useState } from "react";
import { dj } from "./engine.js";

const useIsoLayoutEffect = typeof window === "undefined" ? useEffect : useLayoutEffect;

/**
 * An element whose content the engine writes every frame: a time, the tempo,
 * a waveform. The overview seeks where it is pressed.
 * @param {object} props The props.
 * @returns {import("react").ReactElement} The element.
 */
export function DeckLive({ deck, part, element = "span", children, ...props }) {
  const ref = useRef(null);
  useEffect(() => {
    dj.view(deck, part, ref.current);
    return () => dj.view(deck, part, null);
  }, [deck, part]);
  const extra = {};
  if (part === "overview") {
    const seek = (event) => {
      const box = event.currentTarget.getBoundingClientRect();
      dj.seekFraction(deck, (event.clientX - box.left) / box.width);
    };
    extra.onPointerDown = (event) => {
      event.currentTarget.setPointerCapture?.(event.pointerId);
      seek(event);
    };
    extra.onPointerMove = (event) => {
      if (event.buttons) seek(event);
    };
  }
  return createElement(element, { ref, ...props, ...extra }, children);
}

const DESIGN = { minWidth: 1480, maxWidth: 2240, height: 1120 };

/**
 * Scale the controller to fit the viewport, as the hardware it pictures would:
 * its height is fixed and its width grows with wide screens, up to a point.
 * @returns {{scale: number, width: number}} The scale and the design width.
 */
function measure() {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const pad = Math.min(64, Math.max(24, 0.06 * Math.min(vw, vh)));
  const scale = Math.min((vh - pad) / DESIGN.height, (vw - pad) / DESIGN.minWidth);
  const width = Math.min(DESIGN.maxWidth, Math.max(DESIGN.minWidth, (vw - pad) / scale));
  return { scale, width };
}

/**
 * The stage: a fixed design scaled to the viewport.
 * @param {object} props The props.
 * @returns {import("react").ReactElement} The stage.
 */
export function Stage({ children, ...props }) {
  const [size, setSize] = useState(null);
  useIsoLayoutEffect(() => {
    const update = () => setSize(measure());
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return createElement(
    "main",
    {
      ...props,
      className: "stage",
      "data-ready": size ? "" : undefined,
      style: size
        ? { "--stage-scale": size.scale, "--stage-width": `${size.width}px`, "--stage-height": `${DESIGN.height}px` }
        : undefined,
    },
    createElement("div", { className: "stage-scaler" }, children),
  );
}

/**
 * The bridge: hands the engine what the state holds (the library, what each deck
 * has loaded, the settings kept), and hands the state what happens in the
 * engine that it keeps.
 * @param {object} props The props.
 * @returns {null} Nothing: it renders no element.
 */
export function Bridge({ tracks, decks, settings, hydrated, onLoad, onTracksAdded, onTrackAnalyzed, onCommit, onDeckSettings }) {
  useEffect(() => {
    dj.start();
  }, []);
  useEffect(() => {
    dj.bridge = { onLoad, onTracksAdded, onTrackAnalyzed, onCommit, onDeckSettings };
  }, [onLoad, onTracksAdded, onTrackAnalyzed, onCommit, onDeckSettings]);
  useEffect(() => {
    dj.setLibrary(tracks);
  }, [tracks]);
  const [a, b] = decks ?? [];
  useEffect(() => {
    dj.setDecks([a, b]);
  }, [a, b]);
  // The settings kept from an earlier visit apply once, when the state arrives;
  // later changes of them are the engine's own, reported back.
  const restored = useRef(false);
  useEffect(() => {
    if (!hydrated || restored.current) return;
    restored.current = true;
    if (settings?.saved) dj.restore(settings);
  }, [hydrated, settings]);
  return null;
}
