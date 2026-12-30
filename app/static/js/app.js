import * as api from "./api.js";
import { T } from "./copy.js";
import { applyReport, autogrow, clearMeta, clearReport, fillMeta, growAll, renderRows, renderSummary, resolveTarget } from "./form.js";
import { formatNumberText } from "./format.js";
import { createMenu } from "./menu.js";
import { clearToasts, toast } from "./toast.js";
import { createViewer } from "./viewer.js";

const $ = (id) => document.getElementById(id);
const VALID_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MONEY_ITEM_FIELDS = new Set(["quantity", "unit_price", "line_total"]);
const emptyInvoice = () => ({ invoice_number: null, date: null, vendor: null, buyer: null, currency: null, items: [], items_sum: null, discount: null, tax_rate: null, tax: null, prepayment: null, payable: null });

const app = {
  status: null, view: "boot", file: null, objectUrl: null, invoice: emptyInvoice(), report: null,
  confirmed: false, modified: false, rowCounter: 0, controller: null, timer: null,
  validateTimer: null, validateSeq: 0, validateFailed: false, exporting: false, lastDeleted: null,
};

const viewer = createViewer({ img: $("doc-img"), paper: $("paper"), scroll: $("doc-scroll"), label: $("zoom-level"), zoomIn: $("zoom-in"), zoomOut: $("zoom-out"), zoomFit: $("zoom-fit") });
const menu = createMenu({ button: $("btn-export"), menu: $("export-menu"), onSelect: (kind) => runExport(kind) });

function setView(view) {
  app.view = view; document.body.dataset.state = view;
  const inWorkspace = ["processing", "failed", "review"].includes(view);
  $("view-empty").hidden = view !== "empty"; $("view-setup").hidden = view !== "setup"; $("workspace").hidden = !inWorkspace;
  $("panel-processing").hidden = view !== "processing"; $("panel-failure").hidden = view !== "failed"; $("panel-review").hidden = view !== "review";
  $("actionbar").hidden = view !== "review"; $("btn-new").hidden = !inWorkspace;
  $("doc-name").textContent = app.file ? app.file.name || "تصویر چسبانده‌شده" : "";
  if (view !== "review") menu.close();
}
function setTab(tab) {
  document.body.dataset.tab = tab; $("tab-info").setAttribute("aria-selected", String(tab === "info")); $("tab-doc").setAttribute("aria-selected", String(tab === "doc"));
  if (tab === "info") requestAnimationFrame(growAll);
}
function refreshSummary() { renderSummary({ openCount: app.report ? app.report.open_count : 0, confirmed: app.confirmed, rowCount: app.invoice.items.length }); }

function fileProblem(file) {
  if (file.type && !VALID_TYPES.includes(file.type)) return T.errors.notImage;
  if (file.size > app.status.max_upload_mb * 1024 * 1024) return T.errors.tooLarge(app.status.max_upload_mb);
  return null;
}
function handleFiles(files) {
  const list = [...files].filter((f) => f.type.startsWith("image/") || f.type === "");
  if (!list.length) { const [message, hint] = T.errors.notImage; toast({ tone: "error", message, hint }); return; }
  const [file] = list; const problem = fileProblem(file);
  if (problem) { toast({ tone: "error", message: problem[0], hint: problem[1] }); return; }
  if (list.length > 1) toast({ tone: "info", message: T.errors.onlyFirst, sticky: false });
  startDocument(file);
}
function startDocument(file) { releaseDocument(); app.file = file; app.objectUrl = URL.createObjectURL(file); viewer.show(app.objectUrl); setTab("info"); extractNow(); }
function releaseDocument() { if (app.objectUrl) URL.revokeObjectURL(app.objectUrl); app.objectUrl = null; viewer.clear(); }

async function extractNow() {
  clearToasts(); setView("processing"); const started = Date.now(); $("elapsed").textContent = "0";
  app.timer = setInterval(() => { $("elapsed").textContent = String(Math.floor((Date.now() - started) / 1000)); }, 1000);
  app.controller = new AbortController();
  try {
    const result = await api.extract(app.file, app.controller.signal);
    app.invoice = structuredClone(result.invoice); app.report = result.report; app.confirmed = false; app.modified = false; app.rowCounter = 0; app.validateFailed = false;
    fillMeta(app.invoice); renderRows(app.invoice.items); applyReport(app.report, app.invoice); setView("review"); refreshSummary(); $("statusline").focus();
  } catch (error) { if (error && error.name === "AbortError") return; showFailure(error); }
  finally { clearInterval(app.timer); app.controller = null; }
}
function showFailure(error) { $("failure-title").textContent = error.message || T.errors.unknown[0]; $("failure-hint").textContent = error.hint || ""; setView("failed"); $("btn-retry").focus(); }
function cancelExtraction() { if (app.controller) app.controller.abort(); resetDocument(); }

