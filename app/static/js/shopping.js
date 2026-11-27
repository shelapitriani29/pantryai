document.addEventListener("DOMContentLoaded", () => {
  const { apiFetch, toast, escapeHtml } = window.PantryAI;

  const container = document.getElementById("shopping-groups-container");
  const emptyEl = document.getElementById("shopping-empty");
  const banner = document.getElementById("pantry-match-banner");
  const matchText = document.getElementById("pantry-match-text");
  const progressText = document.getElementById("shopping-progress-text");

  async function loadShoppingList() {
    try {
      const data = await apiFetch("/api/shopping-list", { method: "GET" });
      renderShoppingList(data);
    } catch (err) {
      toast(err.message, "danger");
    }
  }

  function renderShoppingList(data) {
    const groups = data.grouped_items || {};
    const matches = data.in_pantry_matches || [];
    const total = data.total_count || 0;
    const purchased = data.purchased_count || 0;

    progressText.textContent = `${purchased} dari ${total} item sudah dibeli`;

    if (matches.length > 0) {
      const names = matches.slice(0, 3).map((m) => m.name).join(", ");
      matchText.textContent = `${matches.length} item (${names}${matches.length > 3 ? ", ..." : ""}) sudah tersedia di pantry Anda.`;
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }

    const categoryKeys = Object.keys(groups);
    if (!categoryKeys.length) {
      container.innerHTML = "";
      emptyEl.classList.remove("hidden");
      return;
    }
    emptyEl.classList.add("hidden");

    container.innerHTML = categoryKeys
      .map((cat) => {
        const itemsHtml = groups[cat]
          .map(
            (item) => `
          <div class="flex flex-wrap sm:flex-nowrap items-center justify-between gap-3 p-3.5 rounded-xl border ${item.is_purchased ? "bg-slate-50 border-slate-200 opacity-70" : "bg-white border-sage-100"}">
            <label class="flex items-center gap-3 flex-1 min-w-0 cursor-pointer">
              <input type="checkbox" class="shop-toggle w-4 h-4 rounded text-emerald-600 focus:ring-emerald-500" data-id="${item.id}" ${item.is_purchased ? "checked" : ""}>
              <div class="min-w-0">
                <p class="text-sm font-semibold ${item.is_purchased ? "line-through text-slate-400" : "text-slate-800"} truncate">${escapeHtml(item.name)}</p>
                ${item.already_in_pantry ? `<span class="text-[11px] font-semibold text-emerald-600"><i class="fa-solid fa-check-double mr-1"></i>Sudah tersedia di Pantry</span>` : ""}
              </div>
            </label>
            <div class="flex items-center gap-2">
              <input type="number" step="0.1" min="0.1" value="${item.quantity}" data-id="${item.id}" class="shop-qty-edit w-20 px-2.5 py-1 rounded-lg border border-sage-200 text-xs font-semibold text-center">
              <span class="text-xs text-slate-500 min-w-[3.5rem]">${escapeHtml(item.unit)}</span>
              <button type="button" class="shop-del p-2 rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-600" data-id="${item.id}" title="Hapus">
                <i class="fa-solid fa-trash"></i>
              </button>
            </div>
          </div>`
          )
          .join("");

        return `
        <div class="card-premium p-5">
          <div class="flex items-center justify-between mb-3">
            <h3 class="text-sm font-bold uppercase tracking-wider text-emerald-700">${escapeHtml(cat)}</h3>
            <span class="text-xs font-semibold text-slate-400">${groups[cat].length} item</span>
          </div>
          <div class="space-y-2">${itemsHtml}</div>
        </div>`;
      })
      .join("");
  }

  document.getElementById("shopping-add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/api/shopping-list", {
        method: "POST",
        body: JSON.stringify({
          name: document.getElementById("shop-name").value.trim(),
          quantity: Number(document.getElementById("shop-qty").value),
          unit: document.getElementById("shop-unit").value,
          category: document.getElementById("shop-category").value,
        }),
      });
      e.target.reset();
      document.getElementById("shop-qty").value = "1";
      toast("Item ditambahkan ke daftar belanja.");
      loadShoppingList();
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  container.addEventListener("change", async (e) => {
    if (e.target.classList.contains("shop-toggle")) {
      const id = e.target.dataset.id;
      try {
        await apiFetch(`/api/shopping-list/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ is_purchased: e.target.checked }),
        });
        loadShoppingList();
      } catch (err) {
        toast(err.message, "danger");
      }
    } else if (e.target.classList.contains("shop-qty-edit")) {
      const id = e.target.dataset.id;
      try {
        await apiFetch(`/api/shopping-list/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ quantity: Number(e.target.value) }),
        });
        toast("Jumlah diperbarui.");
      } catch (err) {
        toast(err.message, "danger");
      }
    }
  });

  container.addEventListener("click", async (e) => {
    const delBtn = e.target.closest(".shop-del");
    if (!delBtn) return;
    try {
      await apiFetch(`/api/shopping-list/${delBtn.dataset.id}`, { method: "DELETE" });
      toast("Item dihapus.");
      loadShoppingList();
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  document.getElementById("mark-matches-btn").addEventListener("click", async () => {
    try {
      const data = await apiFetch("/api/shopping-list/mark-pantry-matches", { method: "POST" });
      toast(data.message);
      loadShoppingList();
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  document.getElementById("move-to-pantry-btn").addEventListener("click", async () => {
    try {
      const data = await apiFetch("/api/shopping-list/move-purchased-to-pantry", { method: "POST" });
      toast(data.message, data.moved_count > 0 ? "success" : "info");
      loadShoppingList();
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  loadShoppingList();
});
