// Small helpers: confirm before risky actions, and keep long sends going in batches.
document.addEventListener("submit", (e) => {
  const msg = e.target.getAttribute("data-confirm");
  if (msg && !window.confirm(msg)) e.preventDefault();
});
document.addEventListener("DOMContentLoaded", () => {
  const f = document.querySelector("form[data-autosubmit]");
  if (f) setTimeout(() => f.submit(), Number(f.getAttribute("data-autosubmit")) || 800);
});
