import { useEffect, useRef, useState } from "react";

type Choice = "all" | "essential";
type Mode = Choice | "pending" | "prompt";

declare global {
  interface Window {
    __reflexCookieConsent?: {
      readonly choiceEvent: string;
      readonly mode: Mode;
      readonly privacySignal: boolean;
      choose(choice: Choice): void;
    };
  }
}

export function CookieBanner() {
  const [mode, setMode] = useState<Mode>("pending");
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const consent = window.__reflexCookieConsent;
    if (!consent) return;
    const sync = () => setMode(consent.mode);
    const show = (event: MouseEvent) => {
      if (!(event.target instanceof Element)) return;
      const button = event.target.closest<HTMLElement>("[data-cookie-settings]");
      if (button) {
        opener.current = button;
        setOpen(true);
        panel.current?.focus();
      }
    };
    sync();
    window.addEventListener(consent.choiceEvent, sync);
    document.addEventListener("click", show);
    return () => {
      window.removeEventListener(consent.choiceEvent, sync);
      document.removeEventListener("click", show);
    };
  }, []);

  useEffect(() => {
    if (open) panel.current?.focus();
  }, [open]);

  function close() {
    setOpen(false);
    opener.current?.focus({ preventScroll: true });
    opener.current = null;
  }

  function choose(choice: Choice) {
    window.__reflexCookieConsent?.choose(choice);
    close();
  }

  if (!open && mode !== "prompt") return null;
  const locked = window.__reflexCookieConsent?.privacySignal;
  return (
    <section
      ref={panel}
      tabIndex={-1}
      aria-label="Cookie preferences"
      aria-describedby="cookie-description"
      className="cookie-panel"
      onKeyDown={event => { if (open && event.key === "Escape") close(); }}
    >
      {open && (
        <div>
          <strong>Cookie Preferences</strong>
          <button type="button" onClick={close}>Close</button>
        </div>
      )}
      <p id="cookie-description">
        {locked ? "Your browser’s privacy signal is active. Optional cookies are off."
          : open && mode !== "pending"
            ? "Optional cookies for analytics and advertising are " + (mode === "all" ? "on." : "off.")
            : "We use optional cookies for analytics and advertising."}{" "}
        <a href="https://build.reflex.dev/privacy-policy" target="_blank" rel="noopener noreferrer">
          Privacy policy
        </a>
      </p>
      {!locked && (
        <div>
          <button type="button" onClick={() => choose("essential")}>Reject all</button>
          <button type="button" onClick={() => choose("all")}>Accept all</button>
        </div>
      )}
    </section>
  );
}
