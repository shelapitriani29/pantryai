document.addEventListener("DOMContentLoaded", () => {
  const { apiFetch, toast, confirmModal, escapeHtml } = window.PantryAI;

  const workspace = document.getElementById("generator-workspace");
  let activeHistoryId = Number(workspace.dataset.activeHistoryId || 0);

  const historyListEl = document.getElementById("gen-history-list");
  const historySearchEl = document.getElementById("gen-history-search");
  const newGenBtn = document.getElementById("new-generation-btn");
  const historyBannerEl = document.getElementById("generator-history-banner");
  const restoredTitleEl = document.getElementById("restored-history-title");
  const restoredPromptEl = document.getElementById("restored-history-prompt");
  const restoredMetaEl = document.getElementById("restored-history-meta");

  const manualInput = document.getElementById("manual-ing-input");
  const addManualBtn = document.getElementById("add-manual-ing-btn");
  const manualTagsEl = document.getElementById("manual-ing-tags");
  const generateBtn = document.getElementById("generate-btn");
  const loadingEl = document.getElementById("generator-loading");
  const emptyEl = document.getElementById("generator-empty");
  const resultsEl = document.getElementById("generator-results");

  const servingsInput = document.getElementById("gen-servings");
  const mealTypeSelect = document.getElementById("gen-meal-type");
  const cookTimeSelect = document.getElementById("gen-cook-time");
  const difficultySelect = document.getElementById("gen-difficulty");
  const extraInput = document.getElementById("gen-extra");

  let manualIngredients = [];
  let isGenerating = false;

  // Mobile pane switcher
  document.querySelectorAll(".gen-mobile-pane-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.genPane;
      ["history", "controls", "results"].forEach((p) => {
        const el = document.getElementById(`gen-pane-${p}`);
        if (p === target) {
          el.classList.remove("hidden");
          if (p === "history") el.classList.add("flex");
        } else {
          el.classList.add("hidden");
          el.classList.remove("flex");
        }
      });
      document.querySelectorAll(".gen-mobile-pane-btn").forEach((b) => {
        b.className = b === btn
          ? "gen-mobile-pane-btn py-2 rounded-xl text-xs font-semibold btn-emerald"
          : "gen-mobile-pane-btn py-2 rounded-xl text-xs font-semibold bg-[#FFFDF9] border border-sage-200 text-slate-600";
      });
    });
  });

  document.getElementById("select-all-pantry").addEventListener("click", () => {
    document.querySelectorAll(".pantry-ing-checkbox").forEach((cb) => (cb.checked = true));
  });
  document.getElementById("clear-all-pantry").addEventListener("click", () => {
    document.querySelectorAll(".pantry-ing-checkbox").forEach((cb) => (cb.checked = false));
  });

  function renderManualTags() {
    manualTagsEl.innerHTML = manualIngredients
      .map(
        (name, idx) => `
      <span class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-orange-50 border border-orange-200 text-orange-700 text-xs font-semibold">
        ${escapeHtml(name)}
        <button type="button" data-idx="${idx}" class="hover:text-rose-600"><i class="fa-solid fa-xmark"></i></button>
      </span>`
      )
      .join("");
  }

  function addManualIngredient() {
    const raw = manualInput.value.trim();
    if (!raw) return;
    raw.split(",").forEach((part) => {
      const val = part.trim();
      if (val && !manualIngredients.some((x) => x.toLowerCase() === val.toLowerCase())) {
        manualIngredients.push(val);
      }
    });
    manualInput.value = "";
    renderManualTags();
  }

  addManualBtn.addEventListener("click", addManualIngredient);
  manualInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addManualIngredient();
    }
  });
  manualTagsEl.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-idx]");
    if (!btn) return;
    manualIngredients.splice(Number(btn.dataset.idx), 1);
    renderManualTags();
  });

  function setUrlHistoryParam(idOrNull) {
    if (!window.history || !window.history.replaceState) return;
    const url = new URL(window.location.href);
    if (idOrNull) {
      url.searchParams.set("history_id", String(idOrNull));
      url.searchParams.delete("new");
    } else {
      url.searchParams.delete("history_id");
      url.searchParams.set("new", "1");
    }
    window.history.replaceState({}, "", url.toString());
  }

  function restoreParametersToForm(params) {
    if (!params) return;
    const pantrySet = new Set((params.pantry_ingredients || []).map((x) => String(x).toLowerCase()));
    document.querySelectorAll(".pantry-ing-checkbox").forEach((cb) => {
      cb.checked = pantrySet.has(cb.value.toLowerCase());
    });
    manualIngredients = Array.isArray(params.manual_ingredients) ? [...params.manual_ingredients] : [];
    renderManualTags();
    if (params.servings) servingsInput.value = params.servings;
    if (params.meal_type) mealTypeSelect.value = params.meal_type;
    if (params.cook_time) cookTimeSelect.value = params.cook_time;
    if (params.difficulty) difficultySelect.value = params.difficulty;
    extraInput.value = params.extra_instruction || "";
  }

  async function loadHistoryList() {
    const q = historySearchEl.value.trim();
    try {
      const data = await apiFetch(`/api/v1/generator/history?q=${encodeURIComponent(q)}`, { method: "GET" });
      const items = data.history || [];
      if (!items.length) {
        historyListEl.innerHTML = `<p class="text-xs text-slate-400 text-center py-6">Belum ada riwayat generasi.</p>`;
        return;
      }

      const groups = {};
      items.forEach((item) => {
        const g = item.date_group || "Hari Ini";
        if (!groups[g]) groups[g] = [];
        groups[g].push(item);
      });

      historyListEl.innerHTML = Object.keys(groups)
        .map(
          (groupName) => `
        <div>
          <p class="px-2 mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">${escapeHtml(groupName)}</p>
          <div class="space-y-1">
            ${groups[groupName]
              .map((h) => {
                const dt = h.created_at ? new Date(h.created_at).toLocaleString("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
                return `
              <div class="group flex items-center justify-between gap-1 px-2.5 py-2 rounded-xl cursor-pointer transition ${h.id === activeHistoryId ? "bg-emerald-50 border border-emerald-200 text-emerald-800" : "hover:bg-sage-50 text-slate-700"}" data-history-id="${h.id}">
                <div class="min-w-0 flex-1">
                  <p class="text-xs font-semibold truncate">${escapeHtml(h.title)}</p>
                  <p class="text-[10px] text-slate-400 truncate">${escapeHtml(dt)} • ${h.result_count || 0} resep</p>
                </div>
                <div class="flex sm:hidden sm:group-hover:flex items-center gap-1 shrink-0">
                  <button type="button" class="gen-hist-rename p-1 text-slate-400 hover:text-emerald-700" data-id="${h.id}" data-title="${escapeHtml(h.title)}" title="Rename"><i class="fa-solid fa-pen text-[10px]"></i></button>
                  <button type="button" class="gen-hist-delete p-1 text-slate-400 hover:text-rose-600" data-id="${h.id}" title="Hapus"><i class="fa-solid fa-trash text-[10px]"></i></button>
                </div>
              </div>`;
              })
              .join("")}
          </div>
        </div>`
        )
        .join("");
    } catch {
      // Ignore quietly on initial background load
    }
  }

  async function restoreHistorySession(historyId) {
    try {
      const data = await apiFetch(`/api/v1/generator/history/${historyId}`, { method: "GET" });
      const h = data.history;
      activeHistoryId = h.id;
      setUrlHistoryParam(h.id);
      restoreParametersToForm(h.parameters);

      const dt = h.created_at ? new Date(h.created_at).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" }) : "";
      restoredTitleEl.textContent = h.title;
      restoredPromptEl.textContent = h.prompt;
      restoredMetaEl.textContent = `Dibuat: ${dt} • Status: ${h.status} • Provider: ${h.provider}`;
      historyBannerEl.classList.remove("hidden");

      emptyEl.classList.add("hidden");
      renderResults(h.results || [], h.used_fallback, h.provider);
      loadHistoryList();
    } catch (err) {
      toast(err.message, "danger");
    }
  }

  newGenBtn.addEventListener("click", () => {
    activeHistoryId = 0;
    setUrlHistoryParam(null);
    document.querySelectorAll(".pantry-ing-checkbox").forEach((cb) => (cb.checked = true));
    manualIngredients = [];
    renderManualTags();
    servingsInput.value = servingsInput.dataset.defaultServings || 2;
    mealTypeSelect.value = "Makan siang";
    cookTimeSelect.value = "15_30";
    difficultySelect.value = "Mudah";
    extraInput.value = "";
    historyBannerEl.classList.add("hidden");
    resultsEl.classList.add("hidden");
    emptyEl.classList.remove("hidden");
    loadHistoryList();
  });

  document.getElementById("reuse-prompt-btn").addEventListener("click", () => {
    extraInput.focus();
    toast("Parameter & prompt dipulihkan ke formulir. Ubah seperlunya lalu klik Generate Recipe Sekarang.", "info");
  });

  historyListEl.addEventListener("click", async (e) => {
    const ren = e.target.closest(".gen-hist-rename");
    if (ren) {
      e.stopPropagation();
      const newTitle = window.prompt("Ubah judul riwayat generator:", ren.dataset.title || "");
      if (newTitle && newTitle.trim()) {
        await apiFetch(`/api/v1/generator/history/${ren.dataset.id}`, { method: "PATCH", body: JSON.stringify({ title: newTitle.trim() }) });
        loadHistoryList();
        if (Number(ren.dataset.id) === activeHistoryId) restoredTitleEl.textContent = newTitle.trim();
      }
      return;
    }
    const del = e.target.closest(".gen-hist-delete");
    if (del) {
      e.stopPropagation();
      const ok = await confirmModal({
        title: "Hapus Riwayat Generator",
        message: "Hapus riwayat prompt dan hasil generate ini?",
        confirmText: "Hapus",
      });
      if (!ok) return;
      await apiFetch(`/api/v1/generator/history/${del.dataset.id}`, { method: "DELETE" });
      if (Number(del.dataset.id) === activeHistoryId) {
        newGenBtn.click();
      } else {
        loadHistoryList();
      }
      toast("Riwayat dihapus.");
      return;
    }
    const row = e.target.closest("[data-history-id]");
    if (row) {
      restoreHistorySession(Number(row.dataset.historyId));
    }
  });

  historySearchEl.addEventListener("input", loadHistoryList);

  generateBtn.addEventListener("click", async () => {
    if (isGenerating) return;
    const pantrySelected = Array.from(document.querySelectorAll(".pantry-ing-checkbox:checked")).map(
      (cb) => cb.value
    );
    if (!pantrySelected.length && !manualIngredients.length) {
      toast("Pilih minimal satu bahan dari pantry atau tambah bahan manual.", "warning");
      return;
    }

    isGenerating = true;
    generateBtn.disabled = true;
    generateBtn.classList.add("opacity-60");
    emptyEl.classList.add("hidden");
    historyBannerEl.classList.add("hidden");
    resultsEl.classList.add("hidden");
    loadingEl.classList.remove("hidden");

    try {
      const data = await apiFetch("/api/recipes/generate", {
        method: "POST",
        body: JSON.stringify({
          pantry_ingredients: pantrySelected,
          manual_ingredients: manualIngredients,
          servings: Number(servingsInput.value || 2),
          meal_type: mealTypeSelect.value,
          cook_time: cookTimeSelect.value,
          difficulty: difficultySelect.value,
          extra_instruction: extraInput.value.trim(),
        }),
      });

      if (data.history_id) {
        activeHistoryId = data.history_id;
        setUrlHistoryParam(data.history_id);
      }
      renderResults(data.recipes || [], data.used_fallback, data.provider);
      loadHistoryList();
      toast(`${(data.recipes || []).length} rekomendasi resep berhasil dibuat dan disimpan ke riwayat!`);
    } catch (err) {
      toast(err.message, "danger");
      emptyEl.classList.remove("hidden");
    } finally {
      loadingEl.classList.add("hidden");
      generateBtn.disabled = false;
      generateBtn.classList.remove("opacity-60");
      isGenerating = false;
    }
  });

  function renderImageStatusBadge(status) {
    if (status === "completed") {
      return `<span class="gen-img-status-badge inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-[#5C4033]/90 text-[#FFFDF9] shadow-xs"><i class="fa-solid fa-sparkles"></i> Completed</span>`;
    }
    if (status === "generating") {
      return `<span class="gen-img-status-badge inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-[#C49A6C] text-[#FFFDF9] shadow-xs"><i class="fa-solid fa-spinner fa-spin"></i> Generating</span>`;
    }
    return `<span class="gen-img-status-badge inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-[#FAF1E6] border border-[#D8BFA6] text-[#5C4033] shadow-xs"><i class="fa-solid fa-triangle-exclamation"></i> Failed</span>`;
  }

  function renderResults(recipes, usedFallback, provider = "") {
    if (!recipes.length) {
      emptyEl.classList.remove("hidden");
      return;
    }

    const provName = (provider || "").toLowerCase();
    let modeBadge = "";
    if (provName === "cloudflare") {
      modeBadge = `<div class="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 flex items-center gap-2 w-full">
           <i class="fa-solid fa-cloud text-emerald-600 shrink-0"></i>
           <span>Dihasilkan oleh <strong>Cloudflare Workers AI</strong> (Provider Utama).</span>
         </div>`;
    } else if (provName === "openrouter") {
      modeBadge = `<div class="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800 flex items-center gap-2 w-full">
           <i class="fa-solid fa-shuffle text-amber-600 shrink-0"></i>
           <span>Dihasilkan oleh <strong>OpenRouter</strong>${usedFallback ? " (Provider Alternatif)" : ""}.</span>
         </div>`;
    } else if (usedFallback) {
      modeBadge = `<div class="p-3 rounded-xl bg-sage-50 border border-sage-200 text-xs text-slate-600 flex items-center gap-2 w-full">
           <i class="fa-solid fa-database text-emerald-600 shrink-0"></i>
           <span>Menggunakan Smart Culinary Engine berbasis database.</span>
         </div>`;
    }

    const placeholderUrl = "/static/images/recipes/failed_placeholder.svg";
    const cardsHtml = recipes
      .map((r) => {
        const recipeId = Number(r.recipe_id || r.id || 0);
        const rawStatus = r.image_status || (r.image_url && r.image_url !== placeholderUrl ? "completed" : "failed");
        const imgUrl = rawStatus === "failed" || !r.image_url ? placeholderUrl : r.image_url;

        const availPills = (r.available_ingredients || [])
          .map(
            (i) =>
              `<span class="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[11px] font-medium max-w-full truncate"><i class="fa-solid fa-check mr-1"></i>${escapeHtml(i.name)}</span>`
          )
          .join("");
        const missingPills = (r.missing_ingredients || [])
          .map(
            (i) =>
              `<span class="px-2 py-0.5 rounded-full bg-orange-50 border border-orange-200 text-orange-700 text-[11px] font-medium max-w-full truncate"><i class="fa-solid fa-plus mr-1"></i>${escapeHtml(i.name)}</span>`
          )
          .join("");

        const nutr = r.nutrition_info && typeof r.nutrition_info === "object" ? r.nutrition_info : null;
        const nutrBadges = nutr
          ? `<div class="mt-2.5 p-2.5 rounded-xl bg-[#F8F3EC] border border-[#D8BFA6]/70">
               <p class="text-[10px] font-bold uppercase tracking-wider text-[#5C4033] mb-1.5">Estimasi Nilai Gizi per Porsi</p>
               <div class="grid grid-cols-2 sm:grid-cols-4 gap-1.5 text-[11px]">
                 <div class="px-2 py-1 rounded-lg bg-[#FFFDF9] border border-[#D8BFA6]/50"><span class="text-slate-400 block text-[10px]">Kalori</span><strong class="text-slate-800">${escapeHtml(nutr.calories || "-")}</strong></div>
                 <div class="px-2 py-1 rounded-lg bg-[#FFFDF9] border border-[#D8BFA6]/50"><span class="text-slate-400 block text-[10px]">Protein</span><strong class="text-slate-800">${escapeHtml(nutr.protein || "-")}</strong></div>
                 <div class="px-2 py-1 rounded-lg bg-[#FFFDF9] border border-[#D8BFA6]/50"><span class="text-slate-400 block text-[10px]">Karbohidrat</span><strong class="text-slate-800">${escapeHtml(nutr.carbs || "-")}</strong></div>
                 <div class="px-2 py-1 rounded-lg bg-[#FFFDF9] border border-[#D8BFA6]/50"><span class="text-slate-400 block text-[10px]">Lemak</span><strong class="text-slate-800">${escapeHtml(nutr.fat || "-")}</strong></div>
               </div>
             </div>`
          : "";

        return `
        <article class="card-premium card-hover recipe-gen-card" data-recipe-id="${recipeId}" data-image-status="${escapeHtml(rawStatus)}">
          <div class="recipe-gen-card-media">
            <img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(r.title)}" loading="lazy" class="gen-card-img" data-recipe-id="${recipeId}">
            <span class="absolute top-2.5 left-2.5 px-2.5 py-1 rounded-full text-[11px] font-bold bg-[#FFFDF9]/95 text-emerald-700 shadow-xs">
              ${Number(r.match_percentage || 0)}% Cocok
            </span>
            <div class="gen-img-status-wrap absolute bottom-2.5 left-2.5">
              ${renderImageStatusBadge(rawStatus)}
            </div>
          </div>
          <div class="recipe-gen-card-body">
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-x-2.5 gap-y-1 mb-1.5">
                <span class="px-2 py-0.5 rounded-md bg-orange-50 border border-orange-200 text-orange-700 text-[11px] font-bold">${escapeHtml(r.meal_type)}</span>
                <span class="text-xs text-slate-500 whitespace-nowrap"><i class="fa-regular fa-clock mr-1 text-emerald-600"></i>${Number(r.total_time_minutes || 0)} mnt</span>
                <span class="text-xs text-slate-500 whitespace-nowrap"><i class="fa-solid fa-signal mr-1 text-orange-600"></i>${escapeHtml(r.difficulty)}</span>
                <span class="text-xs text-slate-500 whitespace-nowrap"><i class="fa-solid fa-user-group mr-1"></i>${Number(r.servings || 1)} porsi</span>
              </div>
              <h3 class="text-base font-bold text-slate-800 leading-snug break-words">${escapeHtml(r.title)}</h3>
              <p class="text-xs text-slate-500 mt-1 line-clamp-2 break-words">${escapeHtml(r.description)}</p>

              ${nutrBadges}

              <div class="mt-2.5 space-y-1.5">
                ${availPills ? `<div class="flex flex-wrap items-center gap-1"><span class="text-[11px] font-semibold text-slate-500 mr-1">Tersedia:</span>${availPills}</div>` : ""}
                ${missingPills ? `<div class="flex flex-wrap items-center gap-1"><span class="text-[11px] font-semibold text-slate-500 mr-1">Perlu ditambah:</span>${missingPills}</div>` : `<p class="text-[11px] font-semibold text-emerald-600"><i class="fa-solid fa-circle-check mr-1"></i>Semua bahan tersedia di pantry!</p>`}
              </div>
            </div>

            <div class="pt-2.5 border-t border-sage-100 flex flex-wrap items-center justify-between gap-2">
              <button type="button" class="btn-regen-card-img inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-sage-200 bg-[#F8F3EC] hover:bg-[#EFE5D8] text-[11px] font-semibold text-[#5C4033] transition" data-recipe-id="${recipeId}">
                <i class="fa-solid fa-camera-retro"></i>
                <span>${rawStatus === "completed" ? "Regenerate Image" : "Generate Image Again"}</span>
              </button>
              <a href="/recipes/${recipeId}" class="inline-flex items-center gap-2 px-4 py-2 rounded-xl btn-emerald text-xs font-semibold shrink-0">
                Lihat Detail Resep <i class="fa-solid fa-arrow-right"></i>
              </a>
            </div>
          </div>
        </article>`;
      })
      .join("");

    resultsEl.innerHTML = modeBadge + cardsHtml;
    resultsEl.classList.remove("hidden");

    // Verify rendered images actually decode cleanly; mark failed + show placeholder if broken
    resultsEl.querySelectorAll(".gen-card-img").forEach((imgEl) => {
      imgEl.addEventListener("error", () => {
        if (imgEl.dataset.fallbackApplied === "1") return;
        imgEl.dataset.fallbackApplied = "1";
        imgEl.src = placeholderUrl;
        const card = imgEl.closest(".recipe-gen-card");
        if (card) {
          card.dataset.imageStatus = "failed";
          const wrap = card.querySelector(".gen-img-status-wrap");
          if (wrap) wrap.innerHTML = renderImageStatusBadge("failed");
          const btnSpan = card.querySelector(".btn-regen-card-img span");
          if (btnSpan) btnSpan.textContent = "Generate Image Again";
        }
      });
    });
  }

  resultsEl.addEventListener("click", async (e) => {
    const btn = e.target.closest(".btn-regen-card-img");
    if (!btn) return;
    const recipeId = Number(btn.dataset.recipeId || 0);
    if (!recipeId) return;
    const card = btn.closest(".recipe-gen-card");
    const statusWrap = card ? card.querySelector(".gen-img-status-wrap") : null;
    const imgEl = card ? card.querySelector(".gen-card-img") : null;
    const labelEl = btn.querySelector("span");

    btn.disabled = true;
    btn.classList.add("opacity-60");
    if (card) card.dataset.imageStatus = "generating";
    if (statusWrap) statusWrap.innerHTML = renderImageStatusBadge("generating");
    if (labelEl) labelEl.textContent = "Generating...";

    try {
      const data = await apiFetch(`/api/v1/recipes/${recipeId}/regenerate-image`, { method: "POST" });
      const imgObj = data.image || {};
      if (data.ok && imgObj.generation_status === "completed" && imgObj.image_url) {
        if (imgEl) {
          imgEl.dataset.fallbackApplied = "0";
          imgEl.src = `${imgObj.image_url}?t=${Date.now()}`;
        }
        if (card) card.dataset.imageStatus = "completed";
        if (statusWrap) statusWrap.innerHTML = renderImageStatusBadge("completed");
        if (labelEl) labelEl.textContent = "Regenerate Image";
        toast("Foto makanan unik berhasil dibuat untuk resep ini.");
      } else {
        if (imgEl) imgEl.src = "/static/images/recipes/failed_placeholder.svg";
        if (card) card.dataset.imageStatus = "failed";
        if (statusWrap) statusWrap.innerHTML = renderImageStatusBadge("failed");
        if (labelEl) labelEl.textContent = "Generate Image Again";
        toast((imgObj && imgObj.error_message) || "Gagal membuat gambar makanan.", "warning");
      }
    } catch (err) {
      if (card) card.dataset.imageStatus = "failed";
      if (statusWrap) statusWrap.innerHTML = renderImageStatusBadge("failed");
      if (labelEl) labelEl.textContent = "Generate Image Again";
      toast(err.message || "Gagal membuat gambar makanan.", "danger");
    } finally {
      btn.disabled = false;
      btn.classList.remove("opacity-60");
    }
  });

  // Initial load & restore
  if (activeHistoryId) {
    restoreHistorySession(activeHistoryId);
  } else {
    loadHistoryList();
  }
});
