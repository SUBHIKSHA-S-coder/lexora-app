import axios from "axios";

/*
 * HTTP client.
 * - The access token lives only in memory (never localStorage / sessionStorage).
 * - The refresh token is an httpOnly cookie set by the API; JavaScript cannot read it.
 * - On a 401 the client refreshes once (single flight) and retries the request.
 */
const baseURL = import.meta.env.VITE_API_URL || "";
let accessToken = null;
let refreshing = null;
let onSessionEnded = () => {};

export const setAccessToken = (t) => (accessToken = t);
export const hasAccessToken = () => !!accessToken;
export const setSessionEndedHandler = (fn) => (onSessionEnded = fn);

const api = axios.create({ baseURL, timeout: 120000, withCredentials: true, headers: { "X-Lexora-Client": "web" } });

api.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`;
  return config;
});

/** Exchange the refresh cookie for a new access token. Resolves to the user or null. */
export function refreshSession() {
  if (!refreshing) {
    refreshing = axios
      .post(`${baseURL}/api/auth/refresh`, null, { withCredentials: true, headers: { "X-Lexora-Client": "web" } })
      .then((r) => {
        accessToken = r.data.access_token;
        return r.data.user;
      })
      .catch(() => {
        accessToken = null;
        return null;
      })
      .finally(() => setTimeout(() => (refreshing = null), 0));
  }
  return refreshing;
}

const NO_RETRY = ["/api/auth/login", "/api/auth/refresh", "/api/auth/register", "/api/auth/logout"];

api.interceptors.response.use(
  (r) => r,
  async (err) => {
    const cfg = err.config || {};
    if (err.response?.status === 401 && !cfg._retried && !NO_RETRY.some((u) => cfg.url?.includes(u))) {
      cfg._retried = true;
      const user = await refreshSession();
      if (user) return api(cfg);
      onSessionEnded();
    }
    return Promise.reject(err);
  }
);

/** One readable sentence for any API error. */
export function errorMessage(err) {
  const d = err?.response?.data?.detail;
  if (typeof d === "string") return d.charAt(0).toUpperCase() + d.slice(1);
  if (Array.isArray(d) && d.length) return d.map((x) => x.msg?.replace(/^Value error, /, "")).join(". ");
  const status = err?.response?.status;
  // No JSON body = the request never reached FastAPI (the dev proxy answers 500/502 when the backend is down).
  if (!err?.response || err?.code === "ERR_NETWORK" || (status >= 500 && !err.response.data?.detail)) {
    return "The Lexora server is not responding. Make sure the backend is running, then try again.";
  }
  if (status === 429) return "Too many attempts. Wait a moment and try again.";
  return "Something went wrong. Try again.";
}

/** Download (or open) a protected file - the token goes in a header, so a plain link would not work. */
export async function downloadFile(url, filename, { open = false, params } = {}) {
  const r = await api.get(url, { responseType: "blob", params });
  const cd = r.headers?.["content-disposition"] || "";
  const name = filename || (cd.match(/filename="?([^";]+)"?/) || [])[1] || "download";
  const href = URL.createObjectURL(r.data);
  if (open) window.open(href, "_blank", "noopener");
  else Object.assign(document.createElement("a"), { href, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(href), 60000);
}

/** Drop empty filter values so the API never receives `?status=`. */
export const cleanParams = (p = {}) =>
  Object.fromEntries(Object.entries(p).filter(([, v]) => v !== "" && v !== null && v !== undefined));

export default api;
