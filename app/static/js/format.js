// قالب‌بندی نمایشی اعداد. منطق مالی فقط در سرور است؛ متن مبهم دست‌نخورده می‌ماند.
const FA = "۰۱۲۳۴۵۶۷۸۹";
const AR = "٠١٢٣٤٥٦٧٨٩";
export function normalizeDigits(text) { return text.replace(/[۰-۹]/g, (d) => String(FA.indexOf(d))).replace(/[٠-٩]/g, (d) => String(AR.indexOf(d))); }
const PLAIN = /^[+-]?\d{1,18}(\.\d{1,6})?$/;
const GROUPED = /^[+-]?\d{1,3}(,\d{3})+(\.\d{1,6})?$/;
export function formatNumberText(raw, kind = "money") {
  const original = String(raw ?? "").trim(); if (!original) return "";
  let t = normalizeDigits(original).replace(/[\s\u200c\u200d\u00a0\u202f\u2009]/g, "").replace(/\u066b/g, ".").replace(/[\u066c\u060c]/g, ",").replace(/[\u2212\u2013]/g, "-");
  if (kind === "rate") t = t.replace(/[%\u066a]+$/, "");
  if (t.includes("/")) { if ((t.match(/\//g) || []).length !== 1 || t.includes(".")) return original; t = t.replace("/", "."); }
  if (GROUPED.test(t)) t = t.replace(/,/g, ""); else if (!PLAIN.test(t)) return original;
  if (kind === "rate") return t.replace(/^\+/, "");
  const sign = t.startsWith("-") ? "-" : ""; t = t.replace(/^[+-]/, "");
  const [whole, frac] = t.split("."); return sign + whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + (frac ? `.${frac}` : "");
}
