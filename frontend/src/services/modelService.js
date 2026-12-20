import api from "./api";

const get = (url, params) => api.get(url, { params }).then((r) => r.data);
const post = (url, body) => api.post(url, body).then((r) => r.data);

export const modelStatus = () => get("/api/model/status");
export const trainingExamples = (status) => get("/api/model/examples", status ? { status } : undefined);
export const acceptExample = (id) => post(`/api/model/examples/${id}/accept`);
export const rejectExample = (id) => post(`/api/model/examples/${id}/reject`);
export const acceptExamples = (ids) => post("/api/model/examples/accept", { ids });
export const modelVersions = () => get("/api/model/versions");
export const modelVersion = (id) => get(`/api/model/versions/${id}`);
export const retrainModel = () => post("/api/model/retrain");
export const activateVersion = (id) => post(`/api/model/versions/${id}/activate`);
