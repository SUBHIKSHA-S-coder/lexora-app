import api, { cleanParams, refreshSession, setAccessToken } from "./api";

const data = (p) => p.then((r) => r.data);

/** One sign-in for everyone: the API checks the password and the account's role picks the dashboard.
 *  (An optional portal restricts the attempt to one role; the unified page doesn't send it.) */
export async function login(email, password, portal) {
  const { data: d } = await api.post("/api/auth/login", portal ? { email, password, portal } : { email, password });
  setAccessToken(d.access_token);
  return d.user;
}

export async function register(body) {
  const { data: d } = await api.post("/api/auth/register", body);
  setAccessToken(d.access_token);
  return d.user;
}

/** Restore the session from the httpOnly refresh cookie (page reload, new tab). */
export const restoreSession = () => refreshSession();

export async function logout() {
  try {
    await api.post("/api/auth/logout");
  } catch {
    /* already signed out */
  }
  setAccessToken(null);
}

export const me = () => data(api.get("/api/auth/me"));
export const signInOptions = () => data(api.get("/api/auth/options"));
export const forgotPassword = (email, portal = "employee") => data(api.post(`/api/auth/forgot-password?portal=${portal}`, { email }));
export const resetPassword = (token, new_password) => data(api.post("/api/auth/reset-password", { token, new_password }));
export const changePassword = (current_password, new_password) => api.post("/api/auth/change-password", { current_password, new_password });
export const mySessions = () => data(api.get("/api/auth/sessions"));
export const revokeSession = (id) => api.delete(`/api/auth/sessions/${id}`);

export const loginHistory = (params) => data(api.get("/api/auth/login-history", { params: cleanParams(params) }));
export const loginStats = () => data(api.get("/api/auth/login-stats"));
export const activityLog = (params) => data(api.get("/api/reports/audit", { params: cleanParams(params) }));

export const listUsers = (params) => data(api.get("/api/users", { params: cleanParams(params) }));
export const createUser = (body) => data(api.post("/api/users", body));
export const updateUser = (id, body) => data(api.patch(`/api/users/${id}`, body));
export const setUserActive = (id, is_active) => data(api.patch(`/api/users/${id}/status`, { is_active }));
export const adminResetPassword = (id, new_password) => api.post(`/api/users/${id}/reset-password`, { new_password });

export const listDepartments = () => data(api.get("/api/departments"));
export const createDepartment = (body) => data(api.post("/api/departments", body));
export const updateDepartment = (id, body) => data(api.patch(`/api/departments/${id}`, body));
export const deleteDepartment = (id) => api.delete(`/api/departments/${id}`);

export const getPolicy = () => data(api.get("/api/settings/policy"));
export const savePolicy = (changes) => data(api.put("/api/settings/policy", changes));
export const resetPolicy = () => data(api.post("/api/settings/policy/reset"));
export const listRules = () => data(api.get("/api/settings/rules"));
export const createRule = (kind, body) => data(api.post(`/api/settings/rules/${kind}`, body));
export const updateRule = (kind, id, body) => data(api.patch(`/api/settings/rules/${kind}/${id}`, body));
export const deleteRule = (kind, id) => api.delete(`/api/settings/rules/${kind}/${id}`);
export const resetRules = () => data(api.post("/api/settings/rules/reset"));
export const settingsHistory = (limit = 100) => data(api.get("/api/settings/history", { params: { limit } }));
