"use client";

import { useEffect } from "react";

const SEEN = "stayhub.seen";
const last = () => Number(localStorage.getItem(SEEN) ?? 0);

/** Somebody is using StayHub now. Kept in localStorage, so work in one tab keeps the others open too. */
export function inUse() {
  if (Date.now() - last() > 10_000) localStorage.setItem(SEEN, String(Date.now()));
}

/** Calls `leave` when nobody has touched StayHub in any tab for so many minutes (0 = never). */
export function useIdle(minutes: number, leave: () => void) {
  useEffect(() => {
    if (!minutes) return;
    const check = () => {
      if (Date.now() - last() > minutes * 60_000) leave();
    };
    if (!last()) inUse(); // signed in before StayHub kept this
    check(); // the browser was closed, or the computer slept
    // Asks first, so that the click that wakes the computer does not count as use.
    const touch = () => (Date.now() - last() > minutes * 60_000 ? leave() : inUse());
    const events = ["pointerdown", "keydown", "wheel", "touchmove"] as const;
    events.forEach((e) => window.addEventListener(e, touch, { passive: true }));
    const t = setInterval(check, 15_000);
    return () => {
      events.forEach((e) => window.removeEventListener(e, touch));
      clearInterval(t);
    };
  }, [minutes, leave]);
}
