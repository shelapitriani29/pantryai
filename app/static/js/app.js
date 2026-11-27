// PantryAI Global JS Helpers: CSRF Fetch, Toasts, Confirm Modal, Mobile Drawer, PWA

window.PantryAI = (() => {
  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  async function apiFetch(url, options = {}) {
    const headers = Object.assign(
      {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken(),
      },
      options.headers || {}
    );
    const resp = await fetch(url, Object.assign({}, options, { headers }));
    let data = {};
    try {
      data = await resp.json();
    } catch {
      data = { ok: resp.ok };
    }
    if (!resp.ok || data.ok === false) {
      const msg = data.error || `Permintaan gagal (${resp.status})`;
      throw new Error(msg);
    }
    return data;
  }

  function toast(message, type = "success") {
    const container = document.getElementById("toast-container");
    if (!container) return;

    const palette = {
      success: "bg-emerald-600 text-white",
      danger: "bg-rose-600 text-white",
      error: "bg-rose-600 text-white",
      warning: "bg-orange-500 text-white",
      info: "bg-slate-800 text-white",
    };
    const iconMap = {
      success: "fa-circle-check",
      danger: "fa-circle-exclamation",
      error: "fa-circle-exclamation",
      warning: "fa-triangle-exclamation",
      info: "fa-circle-info",
    };

    const el = document.createElement("div");
    el.className = `toast-enter flex items-center gap-3 px-4 py-3 rounded-xl shadow-xl text-sm font-medium max-w-sm ${palette[type] || palette.info}`;
    el.innerHTML = `<i class="fa-solid ${iconMap[type] || iconMap.info}"></i><span class="flex-1"></span><button type="button" class="opacity-80 hover:opacity-100"><i class="fa-solid fa-xmark"></i></button>`;
    el.querySelector("span").textContent = message;
    el.querySelector("button").addEventListener("click", () => el.remove());

    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 0.25s ease";
      setTimeout(() => el.remove(), 250);
    }, 4000);
  }

  function confirmModal({ title = "Konfirmasi", message = "Lanjutkan tindakan ini?", confirmText = "Ya, Lanjutkan", danger = true }) {
    return new Promise((resolve) => {
      const modal = document.getElementById("global-confirm-modal");
      if (!modal) return resolve(window.confirm(message));
      const titleEl = document.getElementById("confirm-modal-title");
      const msgEl = document.getElementById("confirm-modal-message");
      const okBtn = document.getElementById("confirm-modal-ok");
      const cancelBtn = document.getElementById("confirm-modal-cancel");

      titleEl.textContent = title;
      msgEl.textContent = message;
      okBtn.textContent = confirmText;
      okBtn.className = danger
        ? "px-4 py-2 rounded-xl text-sm font-semibold bg-rose-600 hover:bg-rose-700 text-white transition"
        : "px-4 py-2 rounded-xl text-sm font-semibold btn-emerald transition";

      modal.classList.remove("hidden");
      modal.classList.add("flex");

      const cleanup = (result) => {
        modal.classList.add("hidden");
        modal.classList.remove("flex");
        okBtn.removeEventListener("click", onOk);
        cancelBtn.removeEventListener("click", onCancel);
        resolve(result);
      };
      const onOk = () => cleanup(true);
      const onCancel = () => cleanup(false);

      okBtn.addEventListener("click", onOk);
      cancelBtn.addEventListener("click", onCancel);
    });
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str == null ? "" : String(str);
    return div.innerHTML;
  }

  // Mobile menu drawer
  document.addEventListener("DOMContentLoaded", () => {
    const menuBtn = document.getElementById("mobile-menu-open");
    const closeBtn = document.getElementById("mobile-menu-close");
    const drawer = document.getElementById("mobile-drawer");
    const backdrop = document.getElementById("mobile-drawer-backdrop");

    function toggleDrawer(show) {
      if (!drawer) return;
      if (show) {
        drawer.classList.remove("hidden");
      } else {
        drawer.classList.add("hidden");
      }
    }

    if (menuBtn) menuBtn.addEventListener("click", () => toggleDrawer(true));
    if (closeBtn) closeBtn.addEventListener("click", () => toggleDrawer(false));
    if (backdrop) backdrop.addEventListener("click", () => toggleDrawer(false));

    // Register PWA Service Worker
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }

    // PWA Install Prompt
    let deferredPrompt = null;
    const banner = document.getElementById("pwa-install-banner");
    const installBtn = document.getElementById("pwa-install-btn");
    const dismissBtn = document.getElementById("pwa-dismiss-btn");

    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      deferredPrompt = e;
      if (banner && !localStorage.getItem("pantryai_pwa_dismissed")) {
        banner.classList.remove("hidden");
      }
    });

    if (installBtn) {
      installBtn.addEventListener("click", async () => {
        if (!deferredPrompt) return;
        deferredPrompt.prompt();
        await deferredPrompt.userChoice;
        deferredPrompt = null;
        if (banner) banner.classList.add("hidden");
      });
    }

    if (dismissBtn) {
      dismissBtn.addEventListener("click", () => {
        localStorage.setItem("pantryai_pwa_dismissed", "1");
        if (banner) banner.classList.add("hidden");
      });
    }
  });

  return { apiFetch, toast, confirmModal, escapeHtml, getCsrfToken };
})();
