import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Calls `fn` now and then every `interval` ms (pauses while the tab is hidden).
 * `interval` may be a function of the latest data, e.g. poll faster while documents are processing.
 * `refresh()` fetches at once and restarts the timer from the new data, so after an upload the fast
 * interval starts straight away instead of after the slow one that was already waiting.
 */
export default function usePolling(fn, interval = 5000, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const timer = useRef();
  const stopped = useRef(false);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const intervalRef = useRef(interval);
  intervalRef.current = interval;

  const fetchOnce = useCallback(async () => {
    try {
      const d = await fnRef.current();
      setData(d);
      setError(null);
      return d;
    } catch (e) {
      setError(e);
      return null;
    }
  }, []);

  const loop = useCallback(async () => {
    clearTimeout(timer.current);
    const d = document.hidden ? null : await fetchOnce();
    if (stopped.current) return d;
    const iv = intervalRef.current;
    clearTimeout(timer.current);
    timer.current = setTimeout(loop, typeof iv === "function" ? iv(d) : iv);
    return d;
  }, [fetchOnce]);

  useEffect(() => {
    stopped.current = false;
    loop();
    return () => {
      stopped.current = true;
      clearTimeout(timer.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, error, refresh: loop, setData };
}
