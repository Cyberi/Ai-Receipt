// منوی خروجی: دکمه + فهرست با پیمایش صفحه‌کلید (الگوی WAI-ARIA menu button).
export function createMenu({ button, menu, onSelect }) {
  const items = () => [...menu.querySelectorAll('[role="menuitem"]')];
  let locked = false;
  function open() { menu.hidden = false; button.setAttribute("aria-expanded", "true"); items()[0]?.focus(); }
  function close({ restoreFocus = false } = {}) { menu.hidden = true; button.setAttribute("aria-expanded", "false"); if (restoreFocus) button.focus(); }
  button.addEventListener("click", () => (menu.hidden ? open() : close()));
  button.addEventListener("keydown", (e) => { if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); open(); } });
  menu.addEventListener("keydown", (e) => {
    const list = items(); const index = list.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); list[(index + 1) % list.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); list[(index - 1 + list.length) % list.length].focus(); }
    else if (e.key === "Home") { e.preventDefault(); list[0].focus(); }
    else if (e.key === "End") { e.preventDefault(); list[list.length - 1].focus(); }
    else if (e.key === "Escape") { e.preventDefault(); close({ restoreFocus: true }); }
    else if (e.key === "Tab") close();
  });
  menu.addEventListener("click", (e) => { const item = e.target.closest('[role="menuitem"]'); if (!item || locked) return; close({ restoreFocus: true }); onSelect(item.dataset.export); });
  document.addEventListener("click", (e) => { if (!menu.hidden && !menu.contains(e.target) && !button.contains(e.target)) close(); });
  return { close, setBusy(busy) { locked = busy; button.disabled = busy; } };
}