function touch() { app.modified = true; if (app.confirmed) app.confirmed = false; scheduleValidate(); refreshSummary(); }
function scheduleValidate() { clearTimeout(app.validateTimer); app.validateTimer = setTimeout(runValidate, 320); }
async function runValidate() {
  clearTimeout(app.validateTimer); app.validateTimer = null; const seq = ++app.validateSeq;
  try { const report = await api.validate(app.invoice); if (seq !== app.validateSeq) return; app.report = report; app.validateFailed = false; applyReport(report, app.invoice); refreshSummary(); }
  catch (error) { if (seq !== app.validateSeq || app.view !== "review") return; if (!app.validateFailed) { const [message, hint] = T.errors.validateFailed; toast({ tone: "error", message, hint }); } app.validateFailed = true; }
}
async function freshReport() { if (app.validateTimer) await runValidate(); }
function itemById(id) { return app.invoice.items.find((item) => item.id === id); }
function onFieldInput(event) {
  const el = event.target;
  if (el.dataset.field) { app.invoice[el.dataset.field] = el.value === "" ? null : el.value; touch(); }
  else if (el.dataset.f) { const item = itemById(el.closest(".row").dataset.id); if (!item) return; item[el.dataset.f] = el.value; if (el.tagName === "TEXTAREA") autogrow(el); touch(); }
}
function onFieldChange(event) {
  const el = event.target; const kind = el.dataset.kind; if (kind !== "money" && kind !== "rate") return;
  const formatted = formatNumberText(el.value, kind);
  if (formatted !== el.value) { el.value = formatted; if (el.dataset.field) app.invoice[el.dataset.field] = formatted === "" ? null : formatted; else if (el.dataset.f && MONEY_ITEM_FIELDS.has(el.dataset.f)) { const item = itemById(el.closest(".row").dataset.id); if (item) item[el.dataset.f] = formatted; } touch(); }
}
function addRow() {
  const id = `n${++app.rowCounter}`;
  app.invoice.items.push({ id, code: "", description: "", quantity: "", unit: "", unit_price: "", line_total: "", uncertain: false });
  renderRows(app.invoice.items); touch(); runValidate(); const row = document.querySelector(`#ledger-body .row[data-id="${id}"]`); row.scrollIntoView({ block: "center" }); row.querySelector("[data-f='description']").focus();
}
function deleteRow(id) {
  const index = app.invoice.items.findIndex((item) => item.id === id); if (index < 0) return;
  const [removed] = app.invoice.items.splice(index, 1); app.lastDeleted = { item: removed, index }; renderRows(app.invoice.items); touch(); runValidate();
  toast({ tone: "info", sticky: false, message: T.rowDeleted(index + 1), action: { label: T.undo, onClick: undoDelete } });
  const next = document.querySelectorAll("#ledger-body .row")[Math.min(index, app.invoice.items.length - 1)]; (next ? next.querySelector("[data-f='description']") : $("btn-add-row")).focus();
}
function undoDelete() { if (!app.lastDeleted) return; const { item, index } = app.lastDeleted; app.lastDeleted = null; app.invoice.items.splice(index, 0, item); renderRows(app.invoice.items); touch(); runValidate(); }
function onLedgerClick(event) {
  const button = event.target.closest("button[data-action]"); if (!button) return; const id = button.closest(".row").dataset.id;
  if (button.dataset.action === "delete") deleteRow(id);
  if (button.dataset.action === "mark-reviewed") { const item = itemById(id); if (item) { item.uncertain = false; touch(); runValidate(); } }
}
function onLedgerKeydown(event) {
  const el = event.target; if (event.key !== "Enter" || event.shiftKey || !el.dataset.f) return; event.preventDefault();
  const next = el.closest(".row").nextElementSibling; if (next) next.querySelector(`[data-f="${el.dataset.f}"]`).focus();
}
function focusIssue(target) { setTab("info"); requestAnimationFrame(() => { const el = resolveTarget(target); if (!el) return; el.scrollIntoView({ block: "center", behavior: "smooth" }); el.focus({ preventScroll: true }); }); }
function askDialog(dialog) { return new Promise((resolve) => { dialog.returnValue = ""; dialog.addEventListener("close", () => resolve(dialog.returnValue === "ok"), { once: true }); dialog.showModal(); }); }
async function confirmReview() {
  await freshReport(); const open = app.report ? app.report.open_count : 0;
  if (open > 0) { $("dlg-confirm-text").textContent = T.confirmWithOpen(open); if (!(await askDialog($("dlg-confirm")))) return; }
  app.confirmed = true; refreshSummary();
}
function download(blob, filename) { const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = filename; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 10000); }
function legacyCopy(text) { const area = document.createElement("textarea"); area.value = text; area.setAttribute("readonly", ""); area.className = "sr-only"; document.body.append(area); area.select(); const ok = document.execCommand("copy"); area.remove(); if (!ok) throw new Error("copy failed"); }
async function copyTable(payload) {
  const textPromise = api.exportText(payload); textPromise.catch(() => {});
  try { await navigator.clipboard.write([new ClipboardItem({ "text/plain": textPromise.then((t) => new Blob([t], { type: "text/plain" })) })]); }
  catch { const text = await textPromise; if (navigator.clipboard && navigator.clipboard.writeText) await navigator.clipboard.writeText(text); else legacyCopy(text); }
}
function markInvalid(fields) { for (const path of fields || []) { const el = resolveTarget(path); if (el) el.setAttribute("aria-invalid", "true"); } const first = resolveTarget((fields || [])[0]); if (first) { setTab("info"); first.scrollIntoView({ block: "center" }); first.focus({ preventScroll: true }); } }
async function runExport(kind) {
  if (app.exporting) return; app.exporting = true; menu.setBusy(true); const payload = { invoice: app.invoice, reviewed: app.confirmed };
  try { if (kind === "tsv") await copyTable(payload); else { const { blob, filename } = await api.exportFile(kind, payload); download(blob, filename); } app.modified = false; toast({ message: T.exportDone[kind], sticky: false }); }
  catch (error) { toast({ tone: "error", message: error.message || T.errors.unknown[0], hint: error.hint || "" }); if (error.code === "currency_required") { setTab("info"); $("f-currency").setAttribute("aria-invalid", "true"); $("f-currency").focus(); } if (error.code === "invalid_values") markInvalid(error.fields); }
  finally { app.exporting = false; menu.setBusy(false); }
}
function resetDocument() {
  if (app.controller) app.controller.abort(); clearInterval(app.timer); clearTimeout(app.validateTimer); app.validateSeq++; releaseDocument();
  Object.assign(app, { file: null, invoice: emptyInvoice(), report: null, confirmed: false, modified: false, rowCounter: 0, validateTimer: null, validateFailed: false, lastDeleted: null });
  $("file-input").value = ""; clearMeta(); clearReport(); clearToasts(); setTab("info"); setView(app.status && !app.status.configured ? "setup" : "empty"); if (app.view === "empty") $("btn-choose").focus();
}
async function newDocument() { if (app.view === "review" && app.modified && !(await askDialog($("dlg-new")))) return; resetDocument(); }
function applyStatus(status) { app.status = status; $("model-tag").textContent = status.model; $("model-tag").hidden = false; $("privacy-model").textContent = status.model; $("spec-line").textContent = T.specLine(status.accepted_types, status.max_upload_mb); }
async function loadStatus() {
  try { applyStatus(await api.getStatus()); setView(app.status.configured ? "empty" : "setup"); }
  catch (error) { app.status = { configured: true, model: "", max_upload_mb: 8, accepted_types: ["JPG", "PNG", "WebP"] }; setView("empty"); toast({ tone: "error", message: error.message || T.errors.network[0], hint: error.hint || "" }); }
}
function bind() {
  const fileInput = $("file-input"); $("btn-choose").addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => { if (fileInput.files.length) handleFiles([...fileInput.files]); fileInput.value = ""; }); $("btn-recheck").addEventListener("click", loadStatus);
  const zone = $("dropzone"); zone.addEventListener("dragenter", (e) => { e.preventDefault(); zone.dataset.over = "true"; }); zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.dataset.over = "true"; });
  zone.addEventListener("dragleave", (e) => { if (!zone.contains(e.relatedTarget)) zone.dataset.over = "false"; });
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.dataset.over = "false"; if (e.dataTransfer && e.dataTransfer.files.length) handleFiles(e.dataTransfer.files); });
  window.addEventListener("dragover", (e) => e.preventDefault()); window.addEventListener("drop", (e) => e.preventDefault());
  document.addEventListener("paste", (e) => { if (app.view !== "empty" || !e.clipboardData) return; const files = [...e.clipboardData.files].filter((f) => f.type.startsWith("image/")); if (files.length) { e.preventDefault(); handleFiles(files); } });
  $("btn-cancel").addEventListener("click", cancelExtraction); $("btn-retry").addEventListener("click", () => app.file && extractNow()); $("btn-other").addEventListener("click", resetDocument); $("btn-new").addEventListener("click", newDocument);
  $("tab-info").addEventListener("click", () => setTab("info")); $("tab-doc").addEventListener("click", () => setTab("doc"));
  $("tab-info").parentElement.addEventListener("keydown", (e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { const next = document.body.dataset.tab === "info" ? "doc" : "info"; setTab(next); $(`tab-${next}`).focus(); } });
  const form = $("invoice-form"); form.addEventListener("submit", (e) => e.preventDefault()); form.addEventListener("input", onFieldInput); form.addEventListener("change", onFieldChange);
  $("ledger-body").addEventListener("click", onLedgerClick); $("ledger-body").addEventListener("keydown", onLedgerKeydown); $("btn-add-row").addEventListener("click", addRow);
  $("issues-toggle").addEventListener("click", () => { const list = $("issues-list"); list.hidden = !list.hidden; $("issues-toggle").setAttribute("aria-expanded", String(!list.hidden)); });
  $("issues-list").addEventListener("click", (e) => { const btn = e.target.closest(".issue-btn"); if (btn) focusIssue(btn.dataset.target); }); $("btn-confirm").addEventListener("click", confirmReview);
  new ResizeObserver(() => requestAnimationFrame(growAll)).observe($("ledger-body")); $("seal").addEventListener("animationend", () => $("seal").classList.remove("stamp-in")); $("statusline").tabIndex = -1;
}

bind();
loadStatus();
