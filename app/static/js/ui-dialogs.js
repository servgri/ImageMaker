(function () {
  function escapeHtml(value) {
    return String(value || "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[char]));
  }

  function getToastContainer() {
    let el = document.getElementById("toast-container");
    if (!el) {
      el = document.createElement("div");
      el.id = "toast-container";
      el.className = "fixed left-3 right-3 top-14 z-[80] flex max-w-sm flex-col gap-2 md:left-4 md:right-auto md:w-80";
      document.body.appendChild(el);
    }
    return el;
  }

  function showToast(type, message, href, label = "Открыть") {
    if (type !== "error" && type !== "ready") return;

    const toast = document.createElement("div");
    toast.className = "toast-item card border border-subtle bg-surface/95 p-3";
    toast.setAttribute("role", type === "error" ? "alert" : "status");
    if (type === "error") toast.classList.add("shadow-neon-magenta", "border-neon-magenta/30");
    else toast.classList.add("shadow-neon-cyan");

    const title = type === "error" ? "Ошибка" : "Готово";
    toast.innerHTML = `
      <div class="flex items-start justify-between gap-3">
        <div>
          <p class="text-xs ${type === "error" ? "text-neon-magenta" : "text-neon-cyan"} uppercase tracking-wider">${title}</p>
          <p class="mt-1 text-sm">${escapeHtml(message)}</p>
          ${href ? `<a href="${href}" class="toast-link mt-2 inline-block text-xs text-neon-cyan hover:underline">${escapeHtml(label)}</a>` : ""}
        </div>
        <button type="button" class="text-xs text-muted hover:text-white" aria-label="Закрыть">×</button>
      </div>
    `;

    toast.querySelector("button")?.addEventListener("click", () => toast.remove());
    toast.querySelector(".toast-link")?.addEventListener("click", (event) => {
      if (href?.startsWith("#generation-")) {
        event.preventDefault();
        const id = parseInt(href.replace("#generation-", ""), 10);
        document.dispatchEvent(new CustomEvent("imagestudio:open-generation", { detail: { id } }));
      }
    });

    getToastContainer().appendChild(toast);
    setTimeout(() => toast.remove(), 8000);
  }

  function showConfirm(options = {}) {
    const modal = document.getElementById("confirm-modal");
    const titleEl = document.getElementById("confirm-title");
    const messageEl = document.getElementById("confirm-message");
    const cancelBtn = document.getElementById("confirm-cancel");
    const okBtn = document.getElementById("confirm-ok");
    if (!modal || !titleEl || !messageEl || !cancelBtn || !okBtn) {
      return Promise.resolve(window.confirm(options.message || options.title || "Удалить результат?"));
    }

    titleEl.textContent = options.title || "Удалить результат?";
    messageEl.textContent = options.message || "";
    okBtn.textContent = options.confirmLabel || "Удалить";
    cancelBtn.textContent = options.cancelLabel || "Отмена";
    okBtn.className = options.destructive
      ? "btn-primary text-sm border-neon-magenta text-neon-magenta hover:shadow-neon-magenta"
      : "btn-primary text-sm";

    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
    cancelBtn.focus();

    return new Promise((resolve) => {
      const cleanup = (result) => {
        modal.classList.add("hidden");
        modal.setAttribute("aria-hidden", "true");
        cancelBtn.removeEventListener("click", onCancel);
        okBtn.removeEventListener("click", onOk);
        modal.removeEventListener("click", onBackdrop);
        document.removeEventListener("keydown", onKey);
        resolve(result);
      };
      const onCancel = () => cleanup(false);
      const onOk = () => cleanup(true);
      const onBackdrop = (e) => {
        if (e.target === modal) cleanup(false);
      };
      const onKey = (e) => {
        if (e.key === "Escape") cleanup(false);
      };

      cancelBtn.addEventListener("click", onCancel);
      okBtn.addEventListener("click", onOk);
      modal.addEventListener("click", onBackdrop);
      document.addEventListener("keydown", onKey);
    });
  }

  window.showToast = showToast;
  window.showConfirm = showConfirm;
})();
