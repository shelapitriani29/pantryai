document.addEventListener("DOMContentLoaded", () => {
  const { apiFetch, toast, confirmModal, escapeHtml } = window.PantryAI;

  const listEl = document.getElementById("pantry-list-container");
  const emptyEl = document.getElementById("pantry-empty-state");
  const searchInput = document.getElementById("pantry-search");
  const catFilter = document.getElementById("pantry-category-filter");
  const statusFilter = document.getElementById("pantry-status-filter");

  const modal = document.getElementById("pantry-modal");
  const modalTitle = document.getElementById("pantry-modal-title");
  const form = document.getElementById("pantry-form");
  const idInput = document.getElementById("pantry-item-id");
  const nameInput = document.getElementById("pantry-name");
  const qtyInput = document.getElementById("pantry-quantity");
  const unitInput = document.getElementById("pantry-unit");
  const catInput = document.getElementById("pantry-category");
  const expiryInput = document.getElementById("pantry-expiry");
  const notesInput = document.getElementById("pantry-notes");
  const lowInput = document.getElementById("pantry-low-stock");
  const dropdown = document.getElementById("autocomplete-dropdown");

  let itemsCache = [];
  let debounceTimer = null;

  function openModal(item = null) {
    if (item) {
      modalTitle.textContent = "Edit Bahan Makanan";
      idInput.value = item.id;
      nameInput.value = item.name;
      qtyInput.value = item.quantity;
      unitInput.value = item.unit;
      catInput.value = item.category;
      expiryInput.value = item.expiry_date || "";
      notesInput.value = item.notes || "";
      lowInput.checked = Boolean(item.is_low_stock);
    } else {
      modalTitle.textContent = "Tambah Bahan Makanan";
      form.reset();
      idInput.value = "";
      qtyInput.value = "1";
    }
    dropdown.classList.add("hidden");
    modal.classList.remove("hidden");
    modal.classList.add("flex");
  }

  function closeModal() {
    modal.classList.add("hidden");
    modal.classList.remove("flex");
    dropdown.classList.add("hidden");
  }

  document.getElementById("open-add-pantry-btn").addEventListener("click", () => openModal(null));
  document.getElementById("close-pantry-modal").addEventListener("click", closeModal);
  document.getElementById("cancel-pantry-modal").addEventListener("click", closeModal);

  async function loadPantry() {
    const params = new URLSearchParams({
      search: searchInput.value.trim(),
      category: catFilter.value,
      status: statusFilter.value,
    });
    try {
      const data = await apiFetch(`/api/pantry?${params.toString()}`, { method: "GET" });
      itemsCache = data.items || [];
      document.getElementById("stat-total").textContent = data.summary.total_count;
      document.getElementById("stat-expiring").textContent =
        data.summary.expiring_soon_count + data.summary.expired_count;
      document.getElementById("stat-low").textContent = data.summary.low_stock_count;
      renderItems(itemsCache);
    } catch (err) {
      toast(err.message, "danger");
    }
  }

  function renderItems(items) {
    if (!items.length) {
      listEl.innerHTML = "";
      emptyEl.classList.remove("hidden");
      return;
    }
    emptyEl.classList.add("hidden");

    listEl.innerHTML = items
      .map((item) => {
        let expiryBadge = `<span class="text-xs text-slate-400">Tanpa kedaluwarsa</span>`;
        if (item.expiry_status === "expired") {
          expiryBadge = `<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-100 text-rose-700"><i class="fa-solid fa-circle-exclamation mr-1"></i>Kedaluwarsa (${escapeHtml(item.expiry_date)})</span>`;
        } else if (item.expiry_status === "expiring_soon") {
          expiryBadge = `<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-800"><i class="fa-solid fa-clock mr-1"></i>${item.days_until_expiry} hari lagi</span>`;
        } else if (item.expiry_date) {
          expiryBadge = `<span class="px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-700">Exp: ${escapeHtml(item.expiry_date)}</span>`;
        }

        const lowBadge = item.is_low_stock
          ? `<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-orange-100 text-orange-700">Hampir Habis</span>`
          : "";

        return `
        <div class="card-premium p-4 flex flex-col justify-between gap-3">
          <div>
            <div class="flex items-start justify-between gap-2">
              <div>
                <span class="text-[11px] font-semibold uppercase tracking-wide text-sage-600">${escapeHtml(item.category)}</span>
                <h3 class="text-base font-bold text-slate-800 mt-0.5">${escapeHtml(item.name)}</h3>
              </div>
              <span class="px-2.5 py-1 rounded-xl bg-sage-50 text-slate-800 font-bold text-xs shrink-0">${item.quantity} ${escapeHtml(item.unit)}</span>
            </div>
            <div class="flex flex-wrap items-center gap-1.5 mt-2.5">
              ${expiryBadge}
              ${lowBadge}
            </div>
            ${item.notes ? `<p class="text-xs text-slate-500 mt-2"><i class="fa-regular fa-note-sticky mr-1"></i>${escapeHtml(item.notes)}</p>` : ""}
          </div>
          <div class="flex items-center justify-between pt-3 border-t border-sage-100">
            <button type="button" data-action="toggle-low" data-id="${item.id}" class="text-xs font-semibold ${item.is_low_stock ? "text-orange-600" : "text-slate-500 hover:text-orange-500"}">
              <i class="fa-solid fa-flag mr-1"></i>${item.is_low_stock ? "Batalkan Hampir Habis" : "Tandai Hampir Habis"}
            </button>
            <div class="flex items-center gap-1.5">
              <button type="button" data-action="edit" data-id="${item.id}" class="p-2 rounded-lg text-slate-500 hover:bg-sage-50 hover:text-emerald-600" title="Edit">
                <i class="fa-solid fa-pen-to-square"></i>
              </button>
              <button type="button" data-action="delete" data-id="${item.id}" class="p-2 rounded-lg text-slate-500 hover:bg-rose-50 hover:text-rose-600" title="Hapus">
                <i class="fa-solid fa-trash"></i>
              </button>
            </div>
          </div>
        </div>`;
      })
      .join("");
  }

  listEl.addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const action = btn.dataset.action;
    const item = itemsCache.find((x) => x.id === id);
    if (!item) return;

    if (action === "edit") {
      openModal(item);
    } else if (action === "toggle-low") {
      try {
        await apiFetch(`/api/pantry/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ is_low_stock: !item.is_low_stock }),
        });
        toast("Status stok diperbarui.");
        loadPantry();
      } catch (err) {
        toast(err.message, "danger");
      }
    } else if (action === "delete") {
      const ok = await confirmModal({
        title: "Hapus Bahan",
        message: `Hapus "${item.name}" dari pantry Anda?`,
        confirmText: "Hapus",
      });
      if (!ok) return;
      try {
        await apiFetch(`/api/pantry/${id}`, { method: "DELETE" });
        toast(`${item.name} dihapus.`);
        loadPantry();
      } catch (err) {
        toast(err.message, "danger");
      }
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = idInput.value;
    const payload = {
      name: nameInput.value.trim(),
      quantity: Number(qtyInput.value),
      unit: unitInput.value,
      category: catInput.value,
      expiry_date: expiryInput.value || null,
      notes: notesInput.value.trim(),
      is_low_stock: lowInput.checked,
    };
    try {
      if (id) {
        await apiFetch(`/api/pantry/${id}`, { method: "PUT", body: JSON.stringify(payload) });
        toast("Bahan makanan diperbarui.");
      } else {
        await apiFetch("/api/pantry", { method: "POST", body: JSON.stringify(payload) });
        toast("Bahan ditambahkan ke pantry.");
      }
      closeModal();
      loadPantry();
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  // Autocomplete
  nameInput.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    const q = nameInput.value.trim();
    if (q.length < 1) {
      dropdown.classList.add("hidden");
      return;
    }
    debounceTimer = setTimeout(async () => {
      try {
        const data = await apiFetch(`/api/ingredients/autocomplete?q=${encodeURIComponent(q)}`, { method: "GET" });
        const list = data.suggestions || [];
        if (!list.length) {
          dropdown.classList.add("hidden");
          return;
        }
        dropdown.innerHTML = list
          .map(
            (s) => `
          <button type="button" class="w-full text-left px-3.5 py-2 text-sm hover:bg-emerald-50 flex items-center justify-between" data-name="${escapeHtml(s.name)}" data-cat="${escapeHtml(s.category)}" data-unit="${escapeHtml(s.default_unit)}">
            <span class="font-medium text-slate-800">${escapeHtml(s.name)}</span>
            <span class="text-xs text-slate-400">${escapeHtml(s.category)}</span>
          </button>`
          )
          .join("");
        dropdown.classList.remove("hidden");
      } catch {
        dropdown.classList.add("hidden");
      }
    }, 200);
  });

  dropdown.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-name]");
    if (!btn) return;
    nameInput.value = btn.dataset.name;
    if (btn.dataset.cat) catInput.value = btn.dataset.cat;
    if (btn.dataset.unit) unitInput.value = btn.dataset.unit;
    dropdown.classList.add("hidden");
  });

  searchInput.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(loadPantry, 250);
  });
  catFilter.addEventListener("change", loadPantry);
  statusFilter.addEventListener("change", loadPantry);

  loadPantry();
});
