/**
 * `utils/state.js` imported as an app imports it, with its real dependencies.
 *
 * These cover the exports compiled code calls directly: python-semantics
 * operators, prop merging for slotted components, form and ref collection, and
 * the small pieces of the event pipeline that need no socket. The queue and
 * connection lifecycle are covered by the node suites driven from
 * `tests/units`, which predate this package.
 */
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { act, createElement, useLayoutEffect } from "react";
import { createRoot } from "react-dom/client";

import { app } from "$/utils/context-registry";
import {
  applyDelta,
  applyEvent,
  applyEventActions,
  encodeFormDataArgs,
  generateUUID,
  getBackendURL,
  getFormData,
  getRegisteredRef,
  getRefValue,
  getRefValues,
  getToken,
  hydrateClientStorage,
  isBackendDisabled,
  isNotNullOrUndefined,
  isStateful,
  isTrue,
  mergeRefs,
  mergeSlotProps,
  pyAnd,
  pyCapitalize,
  pyFlatMap,
  pyLstrip,
  pyMod,
  pyOr,
  pyRound,
  pyRstrip,
  pyStrAt,
  pyStrChars,
  pyStrip,
  pyStrLength,
  pyStrSlice,
  pyStrSplit,
  pyTitle,
  ReflexEvent,
  refs,
  spreadArraysOrObjects,
  useRegisteredRef,
} from "$/utils/state";

import { connectedSocket, realSocket } from "./fixtures/sockets";

const clearCookies = () => {
  for (const cookie of document.cookie.split("; ")) {
    const name = cookie.split("=")[0];
    if (name) {
      document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
    }
  }
};

