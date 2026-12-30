// فرم بازبینی: ساخت DOM ردیف‌ها و نمایش نتیجه‌ی اعتبارسنجی سرور.
// هیچ محاسبه‌ی مالی اینجا انجام نمی‌شود؛ فقط آنچه سرور گزارش کرده نمایش داده می‌شود.
import { T } from "./copy.js";
import { formatNumberText } from "./format.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);

export function icon(name) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "value") el.value = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children);
  return el;
}

export function autogrow(el) {
  el.style.height = "auto";
  if (el.scrollHeight > 0) el.style.height = `${el.scrollHeight + 2}px`;
}

const META_FIELDS = ["invoice_number", "date", "vendor", "buyer"];
const MONEY_FIELDS = ["items_sum", "discount", "tax_rate", "tax", "prepayment", "payable"];

export function fillMeta(invoice) {
  for (const name of META_FIELDS) document.querySelector(`[data-field="${name}"]`).value = invoice[name] ?? "";
  $("f-currency").value = invoice.currency ?? "";
  for (const name of MONEY_FIELDS) {
    const el = document.querySelector(`[data-field="${name}"]`);
    el.value = formatNumberText(invoice[name], el.dataset.kind);
  }
}

export function clearMeta() {
  fillMeta({});
  $("ledger-body").replaceChildren();
}

const CELLS = [
  ["code", "c-code", "کد", { dir: "auto" }],
  ["description", "c-desc", "شرح", { dir: "auto", textarea: true }],
  ["quantity", "c-qty", "تعداد", { num: true }],
  ["unit", "c-unit", "واحد", { dir: "auto" }],
  ["unit_price", "c-price", "قیمت واحد", { num: true }],
  ["line_total", "c-total", "جمع ردیف", { num: true }],
];

function buildRow(item, number) {
  const row = h("div", { class: "row", role: "row", "data-id": item.id, "data-status": "ok" });
  row.append(h("div", { class: "g", role: "rowheader" }, h("span", {}, String(number))));
  const byField = {};
  for (const [field, cls, label, opts] of CELLS) {
    const common = { "data-f": field, "aria-label": `${label} ${T.rowLabel(number)}`, "aria-describedby": `notes-${item.id}` };
    let control;
    if (opts.textarea) {
      control = h("textarea", { ...common, rows: 1, dir: opts.dir });
      control.value = item[field] ?? "";
    } else if (opts.num) {
      control = h("input", { ...common, type: "text", class: "num", dir: "ltr", inputmode: "decimal", "data-kind": "money" });
      control.value = formatNumberText(item[field], "money");
    } else {
      control = h("input", { ...common, type: "text", dir: opts.dir });
      control.value = item[field] ?? "";
    }
    const cell = h("div", { class: `cell ${cls}`, role: "cell" }, h("span", { class: "cell-label", "aria-hidden": "true" }, label), control);
    byField[field] = cell;
  }
  row.append(byField.code, byField.description, byField.quantity, byField.unit, byField.unit_price, byField.line_total);
  const del = h("button", { type: "button", class: "icon-btn", "data-action": "delete", "aria-label": `حذف ${T.rowLabel(number)}` });
  del.append(icon("trash"));
  row.append(h("div", { class: "cell c-del", role: "cell" }, del));
  row.append(h("div", { class: "row-notes", role: "cell", id: `notes-${item.id}` }));
  return row;
}

export function renderRows(items) {
  const body = $("ledger-body");
  body.replaceChildren(...items.map((item, i) => buildRow(item, i + 1)));
  body.querySelectorAll("textarea").forEach(autogrow);
  $("items-count").textContent = T.rowsCount(items.length);
  $("empty-rows").hidden = items.length > 0;
  $("ledger").hidden = items.length === 0;
}

export function growAll() {
  $("ledger-body").querySelectorAll("textarea").forEach(autogrow);
}

function setCalc(output, value, state) {
  output.replaceChildren();
  output.dataset.state = state || "";
  if (value == null) return;
  if (state === "match") output.append(icon("check"));
  if (state === "mismatch") output.append(icon("alert"));
  output.append(h("span", {}, formatNumberText(value, "money")));
}

function issueTarget(issue) {
  return issue.field || (issue.item_id ? `row:${issue.item_id}` : "");
}

