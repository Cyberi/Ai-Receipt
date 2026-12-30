// پیش‌نمایش سند: بزرگ‌نمایی با دکمه‌ها؛ حرکت با اسکرول.
const STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3];
export function createViewer({ img, paper, scroll, label, zoomIn, zoomOut, zoomFit }) {
  let index = STEPS.indexOf(1);
  function apply() { const zoom = STEPS[index]; paper.style.width = `${zoom * 100}%`; label.textContent = `${Math.round(zoom * 100)}%`; zoomIn.disabled = index === STEPS.length - 1; zoomOut.disabled = index === 0; }
  zoomIn.addEventListener("click", () => { index = Math.min(index + 1, STEPS.length - 1); apply(); });
  zoomOut.addEventListener("click", () => { index = Math.max(index - 1, 0); apply(); });
  zoomFit.addEventListener("click", () => { index = STEPS.indexOf(1); apply(); scroll.scrollTo({ top: 0 }); });
  apply();
  return { show(url) { img.src = url; index = STEPS.indexOf(1); apply(); scroll.scrollTop = 0; }, clear() { img.removeAttribute("src"); } };
}
