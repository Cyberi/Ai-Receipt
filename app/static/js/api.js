// تماس با بک‌اند. هیچ کلیدی در مرورگر وجود ندارد؛ همه‌چیز از مسیر سرور می‌گذرد.
import { T } from "./copy.js";

export class ApiError extends Error {
  constructor({ code, message, hint = "", fields = null, status = 0 }) {
    super(message);
    this.code = code;
    this.hint = hint;
    this.fields = fields;
    this.status = status;
  }
}

async function toError(response) {
  try {
    const body = await response.json();
    if (body && body.error) return new ApiError({ ...body.error, status: response.status });
  } catch { /* پاسخ JSON نبود */ }
  const [message, hint] = T.errors.unknown;
  return new ApiError({ code: "http_error", message, hint, status: response.status });
}

async function request(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    if (error && error.name === "AbortError") throw error;
    const [message, hint] = T.errors.network;
    throw new ApiError({ code: "network", message, hint });
  }
  if (!response.ok) throw await toError(response);
  return response;
}

const jsonInit = (body, signal) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
  signal,
});

export async function getStatus() {
  return (await request("/api/status")).json();
}

export async function extract(file, signal) {
  const form = new FormData();
  form.append("file", file, file.name || "document");
  return (await request("/api/extract", { method: "POST", body: form, signal })).json();
}

export async function validate(invoice, signal) {
  return (await request("/api/validate", jsonInit(invoice, signal))).json();
}

function filenameFrom(response, fallback) {
  const header = response.headers.get("Content-Disposition") || "";
  const match = /filename="([^"]+)"/.exec(header);
  return match ? match[1] : fallback;
}

export async function exportFile(kind, payload) {
  const response = await request(`/api/export/${kind}`, jsonInit(payload));
  return { blob: await response.blob(), filename: filenameFrom(response, `factor.${kind === "pdf" ? "pdf" : "csv"}`) };
}

export async function exportText(payload) {
  return (await request("/api/export/tsv", jsonInit(payload))).text();
}