export function applyReport(report, invoice) {
  const issues = report.issues;
  const actionable = issues.filter((i) => i.severity !== "info");
  const flagged = new Set(actionable.map((i) => i.field).filter(Boolean));
  const has = (code) => issues.some((i) => i.code === code);
  const byRow = new Map();
  for (const issue of actionable) {
    if (!issue.item_id) continue;
    if (!byRow.has(issue.item_id)) byRow.set(issue.item_id, []);
    byRow.get(issue.item_id).push(issue);
  }
  document.querySelectorAll("#ledger-body .row").forEach((row) => {
    const id = row.dataset.id;
    const list = byRow.get(id) || [];
    row.dataset.status = list.some((i) => i.severity === "error") ? "error" : list.length ? "warning" : "ok";
    row.querySelectorAll("[data-f]").forEach((control) => {
      if (flagged.has(`items.${id}.${control.dataset.f}`)) control.setAttribute("aria-invalid", "true");
      else control.removeAttribute("aria-invalid");
    });
    const notes = row.querySelector(".row-notes");
    notes.replaceChildren(...list.map((issue) => {
      const note = h("p", { class: "row-note", "data-sev": issue.severity }, icon("alert"), h("span", {}, issue.message));
      if (issue.code === "row.uncertain") note.append(h("button", { type: "button", class: "btn", "data-action": "mark-reviewed" }, T.markReviewed));
      return note;
    }));
  });
  document.querySelectorAll("[data-field]").forEach((control) => {
    if (flagged.has(control.dataset.field)) control.setAttribute("aria-invalid", "true");
    else control.removeAttribute("aria-invalid");
  });
  $("currency-hint").hidden = !(has("currency.missing") && !$("f-currency").value);
  const c = report.computed;
  const filled = (name) => (invoice[name] ?? "").toString().trim() !== "";
  const calcState = (code, field, value) => {
    if (value == null) return "";
    if (has(code)) return "mismatch";
    return filled(field) && !flagged.has(field) ? "match" : "";
  };
  setCalc($("calc-items_sum"), c.rows_sum_complete ? c.rows_sum : null, c.rows_sum_complete ? calcState("sum.mismatch", "items_sum", c.rows_sum) : "");
  setCalc($("calc-tax"), c.expected_tax, calcState("tax.mismatch", "tax", c.expected_tax));
  setCalc($("calc-payable"), c.expected_payable, calcState("payable.mismatch", "payable", c.expected_payable));
  const notes = issues.filter((i) => i.severity === "info" && i.code !== "currency.missing");
  $("recon-notes").replaceChildren(...notes.map((i) => h("li", {}, icon("info"), h("span", {}, i.message))));
  const toggle = $("issues-toggle");
  const list = $("issues-list");
  toggle.hidden = actionable.length === 0;
  if (actionable.length === 0) { list.hidden = true; toggle.setAttribute("aria-expanded", "false"); }
  $("issues-count").textContent = T.issuesCount(actionable.length);
  list.replaceChildren(...actionable.map((issue) => h("li", {}, h("button", { type: "button", class: "issue-btn", "data-sev": issue.severity, "data-target": issueTarget(issue) }, issue.message))));
}

export function clearReport() {
  $("issues-toggle").hidden = true;
  $("issues-toggle").setAttribute("aria-expanded", "false");
  $("issues-list").hidden = true;
  $("issues-list").replaceChildren();
  $("recon-notes").replaceChildren();
  for (const id of ["calc-items_sum", "calc-tax", "calc-payable"]) setCalc($(id), null, "");
  $("currency-hint").hidden = true;
  document.querySelectorAll("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));
}

export function resolveTarget(target) {
  if (!target) return null;
  if (target.startsWith("row:")) {
    const row = document.querySelector(`#ledger-body .row[data-id="${CSS.escape(target.slice(4))}"]`);
    return row ? row.querySelector("[data-f='description']") : null;
  }
  if (target.startsWith("items.")) {
    const [, id, field] = target.split(".");
    const row = document.querySelector(`#ledger-body .row[data-id="${CSS.escape(id)}"]`);
    return row ? row.querySelector(`[data-f="${field}"]`) || row.querySelector("[data-f='description']") : null;
  }
  return document.querySelector(`[data-field="${CSS.escape(target)}"]`);
}

export function renderSummary({ openCount, confirmed, rowCount }) {
  const line = $("statusline");
  let text = T.statusFresh;
  let tone = "warn";
  if (confirmed) { text = openCount > 0 ? T.statusConfirmedOpen(openCount) : T.statusConfirmed; tone = "ok"; }
  else if (openCount === 0 && rowCount > 0) { text = T.statusClean; tone = "info"; }
  line.dataset.tone = tone;
  $("status-text").textContent = text;
  const seal = $("seal");
  const was = seal.dataset.seal;
  let kind = "ready";
  let label = T.sealReady;
  let sub = T.sealReadySub;
  let glyph = "check";
  if (confirmed) { kind = "confirmed"; label = T.sealDone; sub = T.sealDoneSub; }
  else if (openCount > 0) { kind = "issues"; label = T.sealIssues; sub = T.barOpen(openCount); glyph = "alert"; }
  seal.dataset.seal = kind;
  $("seal-label").textContent = label;
  $("seal-sub").textContent = sub;
  seal.setAttribute("aria-label", `${label}${sub ? ` — ${sub}` : ""}`);
  seal.querySelector("use").setAttribute("href", `#i-${glyph}`);
  if (kind === "confirmed" && was !== "confirmed") {
    seal.classList.remove("stamp-in");
    void seal.offsetWidth;
    seal.classList.add("stamp-in");
  }
  const bar = $("actionbar-status");
  bar.textContent = confirmed ? (openCount > 0 ? T.barDoneOpen(openCount) : T.barDone) : openCount > 0 ? T.barOpen(openCount) : T.barClean;
  bar.dataset.tone = !confirmed && openCount > 0 ? "warn" : "";
  const confirm = $("btn-confirm");
  confirm.disabled = confirmed;
  $("btn-confirm-label").textContent = confirmed ? T.confirmed : T.confirm;
}
