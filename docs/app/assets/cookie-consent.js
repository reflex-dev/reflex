// Runs before optional scripts. Only an explicit choice is shared across apps.
(() => {
  if (window.__reflexCookieConsent) return;
  const traceUrl = "/cdn-cgi/trace";
  const key = "reflex:cookie-consent:v1";
  const choiceEvent = "reflex:cookie-choice";
  const fallback = "reflex_marketing_opt_out";
  const signal = () => navigator.globalPrivacyControl === true || navigator.doNotTrack === "1";
  const regionsRequiringConsent = new Set([
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR",
    "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK",
    "AX", "GF", "GP", "MF", "MQ", "RE", "YT", // EU territories reported separately by Cloudflare
    "SI", "ES", "SE", "IS", "LI", "NO", "GB",
  ]);
  // Reuse the initial result for this document, including a back/forward
  // cache restore. A failed retry must never replace a known opt-in region.
  let regionalLookup;
  let mode = "pending";
  let revision = 0;
  let regionalAcceptance = false;
  let start;
  const accepted = new Promise(resolve => { start = resolve; });

  function read(ignoreHistory = false) {
    try {
      if ((!ignoreHistory && history.state?.[key] === "essential") ||
          document.cookie.split(";").some(pair => pair.trim() === fallback + "=1")) return "essential";
      const choice = localStorage.getItem(key);
      if (choice === "all" || choice === "essential") return choice;
      return choice == null ? null : "prompt";
    } catch {
      return "essential";
    }
  }

  function rememberInHistory(choice) {
    try {
      const state = { ...history.state };
      if (choice) state[key] = choice;
      else delete state[key];
      history.replaceState(state, "");
    } catch { /* Continue even if history is unavailable. */ }
  }

  function save(choice) {
    try {
      localStorage.setItem(key, choice);
      if (history.state?.[key]) rememberInHistory(null);
      document.cookie = fallback + "=; Path=/; Secure; Max-Age=0";
    } catch {
      if (choice === "essential") {
        // Keep the rejection for one year when local storage is full.
        try { document.cookie = fallback + "=1; Secure; Path=/; SameSite=Lax; Max-Age=31536000"; } catch {}
        if (read() !== "essential") rememberInHistory(choice);
        try { localStorage.removeItem(key); } catch {}
        try { channel?.postMessage(choice); } catch { /* Always finish local withdrawal. */ }
      }
    }
  }

  function clearIdentifiers() {
    try {
      for (const name of Object.keys(localStorage)) {
        if (/^ph_phc_[\w-]+_posthog$/.test(name)) localStorage.removeItem(name);
      }
    } catch {}
    try {
      for (const pair of document.cookie.split(";")) {
        const name = pair.split("=")[0].trim();
        if (!/^(_ga(_\w+)?|_gid|_gcl_au|_fb[cp]|ph_phc_[\w-]+_posthog)$/.test(name)) continue;
        const expiry = name + "=; Path=/; Max-Age=0";
        document.cookie = expiry;
        if (location.hostname === "reflex.dev") document.cookie = expiry + "; Domain=reflex.dev";
      }
    } catch {}
  }

  function apply(next, regional = false) {
    regionalAcceptance = regional && next === "all";
    const unload = mode === "all" && next !== "all";
    mode = next;
    if (mode === "all") start();
    if (mode === "essential") clearIdentifiers();
    window.dispatchEvent(new Event(choiceEvent));
    if (unload) location.reload();
  }

  async function region() {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 2500); // 2.5 seconds.
    try {
      const response = await fetch(traceUrl, {
        credentials: "omit", referrerPolicy: "no-referrer", redirect: "error",
        cache: "no-store", signal: controller.signal,
      });
      if (response.ok && response.headers.get("content-type")?.startsWith("text/plain")) {
        const code = (await response.text()).match(/^loc=([A-Z]{2})$/m)?.[1];
        if (regionsRequiringConsent.has(code)) return "prompt";
      }
    } catch {
      // Failed or inconclusive lookups use the opt-out default.
    } finally {
      clearTimeout(timeout);
    }
    return "all";
  }

  async function sync() {
    const request = ++revision;
    const saved = read();
    if (signal()) {
      // Do not revive an earlier opt-in after the browser signal is turned off.
      if (saved === "all") save("essential");
      apply("essential");
    } else if (saved) {
      apply(saved);
    } else if (mode === "all") {
      // A regional default has no stored key to lose on a cache restore.
      if (!regionalAcceptance) apply("pending");
    } else {
      const result = await (regionalLookup ??= region());
      if (request !== revision) return;
      const current = signal() ? "essential" : read();
      apply(current ?? result, current === null);
    }
  }

  window.__reflexCookieConsent = {
    choiceEvent,
    get mode() { return mode; },
    get privacySignal() { return signal(); },
    whenAccepted(callback) {
      accepted.then(() => {
        if (mode === "all" && !signal()) callback();
      });
    },
    choose(choice) {
      if (choice !== "essential" && (choice !== "all" || signal())) return;
      revision++;
      save(choice);
      apply(choice === "all" && read() !== "all" ? "essential" : choice);
    },
  };
  window.addEventListener("storage", event => {
    if (event.key !== key && event.key !== null) return;
    // A previous acceptance can survive a failed write. Only retire this
    // tab's history fallback on a new acceptance still present in storage.
    if (event.key === key && event.newValue === "all" &&
        history.state?.[key] === "essential" && read(true) === "all") {
      rememberInHistory(null);
    }
    sync();
  });
  // A fallback cookie does not emit a storage event. Notify active tabs even
  // if the consent key never existed. Only withdrawal can travel this way.
  let channel;
  function listenForWithdrawal() {
    try {
      channel = new window.BroadcastChannel(key);
      channel.onmessage = ({ data }) => {
        if (data !== "essential") return;
        // The sender removes the old choice before broadcasting. An acceptance
        // now in shared storage supersedes the queued withdrawal. Only use
        // history when neither a cookie nor a saved decision is available.
        if (read() === null) rememberInHistory("essential");
        sync();
      };
    } catch { /* Storage events and focus checks still work without a channel. */ }
  }
  listenForWithdrawal();
  window.addEventListener("pagehide", () => {
    channel?.close();
    channel = null;
  });
  window.addEventListener("pageshow", event => {
    if (!event.persisted) return;
    if (!channel) listenForWithdrawal();
    sync();
  });
  window.addEventListener("focus", () => {
    if (mode === "essential") return;
    if (signal() || read() === "essential") sync();
  });
  sync();
})();
