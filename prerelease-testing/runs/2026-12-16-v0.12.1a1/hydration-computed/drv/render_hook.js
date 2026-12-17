// Minimal React DevTools hook: count, per host element id, how many commits re-rendered the
// nearest enclosing function component (update renders only, not mounts).
(() => {
  const renders = {};
  window.__renders = renders;
  window.__commits = 0;
  let seen = new WeakSet();
  const PerformedWork = 1;
  const isFn = (f) => f.tag === 0 || f.tag === 11 || f.tag === 14 || f.tag === 15;
  function hostIds(fiber, out) {
    let c = fiber.child;
    while (c) {
      if (typeof c.type === "string") {
        if (c.memoizedProps && c.memoizedProps.id) out.push(c.memoizedProps.id);
        hostIds(c, out);
      } else if (!isFn(c)) {
        hostIds(c, out);
      }
      c = c.sibling;
    }
  }
  function walk(f, next) {
    while (f) {
      next.add(f);
      if (isFn(f) && f.alternate && !seen.has(f) && (f.flags & PerformedWork)) {
        const ids = [];
        hostIds(f, ids);
        for (const id of ids) renders[id] = (renders[id] || 0) + 1;
      }
      walk(f.child, next);
      f = f.sibling;
    }
  }
  window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
    supportsFiber: true,
    renderers: new Map(),
    inject(r) { this.renderers.set(1, r); return 1; },
    onCommitFiberRoot(_id, root) {
      window.__commits++;
      const next = new WeakSet();
      walk(root.current, next);
      seen = next;
    },
    onCommitFiberUnmount() {},
    onPostCommitFiberRoot() {},
    onScheduleFiberRoot() {},
    checkDCE() {},
    isDisabled: false,
  };
})();
