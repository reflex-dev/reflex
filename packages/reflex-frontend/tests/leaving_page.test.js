/** The hold of a page that a navigation may be leaving. */
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import {
  endHold,
  eventAdded,
  startHold,
  watchInput,
} from "$/utils/helpers/leaving_page";

let socket;
let stopWatching;
/** Press on an element, which is then the control the user last used. */
let use;

beforeEach(() => {
  vi.useFakeTimers();
  document.body.innerHTML = `
    <button id="leave"><svg><path></path></svg></button>
    <button id="other"><svg><path></path></svg></button>
    <a id="link" href="https://example.com/"><b></b></a>
    <form action="/search"><button id="inside"></button><i></i></form>
    <div id="card"><b></b><i></i></div>`;
  socket = { reconnect: vi.fn() };
  // A script cannot dispatch a trusted event, so pass the listeners one.
  const listen = vi.spyOn(window, "addEventListener");
  stopWatching = watchInput();
  const recordUse = listen.mock.calls.find(([type]) => type === "click")[1];
  listen.mockRestore();
  use = (selector, isTrusted = true) => {
    const path = [];
    for (let node = find(selector); node; node = node.parentNode)
      path.push(node);
    recordUse({ isTrusted, composedPath: () => [...path, window] });
  };
});

afterEach(() => {
  endHold(socket);
  stopWatching();
  vi.useRealTimers();
  document.body.replaceChildren();
});

const find = (selector) => document.querySelector(selector);

/** The React event a trigger passes. */
const reactEvent = (selector, { on = null, ...native } = {}) => ({
  currentTarget: on && find(on),
  nativeEvent: {
    isTrusted: true,
    type: "click",
    timeStamp: performance.now(),
    target: find(selector),
    ...native,
  },
});

const leave = (...options) => {
  use("#leave path");
  startHold(socket, () => false, ...options);
};

test.each([
  ["a click on another control", () => reactEvent("#other path")],
  [
    "a click on its handler's element",
    () => reactEvent("#card b", { on: "#card" }),
  ],
  ["a click without a pointer", () => reactEvent("#other", { detail: 0 })],
  ["typing in another control", () => reactEvent("#other", { type: "input" })],
])("%s that adds a backend event ends the hold", (_name, trigger) => {
  leave();
  eventAdded(socket, [trigger()], true);
  expect(socket.leavingPage).toBeNull();
});

test.each([
  ["the control that navigated", () => [reactEvent("#leave")]],
  ["a script", () => [reactEvent("#other", { isTrusted: false })]],
  ["a pointer passing by", () => [reactEvent("#other", { type: "mouseover" })]],
  [
    "input from before the hold",
    () => [reactEvent("#other", { timeStamp: -1 })],
  ],
  ["an interval", () => ["2026-12-28"]],
  ["a trigger without arguments", () => undefined],
])("a backend event of %s waits for the end of the hold", (_name, args) => {
  leave();
  eventAdded(socket, args(), true);
  expect(socket.leavingPage).not.toBeNull();
  vi.advanceTimersByTime(9999);
  expect(socket.reconnect).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(socket.leavingPage).toBeNull();
  expect(socket.reconnect).toHaveBeenCalledTimes(1);
});

test("a frontend event does not end the hold", () => {
  leave();
  eventAdded(socket, [reactEvent("#other")], false);
  expect(socket.leavingPage).not.toBeNull();
});

test("every part of the element with the handler is the control that navigated", () => {
  use("#card b");
  startHold(socket, () => false);
  eventAdded(socket, [reactEvent("#card i", { on: "#card" })], true);
  expect(socket.leavingPage).not.toBeNull();
});

test("the control whose event redirects is the one that navigated, not one used since", () => {
  use("#leave path");
  eventAdded(socket, [reactEvent("#leave")], true);
  use("#card b");
  startHold(socket, () => false);
  eventAdded(socket, [reactEvent("#leave")], true);
  expect(socket.leavingPage).not.toBeNull();
  eventAdded(socket, [reactEvent("#card b", { on: "#card" })], true);
  expect(socket.leavingPage).toBeNull();
});

test.each([
  ["a link", "#leave", "#link b"],
  ["the form with an action around the control", "#inside", "form i"],
])("%s used before an event redirects did not navigate", (_name, control, since) => {
  use(control);
  eventAdded(socket, [reactEvent(control)], true);
  use(since);
  startHold(socket, () => false, false, true);
  eventAdded(socket, [reactEvent(control)], true);
  expect(socket.leavingPage).not.toBeNull();
  // If the redirect kept the page, another control still ends the hold.
  eventAdded(socket, [reactEvent("#other")], true);
  expect(socket.leavingPage).toBeNull();
});

test("a link is the control that navigated, not one that added an event before", () => {
  use("#other");
  eventAdded(socket, [reactEvent("#other")], true);
  use("#link b");
  startHold(socket, () => false);
  eventAdded(socket, [reactEvent("#link b")], true);
  expect(socket.leavingPage).not.toBeNull();
  eventAdded(socket, [reactEvent("#other")], true);
  expect(socket.leavingPage).toBeNull();
});

test("a link that a script clicks is not a control the user used", () => {
  use("#leave path");
  eventAdded(socket, [reactEvent("#leave")], true);
  use("#link", false);
  startHold(socket, () => false);
  eventAdded(socket, [reactEvent("#leave")], true);
  expect(socket.leavingPage).not.toBeNull();
});

test("a control that replaced its content is still the one that navigated", () => {
  leave();
  find("#leave").replaceChildren("Leaving");
  eventAdded(socket, [reactEvent("#leave")], true);
  expect(socket.leavingPage).not.toBeNull();
});

test("the hold ends after 10 s without connecting a page that has nothing to send", () => {
  leave();
  vi.advanceTimersByTime(10000);
  expect(socket.leavingPage).toBeNull();
  expect(socket.reconnect).not.toHaveBeenCalled();
});

test("another navigation starts the 10 s again and keeps what waits", () => {
  leave(true);
  vi.advanceTimersByTime(9000);
  leave();
  vi.advanceTimersByTime(9999);
  expect(socket.reconnect).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(socket.reconnect).toHaveBeenCalledTimes(1);
});

test("the 10 s start once a leave prompt is answered", () => {
  // An open prompt stops the timers of the page. Left open for longer than
  // they take, it closes on all of them being due.
  const due = [];
  vi.stubGlobal("setTimeout", (callback) => due.push(callback));
  leave(true);
  vi.unstubAllGlobals();
  for (const callback of due) callback();
  vi.advanceTimersByTime(9999);
  expect(socket.reconnect).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1);
  expect(socket.reconnect).toHaveBeenCalledTimes(1);
});

test("a hold that ended leaves no timer", () => {
  leave(true);
  endHold(socket);
  expect(vi.getTimerCount()).toBe(0);
});
