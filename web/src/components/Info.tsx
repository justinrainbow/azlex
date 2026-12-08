// A note kept out of a list until it is wanted. Hover or focus shows it, and CSS keeps it open while the pointer is
// on the button or the note, with a short grace period for slipping off and back (styles.css .info). A click pins
// it; Escape or a click elsewhere closes it. It is position: fixed, so a table that scrolls sideways does not clip it.
import { useCallback, useEffect, useId, useRef, useState } from "react";

export function Info({ text, label = "Note" }: { text: React.ReactNode; label?: string }) {
  const [pinned, setPinned] = useState(false);
  // Escape hides a note shown by hover or focus too, until the pointer or focus leaves it (WCAG 1.4.13, Dismissible)
  const [hushed, setHushed] = useState(false);
  const [active, setActive] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; above: boolean } | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const wrap = useRef<HTMLSpanElement>(null);
  const id = useId();

  // place the note under the button (above it near the bottom of the window), kept inside the window's width
  const place = useCallback(() => {
    if (!btn.current) return;
    const r = btn.current.getBoundingClientRect();
    const width = Math.min(352, window.innerWidth - 32);
    const left = Math.max(16, Math.min(r.left + r.width / 2 - width / 2, window.innerWidth - width - 16));
    const above = r.bottom + 160 > window.innerHeight && r.top > 180;
    setPos({ top: above ? r.top - 8 : r.bottom + 8, left, above });
  }, []);

  // a pinned note follows its button as the page scrolls, and closes on Escape or a click elsewhere
  useEffect(() => {
    if (!pinned) return;
    const away = (e: PointerEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setPinned(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPinned(false);
        // hidden at once, though focus goes back to its button: one Escape closes it, not two
        setHushed(true);
        btn.current?.focus();
      }
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("keydown", esc);
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  }, [pinned, place]);

  useEffect(() => {
    if (!active || pinned) return;
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setHushed(true);
    };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [active, pinned]);
  const leave = () => {
    setActive(false);
    setHushed(false);
  };

  return (
    <span
      ref={wrap}
      className={`info${pinned ? " on" : ""}${hushed && !pinned ? " hushed" : ""}`}
      onPointerEnter={() => {
        place();
        setActive(true);
      }}
      onPointerLeave={() => {
        if (!wrap.current?.contains(document.activeElement)) leave();
      }}
      onFocus={() => {
        place();
        setActive(true);
      }}
      onBlur={(e) => {
        if (!wrap.current?.contains(e.relatedTarget as Node)) leave();
      }}
    >
      <button
        ref={btn}
        type="button"
        className="info-btn"
        aria-label={label}
        aria-expanded={pinned}
        aria-describedby={id}
        onClick={() => setPinned((p) => !p)}
      >
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden>
          <circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.4" />
          <path d="M8 7v4.2M8 4.6v.1" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
      </button>
      <span
        id={id}
        role="tooltip"
        className={`info-pop${pos?.above ? " above" : ""}`}
        style={pos ? { top: pos.top, left: pos.left } : undefined}
      >
        {text}
      </span>
    </span>
  );
}