beforeEach(() => {
  localStorage.clear();
  clearCookies();
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

test("a sibling can read a target ref in its first layout effect", async () => {
  const name = "ref_target";
  const handle = getRegisteredRef(name);
  const container = document.createElement("div");
  const root = createRoot(container);
  let observed;
  function Reader() {
    useLayoutEffect(() => {
      observed = handle.current;
    }, []);
    return null;
  }
  function Example() {
    const ref = useRegisteredRef(name);
    return createElement(
      "div",
      null,
      createElement("input", { ref }),
      createElement(Reader),
    );
  }
  try {
    expect(handle.current).toBeNull();
    await act(() => root.render(createElement(Example)));
    expect(observed).toBe(container.querySelector("input"));
    expect(getRegisteredRef(name)).toBe(handle);
    expect(() => {
      handle.current = null;
    }).toThrow(TypeError);
  } finally {
    await act(() => root.unmount());
    delete refs[name];
  }
  expect(handle.current).toBeNull();
});

describe("python truthiness", () => {
  test.each([
    [[], false],
    [[0], true],
    [{}, false],
    [{ a: undefined }, true],
    ["", false],
    ["0", true],
    [0, false],
    [1, true],
    [null, false],
    [undefined, false],
    [false, false],
  ])("isTrue(%j) is %s", (value, expected) => {
    expect(isTrue(value)).toBe(expected);
  });

  test("isNotNullOrUndefined keeps falsy values that are set", () => {
    expect([0, "", false, null, undefined].map(isNotNullOrUndefined)).toEqual([
      true,
      true,
      true,
      false,
      false,
    ]);
  });

  test("pyOr returns the first truthy operand without evaluating the second", () => {
    const rhs = vi.fn(() => "rhs");
    expect(pyOr([1], rhs)).toEqual([1]);
    expect(rhs).not.toHaveBeenCalled();
    expect(pyOr([], rhs)).toBe("rhs");
    expect(pyOr({}, () => 0)).toBe(0);
  });

  test("pyAnd returns the first falsy operand without evaluating the second", () => {
    const rhs = vi.fn(() => "rhs");
    const empty = [];
    expect(pyAnd(empty, rhs)).toBe(empty);
    expect(rhs).not.toHaveBeenCalled();
    expect(pyAnd("lhs", rhs)).toBe("rhs");
  });
});

describe("python number operations", () => {
  test.each([
    [-7, 3, 2],
    [7, -3, -2],
    [-7, -3, -1],
    [5.5, -2, -0.5],
    [-5, Infinity, Infinity],
  ])("pyMod(%d, %d) is %d, with the sign of the divisor", (a, b, expected) => {
    expect(pyMod(a, b)).toBe(expected);
  });

  test("pyMod gives a zero result the divisor's sign only for a float", () => {
    // Python's int `%` never returns -0; `toBe` tells 0 and -0 apart.
    expect(pyMod(36, -3)).toBe(0);
    expect(pyMod(-48, -16)).toBe(0);
    expect(pyMod(6, -3, true)).toBe(-0);
    expect(pyMod(-6, 3, true)).toBe(0);
  });

  test.each([
    [2.5, 0, 2],
    [3.5, 0, 4],
    [-2.5, 0, -2],
    [-3.5, 0, -4],
    [0.5, 0, 0],
    [0.125, 2, 0.12],
    [2.675, 2, 2.67],
    [125, -1, 120],
    [135, -1, 140],
    [-125, -1, -120],
    [1234, -2, 1200],
    [1234.5, -1, 1230],
    [1.45, 1, 1.4],
    [-0.04, 1, -0],
    [-0, -1, -0],
    [-0.5, 0, -0],
    [Number.MIN_VALUE, 323, 0],
    [Number.MIN_VALUE, 324, Number.MIN_VALUE],
    [1e308, -308, 1e308],
    [1.49e308, -308, 1e308],
    [1e308, -309, 0],
    [125, -1000000, 0],
    [-125, -1000000, -0],
  ])("pyRound(%d, %d) is %d, like Python's round", (x, ndigits, expected) => {
    expect(pyRound(x, ndigits)).toBe(expected);
  });

  test("pyRound reports overflow when the rounded value is out of range", () => {
    expect(() => pyRound(1.5e308, -308)).toThrow(RangeError);
    expect(() => pyRound(-1.5e308, -308)).toThrow(RangeError);
  });
});

describe("python string operations", () => {
  test("strip removes whitespace by default", () => {
    expect(pyStrip(" \t a b \n")).toBe("a b");
    expect(pyLstrip("  a  ")).toBe("a  ");
    expect(pyRstrip("  a  ")).toBe("  a");
  });

  test("strip uses Python's whitespace set, not JavaScript's", () => {
    expect(pyStrip("\u001c\u001d\u001e\u001f\u0085a\u0085\u001f")).toBe("a");
    expect(pyLstrip("\u0085a\u0085")).toBe("a\u0085");
    expect(pyRstrip("\u0085a\u0085")).toBe("\u0085a");
    expect(pyStrip("\ufeffa\ufeff")).toBe("\ufeffa\ufeff");
    // Every character for which Python's str.isspace() is true.
    const pythonWhitespace =
      "\t\n\v\f\r\u001c\u001d\u001e\u001f \u0085\u00a0\u1680" +
      "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a" +
      "\u2028\u2029\u202f\u205f\u3000";
    expect(pyStrip(`${pythonWhitespace}a${pythonWhitespace}`)).toBe("a");
    // Neither Python nor trim strips the zero width space or the Mongolian
    // vowel separator.
    expect(pyStrip("\u200ba\u180e")).toBe("\u200ba\u180e");
  });

  test("strip removes any of the given characters, from the ends only", () => {
    expect(pyStrip("abcba", "ab")).toBe("c");
    expect(pyLstrip("xxaxx", "x")).toBe("axx");
    expect(pyRstrip("xxaxx", "x")).toBe("xxa");
    expect(pyStrip("aaa", "a")).toBe("");
    expect(pyStrip("abc", "")).toBe("abc");
  });

  test("strip treats a character outside the BMP as one character", () => {
    expect(pyStrip("😀a😀", "😀")).toBe("a");
    // 😁 shares its high surrogate with 😀, and must not strip half of it.
    expect(pyRstrip("a😀", "😁")).toBe("a😀");
    expect(pyLstrip("😀a", "😁")).toBe("😀a");
  });

  test("length, index and slice count code points", () => {
    expect(pyStrLength("a😀b")).toBe(3);
    expect(pyStrAt("a😀b", 1)).toBe("😀");
    expect(pyStrAt("a😀b", -1)).toBe("b");
    expect(pyStrAt("abc", 5)).toBeUndefined();
    expect(pyStrSlice("a😀bc", 1, 3)).toBe("😀b");
    expect(pyStrSlice("a😀bc", -2)).toBe("bc");
    expect(pyStrSlice("abc", null, 2)).toBe("ab");
    expect(pyStrChars("a😀")).toEqual(["a", "😀"]);
    expect(pyStrChars("")).toEqual([]);
    expect(pyStrSplit("a😀b", "")).toEqual(["a", "😀", "b"]);
    expect(pyStrSplit("a b", " ")).toEqual(["a", "b"]);
  });

  test("title starts a word after any character that is not cased, like str.title", () => {
    expect(pyTitle("jean-luc picard")).toBe("Jean-Luc Picard");
    expect(pyTitle("hello\nworld\tagain")).toBe("Hello\nWorld\tAgain");
    expect(pyTitle("HELLO wORLD")).toBe("Hello World");
    expect(pyTitle("they're bill's")).toBe("They'Re Bill'S");
    expect(pyTitle("1st place")).toBe("1St Place");
    expect(pyTitle("")).toBe("");
  });

  test("title picks the sigma form from the whole string and counts code points", () => {
    // A capital sigma that ends a word lower-cases to the final form, as in str.title.
    expect(pyTitle("ΟΔΟΣ")).toBe("Οδος");
    // A case-ignorable character between it and the next letter keeps it medial.
    expect(pyTitle("ΟΣ'Α")).toBe("Οσ'Α");
    expect(pyTitle("ΟΣ\u0301Α")).toBe("Οσ\u0301Α");
    expect(pyTitle("ΑΣʰ'Β")).toBe("Ασʰ'Β");
    // A letter that is cased and case-ignorable doesn't count as the cased one before it.
    expect(pyTitle("ʰΣ")).toBe("ʰσ");
    expect(pyTitle("\u{1F600}abc")).toBe("\u{1F600}Abc");
    // Deseret letters are cased and outside the BMP.
    expect(pyTitle("\u{10428}\u{10428} x")).toBe("\u{10400}\u{10428} X");
  });

  test("title starts each word in its titlecase form, like str.title", () => {
    // Titlecase is not always uppercase: digraphs, ligatures and sharp s.
    expect(pyTitle("\u01c6emal \u01c9ubljana")).toBe(
      "\u01c5emal \u01c8ubljana",
    );
    expect(pyTitle("\ufb01sh \ufb02our")).toBe("Fish Flour");
    expect(pyTitle("\u00dfa \u00dfb")).toBe("Ssa Ssb");
    // Georgian letters keep their form; a Greek iota subscript becomes adscript.
    expect(pyTitle("\u10d0\u10d1 \u10d2")).toBe("\u10d0\u10d1 \u10d2");
    expect(pyTitle("\u1fb3\u03c3 \u1f80")).toBe("\u1fbc\u03c3 \u1f88");
  });

  test("capitalize title-cases the first character and lower-cases the rest, like str.capitalize", () => {
    expect(pyCapitalize("hello WORLD")).toBe("Hello world");
    expect(pyCapitalize("1st PLACE")).toBe("1st place");
    expect(pyCapitalize("")).toBe("");
    // Titlecase is not always uppercase: digraphs, ligatures and sharp s.
    expect(pyCapitalize("\u01c6emal")).toBe("\u01c5emal");
    expect(pyCapitalize("\u00dfa")).toBe("Ssa");
    expect(pyCapitalize("\ufb01x")).toBe("Fix");
    // Georgian letters keep their form; a Greek iota subscript becomes adscript.
    expect(pyCapitalize("\u10d0\u10d1")).toBe("\u10d0\u10d1");
    expect(pyCapitalize("\u1f80\u03b1")).toBe("\u1f88\u03b1");
    // The first character is a whole code point, even outside the BMP.
    expect(pyCapitalize("\u{10428}\u{10428}")).toBe("\u{10400}\u{10428}");
    // The rest starts after the first character's lower-cased form, which can be longer.
    expect(pyCapitalize("İSTANBUL")).toBe("İstanbul");
  });

  test("capitalize picks the sigma form from the whole string", () => {
    expect(pyCapitalize("\u0391\u03a3")).toBe("\u0391\u03c2");
    expect(pyCapitalize("\u03a3\u03a3")).toBe("\u03a3\u03c2");
    expect(pyCapitalize("\u039f\u0394\u039f\u03a3 \u0391")).toBe(
      "\u039f\u03b4\u03bf\u03c2 \u03b1",
    );
    expect(pyCapitalize("\u039f\u03a3'\u0391")).toBe("\u039f\u03c3'\u03b1");
  });

  test("pyFlatMap iterates each result the way python does", () => {
    expect(pyFlatMap([1, 2], (x) => [x, x * 10])).toEqual([1, 10, 2, 20]);
    expect(pyFlatMap(["a😀"], (x) => x)).toEqual(["a", "😀"]);
    expect(pyFlatMap([{ a: 1, b: 2 }], (x) => x)).toEqual(["a", "b"]);
    expect(pyFlatMap([], () => 1)).toEqual([]);
    expect(() => pyFlatMap([1], (x) => x)).toThrow(TypeError);
  });

  test("spreadArraysOrObjects concatenates arrays and merges objects", () => {
    expect(spreadArraysOrObjects([1], [2])).toEqual([1, 2]);
    expect(spreadArraysOrObjects({ a: 1, b: 1 }, { b: 2 })).toEqual({
      a: 1,
      b: 2,
    });
    expect(() => spreadArraysOrObjects(1, 2)).toThrow();
  });
});

describe("mergeRefs", () => {
  test("attaches the node to object and callback refs, and detaches on cleanup", () => {
    const object = { current: null };
    const callback = vi.fn();
    const node = {};
    const cleanup = mergeRefs(object, null, callback)(node);
    expect(object.current).toBe(node);
    expect(callback).toHaveBeenLastCalledWith(node);
    cleanup();
    expect(object.current).toBeNull();
    expect(callback).toHaveBeenLastCalledWith(null);
  });

  test("a callback ref with its own cleanup is not also called with null", () => {
    const ownCleanup = vi.fn();
    const callback = vi.fn(() => ownCleanup);
    mergeRefs(callback)({})();
    expect(ownCleanup).toHaveBeenCalledTimes(1);
    expect(callback).toHaveBeenCalledTimes(1);
  });
});

describe("mergeSlotProps", () => {
  test("returns the own props untouched when nothing is injected", () => {
    const own = { id: "a" };
    expect(mergeSlotProps({}, own)).toBe(own);
    expect(mergeSlotProps(undefined, own)).toBe(own);
  });

  test("own props win, and injected props fill what the own side lacks", () => {
    expect(
      mergeSlotProps(
        { id: "injected", role: "button", title: "injected" },
        { id: "own", title: undefined },
      ),
    ).toEqual({ id: "own", role: "button", title: "injected" });
  });

  test("event handlers compose, own first", () => {
    const calls = [];
    const merged = mergeSlotProps(
      { onClick: (e) => calls.push(["injected", e]) },
      { onClick: (e) => calls.push(["own", e]) },
    );
    merged.onClick("event");
    expect(calls).toEqual([
      ["own", "event"],
      ["injected", "event"],
    ]);
  });

  test("a composed handler keeps its identity while its inputs keep theirs", () => {
    const injected = { onClick: () => {} };
    const own = { onClick: () => {} };
    const first = mergeSlotProps(injected, own).onClick;
    expect(mergeSlotProps({ ...injected }, { ...own }).onClick).toBe(first);
    expect(mergeSlotProps({ onClick: () => {} }, { ...own }).onClick).not.toBe(
      first,
    );
  });

  test("class names concatenate and style merges deeply, own keys winning", () => {
    const merged = mergeSlotProps(
      { className: "injected", style: { color: "red", margin: 1 } },
      { className: "own", style: { color: "blue" } },
    );
    expect(merged.className).toBe("injected own");
    expect(merged.style).toEqual({ color: "blue", margin: 1 });
  });

  test("arrays and react elements are replaced, not merged", () => {
    const element = { $$typeof: Symbol.for("react.element"), props: {} };
    const merged = mergeSlotProps(
      { items: [1, 2], icon: { $$typeof: Symbol.for("react.element") } },
      { items: [3], icon: element },
    );
    expect(merged.items).toEqual([3]);
    expect(merged.icon).toBe(element);
  });

  test("refs compose into one that attaches both", () => {
    const injected = { current: null };
    const own = { current: null };
    const node = {};
    mergeSlotProps({ ref: injected }, { ref: own }).ref(node);
    expect(injected.current).toBe(node);
    expect(own.current).toBe(node);
  });

  test("an injected ref is routed to the prop that carries the dom ref", () => {
    const injected = { current: null };
    const own = { current: null };
    const node = {};

    const alone = mergeSlotProps({ ref: injected }, { id: "a" }, "inputRef");
    expect(alone).toEqual({ id: "a", inputRef: injected });

    const both = mergeSlotProps(
      { ref: injected },
      { inputRef: own },
      "inputRef",
    );
    expect("ref" in both).toBe(false);
    both.inputRef(node);
    expect(injected.current).toBe(node);
    expect(own.current).toBe(node);
  });
});

describe("refs", () => {
  test("getRefValue reads each kind of control", () => {
    expect(getRefValue(null)).toBeNull();
    expect(getRefValue({ current: null })).toBeNull();
    expect(getRefValue({ current: { type: "checkbox", checked: true } })).toBe(
      true,
    );
    expect(
      getRefValue({
        current: { className: "rt-SwitchRoot", ariaChecked: "false" },
      }),
    ).toBe(false);
    expect(getRefValue({ current: { value: "" } })).toBe("");
  });

  test("getRefValue reads a slider from its thumb and a radio group from its checked input", () => {
    const slider = document.createElement("div");
    slider.className = "rt-SliderRoot";
    slider.innerHTML = '<span class="rt-SliderThumb"></span>';
    slider.querySelector("span").ariaValueNow = "7";
    expect(getRefValue({ current: slider })).toBe("7");

    const group = document.createElement("div");
    group.innerHTML =
      '<input type="radio" name="r" value="a"><input type="radio" name="r" value="b" checked>';
    expect(getRefValue({ current: group })).toBe("b");
    expect(getRefValue({ current: document.createElement("div") })).toBeNull();
  });

  test("getRefValues reads a value, falling back to aria-valuenow", () => {
    const slider = document.createElement("div");
    slider.setAttribute("aria-valuenow", "3");
    expect(
      getRefValues([{ current: { value: "a" } }, { current: slider }, {}]),
    ).toEqual(["a", "3", null]);
    expect(getRefValues(undefined)).toBeUndefined();
  });

  test("ref events find a registered ref by its name and an element by its id", async () => {
    // An id built from a loop variable differs per row, so no ref is
    // registered under it: the event carries the id each row evaluates to.
    // Such an id never names a registered ref, even one spelled like it or
    // like a name every object inherits.
    document.body.innerHTML =
      '<input id="row-a"><input id="ref_named"><input id="toString"><input id="null">';
    const rowA = document.getElementById("row-a");
    const spelledNull = document.getElementById("null");
    const sameName = document.getElementById("ref_named");
    const inherited = document.getElementById("toString");
    const registered = document.createElement("input");
    refs.ref_named = { current: registered };
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      await applyEvent({
        name: "_set_value",
        payload: { ref: "ref_named", value: "by name" },
      });
      expect([registered.value, sameName.value]).toEqual(["by name", ""]);
      await applyEvent({
        name: "_set_value",
        payload: { id: "ref_named", value: "by id" },
      });
      await applyEvent({
        name: "_set_value",
        payload: { id: "toString", value: "inherited name" },
      });
      expect([
        registered.value,
        rowA.value,
        sameName.value,
        inherited.value,
      ]).toEqual(["by name", "", "by id", "inherited name"]);

      await applyEvent({ name: "_set_focus", payload: { id: "row-a" } });
      expect(document.activeElement).toBe(rowA);
      await applyEvent({ name: "_blur_focus", payload: { id: "row-a" } });
      expect(document.activeElement).toBe(document.body);

      await applyEvent({ name: "_set_focus", payload: { id: "row-c" } });
      await applyEvent({ name: "_blur_focus", payload: { ref: "ref_gone" } });
      // An id that evaluates to undefined (a missing key) or null (an unset
      // state var) finds nothing, not an element whose id is spelled "null".
      await applyEvent({ name: "_set_focus", payload: { id: undefined } });
      await applyEvent({
        name: "_set_value",
        payload: { id: undefined, value: "lost" },
      });
      await applyEvent({ name: "_set_focus", payload: { id: null } });
      await applyEvent({
        name: "_set_value",
        payload: { id: null, value: "lost" },
      });
      expect([document.activeElement, spelledNull.value]).toEqual([
        document.body,
        "",
      ]);
      expect(error.mock.calls).toEqual([
        ["No element found for row-c in _set_focus"],
        ["No element found for ref_gone in _blur_focus"],
        ["No element found for undefined in _set_focus"],
        ["No element found for undefined in _set_focus"],
      ]);
    } finally {
      error.mockRestore();
      delete refs.ref_named;
      document.body.innerHTML = "";
    }
  });
});

describe("form data", () => {
  const form = (html) => {
    const element = document.createElement("form");
    element.innerHTML = html;
    return element;
  };

  test("maps each field to its value", () => {
    expect(
      getFormData(form('<input name="a" value="1"><input name="b" value="2">')),
    ).toEqual({ a: "1", b: "2" });
  });

  test("a repeated name keeps every entry on the wire, in order", () => {
    const data = getFormData(
      form(
        '<input name="tag" value="x"><input name="other" value="o"><input name="tag" value="y">',
      ),
    );
    expect(data).toEqual({ tag: "y", other: "o" });
    const event = { name: "submit", payload: { form_data: data, flag: 1 } };
    const encoded = encodeFormDataArgs(event);
    expect(encoded).toEqual({
      name: "submit",
      payload: {
        form_data: {
          __reflex_form_data__: [
            ["tag", "x"],
            ["other", "o"],
            ["tag", "y"],
          ],
        },
        flag: 1,
      },
    });
    expect(event.payload.form_data).toBe(data);
  });

  test("an event without form data is passed through as is", () => {
    const event = { name: "click", payload: { a: { b: 1 } } };
    expect(encodeFormDataArgs(event)).toBe(event);
    const bare = { name: "click" };
    expect(encodeFormDataArgs(bare)).toBe(bare);
  });
});

describe("session", () => {
  test("generateUUID produces distinct version 4 uuids", () => {
    const ids = new Set(Array.from({ length: 200 }, generateUUID));
    expect(ids.size).toBe(200);
    // The digit after the third dash is the variant: 8, 9, a or b. Masking it
    // one bit too wide once let c-f through on about half the ids.
    for (const id of ids) {
      expect(id).toMatch(
        /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/,
      );
    }
  });

  test("getToken has no token until the server issues one", () => {
    // The backend binds the tab token to the browser session it issues.
    expect(getToken()).toBe("");
    expect(sessionStorage.getItem("token")).toBeNull();
  });

  test("isBackendDisabled reads the backend-enabled cookie", () => {
    expect(isBackendDisabled()).toBe(false);
    document.cookie = "other=1";
    document.cookie = "backend-enabled=true";
    expect(isBackendDisabled()).toBe(false);
    document.cookie = "backend-enabled=false";
    expect(isBackendDisabled()).toBe(true);
  });

  // `URL.hostname` gives an IPv6 address in brackets and in its shortest form,
  // so both spellings of the IPv6 wildcard arrive as "[::]".
  test.each([
    "http://0.0.0.0:8000/ping",
    "http://[::]:8000/ping",
    "http://[0:0:0:0:0:0:0:0]:8000/ping",
  ])("getBackendURL points the wildcard bind address in %s at the page's host", (url) => {
    expect(getBackendURL(url).href).toBe(
      `http://${window.location.hostname}:8000/ping`,
    );
  });

  test("getBackendURL leaves an IPv6 address that is not the wildcard alone", () => {
    expect(getBackendURL("http://[2001:db8::1]:8000/ping").hostname).toBe(
      "[2001:db8::1]",
    );
  });

  test("getBackendURL leaves a real backend host alone and defaults to ping", () => {
    expect(getBackendURL("https://api.example.com:8443/_upload").href).toBe(
      "https://api.example.com:8443/_upload",
    );
    expect(getBackendURL().pathname).toBe("/ping");
    expect(getBackendURL(null).pathname).toBe("/ping");
  });
});

describe("client storage", () => {
  test("hydrateClientStorage collects stored values under their state keys", () => {
    document.cookie = "named_cookie=cookie%20value";
    localStorage.setItem("state.local", "local value");
    sessionStorage.setItem("named_session", "session value");
    expect(
      hydrateClientStorage({
        cookies: {
          "state.cookie": { name: "named_cookie" },
          "state.unset_cookie": {},
        },
        local_storage: { "state.local": {}, "state.unset_local": {} },
        session_storage: {
          "state.session": { name: "named_session" },
          "state.unset_session": {},
        },
      }),
    ).toEqual({
      "state.cookie": "cookie value",
      "state.local": "local value",
      "state.session": "session value",
    });
  });

  test("hydrateClientStorage sends nothing for an app without client storage", () => {
    expect(hydrateClientStorage({})).toEqual({});
  });

  test("hydrateClientStorage sends no stored values when the browser denies storage", () => {
    // What Chromium does for a cross-site iframe with third-party cookies blocked.
    const denied = ["localStorage", "sessionStorage"].map((name) =>
      vi.spyOn(window, name, "get").mockImplementation(() => {
        throw new DOMException(
          "Access is denied for this document.",
          "SecurityError",
        );
      }),
    );
    try {
      expect(
        hydrateClientStorage({
          local_storage: { "state.local": {} },
          session_storage: { "state.session": {} },
        }),
      ).toEqual({});
      for (const spy of denied) expect(spy).toHaveBeenCalled();
    } finally {
      for (const spy of denied) spy.mockRestore();
    }
  });
});

describe("applyDelta", () => {
  test("a delta that changes nothing returns the same state", () => {
    const state = { substate: { count: 1, items: [1, { a: 1 }] } };
    expect(applyDelta(state, {})).toBe(state);
    expect(
      applyDelta(state, { substate: { count: 1, items: [1, { a: 1 }] } }),
    ).toBe(state);
  });

  test("unchanged values keep their identity beside the ones that changed", () => {
    const items = [1, { a: 1 }];
    const other = { value: "kept" };
    const state = { substate: { count: 1, items }, other };
    const next = applyDelta(state, {
      substate: { count: 2, items: [1, { a: 1 }] },
    });
    expect(next).not.toBe(state);
    expect(next.substate).toEqual({ count: 2, items });
    expect(next.substate.items).toBe(items);
    expect(next.other).toBe(other);
    expect(state.substate.count).toBe(1);
  });

  test("a substate the state has not seen is added", () => {
    expect(applyDelta({ a: { x: 1 } }, { b: { y: 2 } })).toEqual({
      a: { x: 1 },
      b: { y: 2 },
    });
  });
});

describe("events", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("ReflexEvent leaves out what is empty", () => {
    expect(ReflexEvent("state.handler")).toEqual({ name: "state.handler" });
    expect(ReflexEvent("state.handler", {}, {}, null)).toEqual({
      name: "state.handler",
    });
    expect(
      ReflexEvent("state.handler", { a: 1 }, { debounce: 5 }, "uploadFiles"),
    ).toEqual({
      name: "state.handler",
      payload: { a: 1 },
      event_actions: { debounce: 5 },
      handler: "uploadFiles",
    });
  });

  test("nothing is stateful while the queue is empty", () => {
    expect(isStateful()).toBe(false);
  });

  test("applyEventActions calls the target with the args and returns its result", () => {
    const target = vi.fn((a, b) => a + b);
    expect(applyEventActions(target, {}, [1, 2])).toBe(3);
    expect(applyEventActions(target, undefined, 1)).toBeNaN();
    expect(target).toHaveBeenLastCalledWith(1);
  });

  test("preventDefault and stopPropagation act on the dom event among the args", () => {
    const domEvent = { preventDefault: vi.fn(), stopPropagation: vi.fn() };
    const target = vi.fn();
    applyEventActions(target, { preventDefault: true }, ["value", domEvent]);
    expect(domEvent.preventDefault).toHaveBeenCalledTimes(1);
    expect(domEvent.stopPropagation).not.toHaveBeenCalled();
    applyEventActions(target, { stopPropagation: true }, [domEvent]);
    expect(domEvent.stopPropagation).toHaveBeenCalledTimes(1);
    expect(target).toHaveBeenCalledTimes(2);
  });

  test("a temporal event is dropped while its handler says the backend is away", () => {
    const target = vi.fn();
    applyEventActions(target, { temporal: true }, [], null, () => false);
    expect(target).not.toHaveBeenCalled();
    applyEventActions(target, { temporal: true }, [], null, () => true);
    applyEventActions(target, {}, [], null, () => false);
    expect(target).toHaveBeenCalledTimes(2);
  });

  test("throttle drops calls inside the window, keyed by the action key", () => {
    const target = vi.fn();
    const actions = { throttle: 100 };
    applyEventActions(target, actions, [], "throttled-a");
    applyEventActions(target, actions, [], "throttled-a");
    applyEventActions(target, actions, [], "throttled-b");
    expect(target).toHaveBeenCalledTimes(2);
    vi.advanceTimersByTime(100);
    applyEventActions(target, actions, [], "throttled-a");
    expect(target).toHaveBeenCalledTimes(3);
  });

  test("debounce runs the last call with its own args once the delay passes", () => {
    const target = vi.fn();
    const actions = { debounce: 100 };
    // Every call in the window shares the result of the call that fires.
    const first = applyEventActions(target, actions, ["first"], "debounced");
    expect(first.settled).toBe(false);
    vi.advanceTimersByTime(50);
    expect(applyEventActions(target, actions, ["second"], "debounced")).toBe(
      first,
    );
    vi.advanceTimersByTime(99);
    expect(target).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(target.mock.calls).toEqual([["second"]]);
    // The target dispatched nothing to wait for, so the shared result is done.
    expect(first.settled).toBe(true);
  });

  test("_download saves a data: url through a blob: url only when it has a comma before the fragment", async () => {
    const clicked = [];
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function () {
        clicked.push([this.href, this.download]);
      });
    const createObjectURL = URL.createObjectURL;
    URL.createObjectURL = () => "blob:test";
    try {
      for (const url of ["data:text/plain#a,b", "data:text/plain,ok#a,b"]) {
        await applyEvent(
          { name: "_download", payload: { url, filename: "" } },
          null,
          null,
          null,
        );
      }
    } finally {
      click.mockRestore();
      URL.createObjectURL = createObjectURL;
    }
    expect(clicked).toEqual([
      ["data:text/plain#a,b", ""],
      ["blob:test", "download"],
    ]);
  });

  test("_download decodes a data: url without a media type as text/plain", async () => {
    const blobs = [];
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
    const createObjectURL = URL.createObjectURL;
    URL.createObjectURL = (blob) => {
      blobs.push(blob);
      return "blob:test";
    };
    try {
      for (const url of [
        "data:,hello",
        "data:;base64,aGVsbG8=",
        "data:;charset=utf-8,h%C3%A9",
        "data:text/csv;base64,YSxi",
      ]) {
        await applyEvent(
          { name: "_download", payload: { url, filename: "" } },
          null,
          null,
          null,
        );
      }
    } finally {
      click.mockRestore();
      URL.createObjectURL = createObjectURL;
    }
    // jsdom's Blob has no text(), so read it through a FileReader, which
    // needs real timers to fire its load event.
    vi.useRealTimers();
    const readText = (blob) =>
      new Promise((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.readAsText(blob);
      });
    const decoded = await Promise.all(
      blobs.map(async (blob) => [blob.type, await readText(blob)]),
    );
    expect(decoded).toEqual([
      ["text/plain;charset=us-ascii", "hello"],
      ["text/plain;charset=us-ascii", "hello"],
      ["text/plain;charset=utf-8", "hé"],
      ["text/csv", "a,b"],
    ]);
  });
});

