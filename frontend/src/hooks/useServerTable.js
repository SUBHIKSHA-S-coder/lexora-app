import { useCallback, useEffect, useRef, useState } from "react";

/**
 * State for a server-paginated list: filters, page, page size and sort go to the API;
 * the hook keeps the latest response and refreshes on an interval (paused while the tab is hidden).
 * Changing a filter or the sort goes back to page 1.
 */
export default function useServerTable(fetcher, { initialFilters = {}, initialSort, pageSize: ps = 25, refreshMs = 0 } = {}) {
  const [filters, setFiltersState] = useState(initialFilters);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSizeState] = useState(ps);
  const [sort, setSortState] = useState(initialSort);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const fetchRef = useRef(fetcher);
  fetchRef.current = fetcher;
  const seq = useRef(0);

  const load = useCallback(async (quiet = false) => {
    const n = ++seq.current;
    if (!quiet) setLoading(true);
    try {
      const d = await fetchRef.current({ ...filters, page, page_size: pageSize, sort });
      if (n === seq.current) { setData(d); setError(null); }
    } catch (e) {
      if (n === seq.current) setError(e);
    } finally {
      if (n === seq.current) setLoading(false);
    }
  }, [filters, page, pageSize, sort]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!refreshMs) return;
    const t = setInterval(() => !document.hidden && load(true), refreshMs);
    return () => clearInterval(t);
  }, [load, refreshMs]);

  return {
    rows: data.items || [], total: data.total || 0, page, pageSize, sort, filters, loading, error,
    reload: () => load(true),
    setPage,
    setPageSize: (n) => { setPageSizeState(n); setPage(1); },
    setSort: (s) => { setSortState(s); setPage(1); },
    setFilter: (k, v) => { setFiltersState((f) => ({ ...f, [k]: v })); setPage(1); },
    resetFilters: () => { setFiltersState(initialFilters); setPage(1); },
  };
}
