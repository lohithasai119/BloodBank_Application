// Mobile menu toggle
const toggle = document.querySelector(".menu-toggle");
if (toggle) toggle.addEventListener("click", () => {
  const open = document.querySelector(".sidebar").classList.toggle("open");
  toggle.setAttribute("aria-expanded", open);
});

// Auto-dismiss flash messages
document.querySelectorAll(".flash").forEach((el, i) =>
  setTimeout(() => { el.style.transition = "opacity .4s"; el.style.opacity = 0; setTimeout(() => el.remove(), 400); }, 4500 + i * 400));

// Confirm destructive actions: <form data-confirm="Are you sure?">
document.querySelectorAll("form[data-confirm]").forEach(f =>
  f.addEventListener("submit", e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));
