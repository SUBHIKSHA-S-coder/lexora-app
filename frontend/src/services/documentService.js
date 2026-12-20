import api, { cleanParams } from "./api";

const get = (url, params) => api.get(url, { params }).then((r) => r.data);
const post = (url, body) => api.post(url, body).then((r) => r.data);
const clean = cleanParams;

export function uploadDocuments(files, onProgress) {
  const fd = new FormData();
  files.forEach((f) => fd.append("files", f));
  return api
    .post("/api/documents/upload", fd, { onUploadProgress: (e) => onProgress?.(e.total ? Math.round((e.loaded / e.total) * 100) : 0) })
    .then((r) => r.data);
}

/** Paginated: { items, total, page, page_size, pages } */
export const searchDocuments = (params) => get("/api/documents", clean(params));
export const getDocument = (id) => get(`/api/documents/${id}`);
export const deleteDocument = (id) => api.delete(`/api/documents/${id}`);
export const restoreDocument = (id) => post(`/api/documents/${id}/restore`);
export const retryDocument = (id) => post(`/api/documents/${id}/retry`);
export const purgeDocument = (id) => api.delete(`/api/documents/${id}/purge`);
export const bulkDelete = (ids) => post("/api/documents/bulk/delete", { ids });

export const getWorkflow = (id) => get(`/api/workflow/${id}`);
export const getLive = () => get("/api/workflow/live");
export const getQueue = () => get("/api/workflow/queue");
export const getMeta = () => get("/api/workflow/meta");
export const approveDocument = (id, comments, version_id, document_type = null) =>
  post(`/api/workflow/${id}/approve`, { comments, version_id, document_type });
export const rejectDocument = (id, comments, version_id, document_type = null) =>
  post(`/api/workflow/${id}/reject`, { comments, version_id, document_type });
export const processSampleFiles = (count = 8) => post(`/api/workflow/sample-files?count=${count}`);

export const getSummary = () => get("/api/reports/summary");
export const getAgentActivity = (limit = 30) => get("/api/reports/activity", { limit });
export const exportParams = clean;

export const getNotifications = (params) => get("/api/notifications", params);
export const markRead = (id) => api.post(`/api/notifications/${id}/read`);
export const markAllRead = () => api.post("/api/notifications/read-all");

export const sendChat = (message, lang = "en") => post("/api/chatbot/message", { message, lang });
export const chatHistory = () => get("/api/chatbot/history");
export const assistantEngine = () => get("/api/chatbot/engine");