describe("events too large for the backend", () => {
  const MESSAGE_TOO_LARGE = (size, max, unit) =>
    `The event state.handler is too large to send (${size} of the ${max} ${unit} the backend accepts in one message). Send less data, upload files with rx.upload, or raise REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE on the backend.`;
  // An event with router data already set, so its message is the same on
  // every run.
  const event = (value) => ({
    name: "state.handler",
    payload: { value },
    router_data: { pathname: "/" },
  });
  // The text frame the event's message is sent in, with its Engine.IO type.
  const textFrame = (socket, value) => {
    const [text] = socket.io.encoder.encode({
      type: 2,
      nsp: socket.nsp,
      data: ["event", event(value)],
    });
    return `4${text}`;
  };
  const base64Length = (size) => 4 * Math.ceil(size / 3);
  let onerror;
  let alert;
  beforeEach(() => {
    onerror = window.onerror = vi.fn();
    alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    refs.__toast = { error: vi.fn() };
    app.isDevMode = true;
    vi.spyOn(console, "error").mockImplementation(() => {});
  });
  afterEach(() => {
    window.onerror = null;
    delete refs.__toast;
    delete app.isDevMode;
    vi.restoreAllMocks();
  });

  // Sends the event over the real socket and returns the frames the backend
  // received (one, or two with a binary attachment), or the error the send
  // rejected with.
  const send = async (transport, maxPayload, value) => {
    const { socket, received } = await realSocket(transport, maxPayload);
    try {
      await applyEvent(event(value), socket, null, null);
      if (onerror.mock.calls.length) {
        expect(received).toEqual([]);
        return { error: onerror.mock.lastCall[4] };
      }
      const frames = typeof value === "string" ? 1 : 2;
      await vi.waitFor(() => expect(received.length).toBe(frames));
      return { received: [...received] };
    } finally {
      socket.disconnect();
    }
  };

  test.each([
    ["websocket", "characters"],
    ["polling", "bytes"],
  ])("over %s, sends an event of text at the limit and rejects one a unit over it (%s)", async (transport, unit) => {
    const frame = textFrame(connectedSocket(), "x".repeat(100));
    const max = frame.length;
    expect(await send(transport, max, "x".repeat(100))).toEqual({
      received: [frame],
    });
    const { error } = await send(transport, max, "x".repeat(101));
    expect(error).toBeInstanceOf(RangeError);
    expect(error.message).toBe(MESSAGE_TOO_LARGE(max + 1, max, unit));
  });

  test("over websocket, measures each binary attachment as its own frame", async () => {
    // A form's file input sends its File as a binary attachment.
    const text = textFrame(connectedSocket(), new Uint8Array(1)).length;
    const max = text + 10;
    const { received } = await send("websocket", max, new Uint8Array(max));
    expect(received.map((frame) => frame.byteLength ?? frame.length)).toEqual([
      text,
      max,
    ]);
    const { error } = await send("websocket", max, new Uint8Array(max + 1));
    expect(error.message).toBe(MESSAGE_TOO_LARGE(max + 1, max, "bytes"));
  });

  test("over polling, measures the request body carrying the message and its base64 attachments", async () => {
    const text = textFrame(connectedSocket(), new Uint8Array(1)).length;
    // The separator, the marker and the base64 of 30 bytes follow the text.
    const max = text + 2 + base64Length(30);
    const { received } = await send("polling", max, new Uint8Array(30));
    expect(received.join("\x1e").length).toBe(max);
    const { error } = await send("polling", max, new Uint8Array(31));
    expect(error.message).toBe(
      MESSAGE_TOO_LARGE(text + 2 + base64Length(31), max, "bytes"),
    );
  });

  // Sends the event over a real websocket that takes 10 characters a frame,
  // and returns the error the send rejected with.
  const sendTooLarge = async (sent = event("too long")) => {
    const { socket, received } = await realSocket("websocket", 10);
    try {
      await applyEvent(sent, socket, null, null);
      expect(received).toEqual([]);
      return onerror.mock.lastCall?.[4];
    } finally {
      socket.disconnect();
    }
  };

  test("an event is encoded once, by the send that measures it", async () => {
    const { socket, received } = await realSocket("websocket", 1_000_000);
    try {
      const encode = vi.spyOn(socket.io.encoder, "encode");
      await applyEvent(event("x"), socket, null, null);
      expect(encode).toHaveBeenCalledTimes(1);
      await vi.waitFor(() => expect(received).toHaveLength(1));
    } finally {
      socket.disconnect();
    }
  });

  test("a rejected event is logged, shown, reported to the backend and traced as rejected", async () => {
    const otel = {
      onEventSend: vi.fn(),
      onEventRejected: vi.fn(),
    };
    window.__reflex_otel = otel;
    let error;
    try {
      error = await sendTooLarge();
    } finally {
      delete window.__reflex_otel;
    }
    expect(error).toBeInstanceOf(RangeError);
    expect(error.message).toBe(
      MESSAGE_TOO_LARGE(
        textFrame(connectedSocket(), "too long").length,
        10,
        "characters",
      ),
    );
    expect(console.error.mock.calls).toEqual([[error.message]]);
    expect(refs.__toast.error.mock.calls).toEqual([
      [
        "The data is too large to send.",
        {
          description: error.message,
          position: "top-center",
          id: "event_too_large",
        },
      ],
    ]);
    expect(alert).not.toHaveBeenCalled();
    expect(onerror.mock.calls).toEqual([
      [error.message, null, null, null, error],
    ]);
    // The span opened for the send learns, in the same task, that it failed.
    const [[sent]] = otel.onEventSend.mock.calls;
    expect(otel.onEventRejected.mock.calls).toEqual([[sent, error]]);
  });

  test("a frontend exception report too large to send is not reported again", async () => {
    app.exception_state_name = "state.exception";
    try {
      await sendTooLarge({
        name: "state.exception.handle_frontend_exception",
        payload: { info: "too long" },
        router_data: { pathname: "/" },
      });
    } finally {
      delete app.exception_state_name;
    }
    expect(console.error).toHaveBeenCalledTimes(1);
    expect(refs.__toast.error).toHaveBeenCalledTimes(1);
    expect(onerror).not.toHaveBeenCalled();
  });

  test("in production the toast leaves the backend setting out, and without a toast provider an alert shows it", async () => {
    app.isDevMode = false;
    delete refs.__toast;
    expect(await sendTooLarge()).toBeInstanceOf(RangeError);
    expect(alert.mock.calls).toEqual([
      [
        "The data is too large to send. Send less data at once, or contact the website administrator.",
      ],
    ]);
  });
});

