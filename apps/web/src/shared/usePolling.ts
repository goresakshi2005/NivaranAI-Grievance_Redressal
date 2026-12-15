import { useCallback, useEffect, useRef, useState } from "react";

const POLL_MS = 3000;

/** Loads now and every 3 seconds (spec section 12). `key` restarts it; null pauses it. */
export function usePolling<T>(key: string | null, load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const latest = useRef(load);
  latest.current = load;
  const run = useRef(0);

  const refresh = useCallback(async () => {
    const mine = ++run.current; // a slow, older answer must not replace a newer one
    try {
      const value = await latest.current();
      if (mine !== run.current) return;
      setData(value);
      setError(null);
    } catch (e) {
      if (mine === run.current) setError(e);
    }
  }, []);

  useEffect(() => {
    setData(null);
    setError(null);
    if (key === null) return;
    void refresh();
    const timer = setInterval(refresh, POLL_MS);
    return () => {
      run.current++;
      clearInterval(timer);
    };
  }, [key, refresh]);

  return { data, error, refresh };
}
