"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "./api";

type State<T> = { key: string | null; data: T | null; error: string | null };

/**
 * Fetch JSON from the API inside a component:
 *   const { data, error, loading, reload } = useApi<T>("/api/...")
 * Call reload() after saving something to fetch fresh data.
 */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<State<T>>({ key: null, data: null, error: null });
  const [tick, setTick] = useState(0);
  const key = path ? `${path}#${tick}` : null;

  useEffect(() => {
    if (!path) return;
    let alive = true;
    const k = `${path}#${tick}`;
    api<T>(path)
      .then((data) => alive && setState({ key: k, data, error: null }))
      .catch((e) => alive && setState((s) => ({ key: k, data: s.data, error: e.message })));
    return () => {
      alive = false;
    };
  }, [path, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data: state.data, error: state.error, loading: !!key && state.key !== key, reload };
}

/** Send a change to the API. Returns the error message (or null when it worked). */
export async function send(path: string, method: "POST" | "PATCH" | "PUT" | "DELETE", body?: unknown): Promise<string | null> {
  try {
    await api(path, { method, body: body === undefined || body instanceof FormData ? body : JSON.stringify(body) });
    return null;
  } catch (e) {
    return e instanceof Error ? e.message : String(e);
  }
}