// Urls with a scheme that `new URL()` rejects even against a base, which
// a scheme check reading the parsed url cannot see.
const INVALID_URLS = [
  "javascript://a b/%0aglobalThis.pwned=1",
  "javascript://x:99999999/%0aglobalThis.pwned=1",
  "javascript://[/%0aglobalThis.pwned=1",
  "http://a b/",
];

describe("_redirect", () => {
  let assign;
  let open;
  let navigate;
  let errors;

  // jsdom's location.assign is unforgeable, so swap the whole location.
  const location = Object.getOwnPropertyDescriptor(window, "location");

  beforeEach(() => {
    assign = vi.fn();
    const { host, href, origin, pathname } = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { host, href, origin, pathname, assign },
    });
    open = vi.spyOn(window, "open").mockImplementation(() => null);
    errors = vi.spyOn(console, "error").mockImplementation(() => {});
    navigate = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(window, "location", location);
  });

  const redirect = (payload) =>
    applyEvent({ name: "_redirect", payload }, null, navigate, {});

  test.each([
    ["javascript:alert(document.domain)", "javascript:"],
    ["JAVASCRIPT:alert(1)", "javascript:"],
    ["  java\tscript:alert(1)", "javascript:"],
    ["\u0000javascript:alert(1)", "javascript:"],
    ["vbscript:msgbox(1)", "vbscript:"],
    ["data:text/html,<script>alert(1)</script>", "data:"],
  ])("blocks %j in the same tab and in a new one", async (path, scheme) => {
    await redirect({ path, external: false, replace: false });
    await redirect({ path, external: false, replace: true });
    await redirect({ path, external: true, popup: false });
    await redirect({ path, external: true, popup: true });
    expect(assign).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
    expect(navigate).not.toHaveBeenCalled();
    expect(errors.mock.calls).toEqual(
      Array(4).fill([`Blocked _redirect with a ${scheme} url.`]),
    );
  });

  test("refuses a url that does not parse, so none reaches a sink", async () => {
    for (const path of INVALID_URLS) {
      await redirect({ path, external: false, replace: false });
      await redirect({ path, external: true, popup: false });
    }
    expect(assign).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
    expect(navigate).not.toHaveBeenCalled();
    expect(errors.mock.calls).toEqual(
      Array(INVALID_URLS.length * 2).fill([
        "Blocked _redirect with an invalid url.",
      ]),
    );
  });

  test("follows web, mail and app urls and relative paths", async () => {
    const here = window.location.origin;
    for (const path of [
      "https://reflex.dev/docs",
      "http://reflex.dev",
      "mailto:team@example.com",
      "tel:+15555550100",
      "slack://open",
      `${here}/same/origin?q=1#top`,
      "/dashboard",
      "settings",
    ]) {
      await redirect({ path, external: false, replace: false });
      await redirect({ path, external: true, popup: false });
    }
    await redirect({ path: "/replaced", external: false, replace: true });
    expect(assign.mock.calls).toEqual([
      ["https://reflex.dev/docs"],
      ["http://reflex.dev"],
      ["mailto:team@example.com"],
      ["tel:+15555550100"],
      ["slack://open"],
    ]);
    expect(navigate.mock.calls).toEqual([
      ["/same/origin?q=1#top"],
      ["/dashboard"],
      ["settings"],
      ["/replaced", { replace: true }],
    ]);
    expect(open.mock.calls.map(([url]) => url)).toEqual([
      "https://reflex.dev/docs",
      "http://reflex.dev",
      "mailto:team@example.com",
      "tel:+15555550100",
      "slack://open",
      `${here}/same/origin?q=1#top`,
      "/dashboard",
      "settings",
    ]);
    expect(errors).not.toHaveBeenCalled();
  });

  test.each([
    "//reflex.dev/docs",
    `${window.location.protocol === "https:" ? "http:" : "https:"}//${window.location.host}/docs`,
  ])("disconnects on cross-origin navigation to %s", async (path) => {
    const socket = { connected: true, disconnect: vi.fn() };
    await applyEvent(
      { name: "_redirect", payload: { path } },
      socket,
      navigate,
      {},
    );
    expect(assign.mock.calls).toEqual([[path]]);
    expect(navigate).not.toHaveBeenCalled();
    expect(socket.disconnect).toHaveBeenCalledTimes(1);
  });

  test("disconnects the socket only when it navigates the page to another site", async () => {
    vi.spyOn(console, "log").mockImplementation(() => {});
    const socket = { connected: true, disconnect: vi.fn() };
    const redirectOver = (path, external = false) =>
      applyEvent(
        { name: "_redirect", payload: { path, external } },
        socket,
        navigate,
        {},
      );
    for (const path of [
      "mailto:team@example.com",
      "slack://open",
      `${window.location.origin}/same/origin`,
      `//${window.location.host}/same/host?q=1#top`,
      `blob:${window.location.origin}/data`,
      "/dashboard",
    ]) {
      await redirectOver(path);
    }
    expect(navigate.mock.calls).toEqual([
      ["/same/origin"],
      ["/same/host?q=1#top"],
      ["/dashboard"],
    ]);
    await redirectOver("https://reflex.dev", true);
    expect(socket.disconnect).not.toHaveBeenCalled();
    expect(socket.leavingPage).toBeUndefined();

    await redirectOver("http://reflex.dev");
    await redirectOver("https://reflex.dev/docs");
    expect(assign.mock.calls.slice(-2)).toEqual([
      ["http://reflex.dev"],
      ["https://reflex.dev/docs"],
    ]);
    expect(socket.disconnect).toHaveBeenCalledTimes(2);
    expect(socket.leavingPage.signal.aborted).toBe(false);
    socket.leavingPage.abort();
  });
});

