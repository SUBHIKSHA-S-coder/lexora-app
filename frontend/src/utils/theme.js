/** Light / dark theme: stored per browser, applied as <html data-theme="...">. Defaults to light. */
const KEY = "lexora-theme";

export function getTheme() {
  try { return localStorage.getItem(KEY) === "dark" ? "dark" : "light"; } catch { return "light"; }
}

export function applyTheme(theme = getTheme()) {
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme;
}

export const THEME_EVENT = "lexora-theme-change";

export function setTheme(theme) {
  try { localStorage.setItem(KEY, theme); } catch { /* private mode: still applied for this visit */ }
  applyTheme(theme);
  window.dispatchEvent(new Event(THEME_EVENT));          // keeps the top-bar button and Settings in step
}
