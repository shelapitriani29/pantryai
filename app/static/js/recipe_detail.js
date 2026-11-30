document.addEventListener("DOMContentLoaded", () => {
  const { apiFetch, toast, confirmModal, escapeHtml } = window.PantryAI;
  const root = document.getElementById("recipe-detail-root");
  if (!root) return;

  const recipeId = root.dataset.recipeId;
  const recipeTitle = root.dataset.recipeTitle;

  const favBtn = document.getElementById("btn-favorite");
  const addShoppingBtn = document.getElementById("btn-add-shopping");
  const cookedBtn = document.getElementById("btn-mark-cooked");
  const similarBtn = document.getElementById("btn-similar");
  const printBtn = document.getElementById("btn-print");
  const shareBtn = document.getElementById("btn-share");
  const viewImgBtn = document.getElementById("btn-view-image");
  const regenImgBtn = document.getElementById("btn-regen-image");
  const viewImgModal = document.getElementById("view-image-modal");
  const closeViewImg = document.getElementById("close-view-image-modal");

  if (viewImgBtn && viewImgModal) {
    viewImgBtn.addEventListener("click", () => {
      document.getElementById("view-image-full").src = document.getElementById("recipe-hero-image").src;
      viewImgModal.classList.remove("hidden");
      viewImgModal.classList.add("flex");
    });
    closeViewImg.addEventListener("click", () => {
      viewImgModal.classList.add("hidden");
      viewImgModal.classList.remove("flex");
    });
  }

  if (regenImgBtn) {
    regenImgBtn.addEventListener("click", async () => {
      const hasAi = regenImgBtn.dataset.hasAi === "1";
      const endpoint = hasAi
        ? `/api/v1/recipes/${recipeId}/regenerate-image`
        : `/api/v1/recipes/${recipeId}/generate-image`;
      regenImgBtn.disabled = true;
      regenImgBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin mr-1"></i>Membuat Foto...`;
      try {
        const res = await apiFetch(endpoint, { method: "POST" });
        const imgData = res.image || {};
        if (imgData.image_url) {
          document.getElementById("recipe-hero-image").src = `${imgData.image_url}?t=${Date.now()}`;
        }
        if (res.ok) {
          regenImgBtn.dataset.hasAi = "1";
          regenImgBtn.innerHTML = `<i class="fa-solid fa-camera-retro mr-1"></i>Regenerate Image`;
          toast("Foto makanan AI berhasil dibuat dan disimpan!");
        } else {
          regenImgBtn.innerHTML = `<i class="fa-solid fa-camera-retro mr-1"></i>Generate Image Again`;
          toast(imgData.error_message || "Pembuatan foto gagal; placeholder ditampilkan.", "warning");
        }
      } catch (err) {
        regenImgBtn.innerHTML = `<i class="fa-solid fa-camera-retro mr-1"></i>Generate Image Again`;
        toast(err.message, "danger");
      } finally {
        regenImgBtn.disabled = false;
      }
    });
  }

  const subModal = document.getElementById("sub-modal");
  const subTitle = document.getElementById("sub-modal-title");
  const subBody = document.getElementById("sub-modal-body");

  document.getElementById("close-sub-modal").addEventListener("click", () => {
    subModal.classList.add("hidden");
    subModal.classList.remove("flex");
  });

  favBtn.addEventListener("click", async () => {
    try {
      const data = await apiFetch(`/api/recipes/${recipeId}/favorite`, { method: "POST" });
      const isFav = data.is_favorite;
      favBtn.dataset.fav = isFav ? "1" : "0";
      favBtn.className = isFav
        ? "inline-flex items-center gap-2 px-4 py-2.5 rounded-xl border text-xs font-semibold transition bg-rose-50 border-rose-200 text-rose-600"
        : "inline-flex items-center gap-2 px-4 py-2.5 rounded-xl border text-xs font-semibold transition bg-white border-sage-200 text-slate-700 hover:bg-sage-50";
      favBtn.innerHTML = `<i class="${isFav ? "fa-solid" : "fa-regular"} fa-heart"></i><span>${isFav ? "Tersimpan di Favorit" : "Simpan ke Favorit"}</span>`;
      toast(data.message);
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  addShoppingBtn.addEventListener("click", async () => {
    try {
      const data = await apiFetch(`/api/recipes/${recipeId}/add-to-shopping-list`, { method: "POST" });
      toast(data.message, data.added_count > 0 ? "success" : "info");
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  cookedBtn.addEventListener("click", async () => {
    const deduct = await confirmModal({
      title: "Tandai Sudah Dimasak",
      message: "Catat resep ini sebagai sudah dimasak dan kurangi stok bahan yang terpakai di pantry Anda?",
      confirmText: "Ya, Catat & Update Pantry",
      danger: false,
    });
    try {
      const data = await apiFetch(`/api/recipes/${recipeId}/cooked`, {
        method: "POST",
        body: JSON.stringify({ deduct_pantry: deduct }),
      });
      toast(data.message);
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  similarBtn.addEventListener("click", async () => {
    similarBtn.disabled = true;
    similarBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Mencari Variasi...`;
    try {
      const data = await apiFetch(`/api/recipes/${recipeId}/similar`, { method: "POST" });
      toast(`Resep serupa ditemukan: ${data.title}`);
      window.location.href = `/recipes/${data.recipe_id}`;
    } catch (err) {
      toast(err.message, "danger");
      similarBtn.disabled = false;
      similarBtn.innerHTML = `<i class="fa-solid fa-wand-magic-sparkles"></i> Generate Similar Recipe`;
    }
  });

  printBtn.addEventListener("click", () => window.print());

  shareBtn.addEventListener("click", async () => {
    const url = window.location.href;
    if (navigator.share) {
      try {
        await navigator.share({ title: recipeTitle, text: `Resep ${recipeTitle} di PantryAI`, url });
        return;
      } catch {
        // Fallback to clipboard
      }
    }
    try {
      await navigator.clipboard.writeText(url);
      toast("Tautan resep disalin ke clipboard!");
    } catch {
      toast("Salin URL dari address bar browser Anda.", "info");
    }
  });

  // Smart Ingredient Substitution
  document.querySelectorAll(".btn-substitute").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ingName = btn.dataset.ingredient;
      subTitle.textContent = `Pengganti untuk "${ingName}"`;
      subBody.innerHTML = `<div class="py-8 text-center text-sm text-slate-500"><i class="fa-solid fa-spinner fa-spin text-emerald-600 mr-2"></i>AI sedang mencari alternatif aman...</div>`;
      subModal.classList.remove("hidden");
      subModal.classList.add("flex");

      try {
        const data = await apiFetch("/api/ai/substitute", {
          method: "POST",
          body: JSON.stringify({
            recipe_title: recipeTitle,
            ingredient_name: ingName,
          }),
        });
        const subs = data.substitutions || [];
        subBody.innerHTML = subs
          .map(
            (s) => `
          <div class="p-4 rounded-xl border border-emerald-100 bg-emerald-50/40">
            <div class="flex items-center justify-between gap-2">
              <h4 class="text-sm font-bold text-slate-800">${escapeHtml(s.substitute)}</h4>
              <span class="px-2 py-0.5 rounded-full bg-white border border-emerald-200 text-emerald-700 text-[11px] font-semibold">${escapeHtml(s.ratio)}</span>
            </div>
            <p class="text-xs text-slate-600 mt-2 leading-relaxed">${escapeHtml(s.impact)}</p>
            <p class="text-[11px] text-emerald-700 font-medium mt-2"><i class="fa-solid fa-shield-check mr-1"></i>${escapeHtml(s.safety_note)}</p>
          </div>`
          )
          .join("");
      } catch (err) {
        subBody.innerHTML = `<p class="text-sm text-rose-600">${escapeHtml(err.message)}</p>`;
      }
    });
  });

  // Interactive servings scaling + nutrition/cost recalculation
  const servingsDisplay = document.getElementById("recipe-servings-display");
  const decBtn = document.getElementById("btn-servings-dec");
  const incBtn = document.getElementById("btn-servings-inc");

  async function updateServings(newServings) {
    if (newServings < 1 || newServings > 24) return;
    try {
      const data = await apiFetch(`/api/recipes/${recipeId}/scale`, {
        method: "POST",
        body: JSON.stringify({ servings: newServings }),
      });
      servingsDisplay.dataset.servings = String(data.servings);
      servingsDisplay.textContent = `${data.servings} porsi`;

      (data.ingredients || []).forEach((ing, idx) => {
        const el = document.querySelector(`.ing-qty[data-ing-index="${idx}"]`);
        if (el) el.textContent = ing.quantity;
      });

      const nut = data.nutrition_info || {};
      const mapIds = {
        "nut-calories": nut.calories,
        "nut-protein": nut.protein,
        "nut-carbs": nut.carbs,
        "nut-fat": nut.fat,
        "nut-sat-fat": nut.saturated_fat,
        "nut-fiber": nut.fiber,
        "nut-sugar": nut.sugar,
        "nut-sodium": nut.sodium,
      };
      Object.entries(mapIds).forEach(([id, val]) => {
        const el = document.getElementById(id);
        if (el && val) el.textContent = val;
      });
      const noteEl = document.getElementById("nut-note");
      if (noteEl && nut.note) noteEl.textContent = `* ${nut.note}`;

      const cost = data.cost_info || {};
      const fmtIdr = (n) => `Rp ${Number(n || 0).toLocaleString("id-ID")}`;
      const totEl = document.getElementById("cost-total-idr");
      const perEl = document.getElementById("cost-per-serving-idr");
      if (totEl) totEl.textContent = fmtIdr(cost.estimated_cost_idr);
      if (perEl) perEl.textContent = fmtIdr(cost.cost_per_serving_idr);
    } catch (err) {
      toast(err.message, "danger");
    }
  }

  if (servingsDisplay && decBtn && incBtn) {
    decBtn.addEventListener("click", () => {
      const cur = Number(servingsDisplay.dataset.servings || 2);
      if (cur > 1) updateServings(cur - 1);
    });
    incBtn.addEventListener("click", () => {
      const cur = Number(servingsDisplay.dataset.servings || 2);
      if (cur < 24) updateServings(cur + 1);
    });
  }
});
