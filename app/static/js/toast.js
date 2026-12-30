// اعلان‌های کوتاه. خطاها تا بستن باقی می‌مانند؛ موفقیت‌ها خودکار محو می‌شوند.
const host = () => document.getElementById("toasts");
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon"); svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use"); use.setAttribute("href", `#i-${name}`); svg.append(use); return svg;
}
export function toast({ message, hint = "", tone = "ok", action = null, sticky = tone === "error" }) {
  const el = document.createElement("div"); el.className = "toast"; el.dataset.tone = tone;
  if (tone === "error") el.setAttribute("role", "alert");
  const body = document.createElement("div"); body.className = "toast-body"; body.append(document.createTextNode(message));
  if (hint) { const small = document.createElement("span"); small.className = "toast-hint"; small.textContent = hint; body.append(small); }
  el.append(icon(tone === "error" ? "alert" : "check"), body);
  const dismiss = () => el.remove();
  if (action) { const btn = document.createElement("button"); btn.type = "button"; btn.className = "toast-act"; btn.textContent = action.label; btn.addEventListener("click", () => { action.onClick(); dismiss(); }); el.append(btn); }
  if (sticky) { const close = document.createElement("button"); close.type = "button"; close.className = "icon-btn"; close.setAttribute("aria-label", "بستن پیام"); close.append(icon("x")); close.addEventListener("click", dismiss); el.append(close); }
  else setTimeout(dismiss, 5000);
  host().append(el); while (host().children.length > 3) host().firstElementChild.remove(); return dismiss;
}
export function clearToasts() { host().replaceChildren(); }
