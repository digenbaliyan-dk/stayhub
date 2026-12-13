"use client";

import { useEffect, useState } from "react";

import { api } from "./api";

type State<T> = { path: string | null; data: T | null; error: string | null };

/** Fetch JSON from the API inside a component: const { data, error, loading } = useApi<T>("/api/...") */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<State<T>>({ path: null, data: null, error: null });

  useEffect(() => {
    if (!path) return;
    let alive = true;
    api<T>(path)
      .then((data) => alive && setState({ path, data, error: null }))
      .catch((e) => alive && setState((s) => ({ path, data: s.data, error: e.message })));
    return () => {
      alive = false;
    };
  }, [path]);

  return { data: state.data, error: state.error, loading: !!path && state.path !== path };
}
