/**
 * `utils/refs.js`: the callback refs that attach one element to the refs of
 * the several components it renders for.
 */
import { describe, expect, test, vi } from "vitest";
import { joinRefs, mergeRefs } from "$/utils/refs";
import { mergeRefs as stateMergeRefs } from "$/utils/state";

describe("joinRefs", () => {
  test("attaches the node to both refs, and detaches it from both on cleanup", () => {
    const first = { current: null };
    const second = vi.fn();
    const node = {};
    const cleanup = joinRefs(first, second)(node);
    expect(first.current).toBe(node);
    expect(second).toHaveBeenLastCalledWith(node);
    cleanup();
    expect(first.current).toBeNull();
    expect(second).toHaveBeenLastCalledWith(null);
  });

  test("is the same callback ref for as long as the refs are the same", () => {
    const first = { current: null };
    const second = { current: null };
    expect(joinRefs(first, second)).toBe(joinRefs(first, second));
    expect(joinRefs(first, second)).not.toBe(joinRefs(second, first));
    expect(joinRefs(first, second)).not.toBe(
      joinRefs(first, { current: null }),
    );
  });

  test.each([
    null,
    undefined,
  ])("is the one ref there is when the other is %s", (absent) => {
    const ref = { current: null };
    expect(joinRefs(ref, absent)).toBe(ref);
    expect(joinRefs(absent, ref)).toBe(ref);
    expect(joinRefs(absent, absent)).toBe(absent);
  });
});

test("utils/state.js re-exports the mergeRefs of utils/refs.js", () => {
  expect(stateMergeRefs).toBe(mergeRefs);
});