describe("_download urls", () => {
  let clicked;
  let errors;

  beforeEach(() => {
    clicked = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(
      function () {
        clicked.push(this.href);
      },
    );
    errors = vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
    delete globalThis.pwned;
  });

  const download = (url) =>
    applyEvent(
      { name: "_download", payload: { url, filename: "f" } },
      null,
      null,
      null,
    );

  test("downloads the url a backend handler sent, evaluating none", async () => {
    // The backend resolves `rx.get_upload_url` before sending; source text it
    // could not resolve is refused, never run as code nor clicked.
    for (const url of [
      "https://app.example.com/api/_upload/a.txt?v=2",
      '(getBackendURL(env.UPLOAD)+"/a")+(globalThis.pwned=1)+("")',
      '(getBackendURL(env.UPLOAD)+"/"+reflex___state____state.file_name)',
    ]) {
      await download(url);
    }
    expect(globalThis.pwned).toBeUndefined();
    expect(clicked).toEqual(["https://app.example.com/api/_upload/a.txt?v=2"]);
    expect(errors.mock.calls).toEqual(
      Array(2).fill([
        "Blocked _download of an upload url the backend could not resolve.",
      ]),
    );
  });

  test("refuses a url that does not parse, so none is clicked", async () => {
    for (const url of INVALID_URLS) {
      await download(url);
    }
    expect(clicked).toEqual([]);
    expect(errors.mock.calls).toEqual(
      Array(INVALID_URLS.length).fill([
        "Blocked _download with an invalid url.",
      ]),
    );
  });

  test("blocks script urls and keeps web, data and relative ones", async () => {
    for (const url of [
      "javascript:globalThis.pwned=1",
      "JAVASCRIPT:globalThis.pwned=1",
      " java\tscript:globalThis.pwned=1",
      "vbscript:msgbox(1)",
      "https://reflex.dev/file.pdf",
      "/assets/guide.pdf",
      "data:text/plain;base64",
    ]) {
      await download(url);
    }
    expect(globalThis.pwned).toBeUndefined();
    expect(clicked).toEqual([
      "https://reflex.dev/file.pdf",
      new URL("/assets/guide.pdf", document.baseURI).href,
      "data:text/plain;base64",
    ]);
    expect(errors.mock.calls).toEqual([
      ["Blocked _download with a javascript: url."],
      ["Blocked _download with a javascript: url."],
      ["Blocked _download with a javascript: url."],
      ["Blocked _download with a vbscript: url."],
    ]);
  });
});
