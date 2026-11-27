document.addEventListener("DOMContentLoaded", () => {
  const { apiFetch, toast, confirmModal, escapeHtml } = window.PantryAI;

  const workspace = document.getElementById("ai-chat-workspace");
  let activeConvId = Number(workspace.dataset.activeConvId || 0);
  const initialQuery = (workspace.dataset.initialQuery || "").trim();

  const convListEl = document.getElementById("conv-list-container");
  const convSearchEl = document.getElementById("conv-search-input");
  const showArchivedEl = document.getElementById("conv-show-archived");
  const activeTitleEl = document.getElementById("active-conv-title");
  const messagesEl = document.getElementById("ai-chat-messages");
  const chatForm = document.getElementById("ai-chat-form");
  const chatInput = document.getElementById("ai-chat-input");
  const sendBtn = document.getElementById("ai-chat-send");

  const emptyCard = document.getElementById("ai-chat-breakdown-empty");
  const breakdownCard = document.getElementById("ai-chat-breakdown-card");
  const recipeCountBadge = document.getElementById("chat-recipe-count-badge");
  const recipeSelectorEl = document.getElementById("chat-recipe-selector");
  const recipeImgEl = document.getElementById("chat-recipe-img");
  const imgStatusEl = document.getElementById("chat-img-status");
  const dishTitleEl = document.getElementById("chat-dish-title");
  const dishDescEl = document.getElementById("chat-dish-desc");
  const dishServingsEl = document.getElementById("chat-dish-servings");
  const openRecipeLinkEl = document.getElementById("chat-open-recipe-link");
  const totalPriceEl = document.getElementById("chat-total-price");
  const missingPriceEl = document.getElementById("chat-missing-price");
  const costPerServingEl = document.getElementById("chat-cost-per-serving");
  const missingPerServingEl = document.getElementById("chat-missing-per-serving");
  const ingredientsEl = document.getElementById("chat-ingredients-list");
  const stepsWrapEl = document.getElementById("chat-steps-wrap");
  const stepsListEl = document.getElementById("chat-steps-list");
  const tipsWrapEl = document.getElementById("chat-tips-wrap");
  const tipsListEl = document.getElementById("chat-tips-list");
  const priceNoteEl = document.getElementById("chat-price-note");

  let conversationRecipes = [];
  let selectedChatRecipe = null;

  function formatIdr(num) {
    return "Rp " + Number(num || 0).toLocaleString("id-ID");
  }

  // Mobile pane switcher
  document.querySelectorAll(".mobile-pane-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.mobilePane;
      ["history", "chat", "details"].forEach((p) => {
        const el = document.getElementById(`pane-${p}`);
        if (p === target) {
          el.classList.remove("hidden");
          el.classList.add("flex");
        } else {
          el.classList.add("hidden");
          el.classList.remove("flex");
        }
      });
      document.querySelectorAll(".mobile-pane-btn").forEach((b) => {
        b.className = b === btn
          ? "mobile-pane-btn py-2 rounded-xl text-xs font-semibold btn-emerald"
          : "mobile-pane-btn py-2 rounded-xl text-xs font-semibold bg-white border border-sage-200 text-slate-600";
      });
    });
  });

  async function loadConversations() {
    const q = convSearchEl.value.trim();
    const archived = showArchivedEl.checked ? "1" : "0";
    const data = await apiFetch(`/api/v1/chat/conversations?q=${encodeURIComponent(q)}&archived=${archived}`, { method: "GET" });
    const convs = data.conversations || [];

    const groups = {};
    convs.forEach((c) => {
      const g = c.date_group || "Hari Ini";
      if (!groups[g]) groups[g] = [];
      groups[g].push(c);
    });

    if (!convs.length) {
      convListEl.innerHTML = `<p class="text-xs text-slate-400 text-center py-6">Tidak ada percakapan.</p>`;
      return;
    }

    convListEl.innerHTML = Object.keys(groups)
      .map(
        (groupName) => `
      <div>
        <p class="px-2 mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">${escapeHtml(groupName)}</p>
        <div class="space-y-1">
          ${groups[groupName]
            .map((c) => {
              const dt = c.last_message_at ? new Date(c.last_message_at).toLocaleString("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
              return `
            <div class="group flex items-center justify-between gap-1 px-2.5 py-2 rounded-xl cursor-pointer transition ${c.id === activeConvId ? "bg-emerald-50 border border-emerald-200 text-emerald-800" : "hover:bg-sage-50 text-slate-700"}" data-conv-id="${c.id}">
              <div class="min-w-0 flex-1">
                <p class="conv-select text-xs font-medium truncate">${escapeHtml(c.title)}</p>
                ${dt ? `<p class="text-[10px] text-slate-400 truncate">${escapeHtml(dt)}</p>` : ""}
              </div>
              <div class="flex sm:hidden sm:group-hover:flex items-center gap-1 shrink-0">
                <button type="button" class="conv-rename p-1 text-slate-400 hover:text-emerald-600" data-id="${c.id}" data-title="${escapeHtml(c.title)}" title="Rename"><i class="fa-solid fa-pen text-[10px]"></i></button>
                <button type="button" class="conv-archive p-1 text-slate-400 hover:text-amber-600" data-id="${c.id}" data-status="${c.status}" title="Arsipkan"><i class="fa-solid fa-box-archive text-[10px]"></i></button>
                <button type="button" class="conv-delete p-1 text-slate-400 hover:text-rose-600" data-id="${c.id}" title="Hapus"><i class="fa-solid fa-trash text-[10px]"></i></button>
              </div>
            </div>`;
            })
            .join("")}
        </div>
      </div>`
      )
      .join("");
  }

  async function loadConversationState(convId) {
    activeConvId = convId;
    if (window.history && window.history.replaceState) {
      const url = new URL(window.location.href);
      url.searchParams.set("conversation_id", String(convId));
      window.history.replaceState({}, "", url.toString());
    }
    const data = await apiFetch(`/api/v1/chat/conversations/${convId}`, { method: "GET" });
    activeTitleEl.textContent = data.conversation.title || "Percakapan";
    renderMessages(data.messages || [], data.pending_actions || []);
    conversationRecipes = data.recipes || [];
    renderRightPanel(data.latest_recipe || (conversationRecipes.length ? conversationRecipes[conversationRecipes.length - 1] : null));
    loadConversations();
  }

  function renderMessages(messages, pendingActions) {
    if (!messages.length) {
      messagesEl.innerHTML = `
      <div class="flex gap-3">
        <div class="w-8 h-8 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center shrink-0"><i class="fa-solid fa-robot text-sm"></i></div>
        <div class="bg-sage-50 border border-sage-100 rounded-2xl rounded-tl-xs px-4 py-3 text-sm text-slate-700 max-w-xl">
          <p class="font-semibold text-slate-800 mb-1">Halo! Saya PantryAI Chef Agent.</p>
          <p class="text-xs text-slate-600">Anda bisa meminta resep + foto + estimasi biaya, menambah atau mengubah stok pantry, membuat meal plan, hingga mengisi daftar belanja.</p>
        </div>
      </div>`;
      return;
    }

    const pendingMap = {};
    pendingActions.forEach((p) => (pendingMap[p.id] = p));

    messagesEl.innerHTML = messages
      .map((m) => {
        if (m.role === "user") {
          return `<div class="flex justify-end"><div class="bg-emerald-600 text-white rounded-2xl rounded-tr-xs px-4 py-2.5 text-sm max-w-md shadow-xs">${escapeHtml(m.content)}</div></div>`;
        }
        const meta = m.metadata || {};
        const tools = (meta.executed_tools || [])
          .map((t) => `<span class="px-2 py-0.5 rounded-full bg-white border border-sage-200 text-[10px] font-semibold text-emerald-700"><i class="fa-solid fa-bolt mr-1"></i>${escapeHtml(t)}</span>`)
          .join("");
        const pendingObj = meta.pending_action_id ? pendingMap[meta.pending_action_id] : null;
        const confirmHtml = pendingObj
          ? `<div class="mt-2.5 p-3 rounded-xl bg-amber-50 border border-amber-200 space-y-2">
               <p class="text-xs font-bold text-amber-900"><i class="fa-solid fa-shield-halved mr-1"></i>Konfirmasi Diperlukan</p>
               <p class="text-xs text-amber-800">${escapeHtml(pendingObj.preview_summary)}</p>
               <div class="flex gap-2">
                 <button type="button" class="action-confirm-btn px-3 py-1.5 rounded-lg btn-emerald text-xs font-semibold" data-action-id="${pendingObj.id}">Konfirmasi</button>
                 <button type="button" class="action-cancel-btn px-3 py-1.5 rounded-lg bg-white border border-slate-200 text-slate-700 text-xs font-semibold" data-action-id="${pendingObj.id}">Batal</button>
               </div>
             </div>`
          : "";

        return `
        <div class="flex gap-3">
          <div class="w-8 h-8 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center shrink-0"><i class="fa-solid fa-robot text-sm"></i></div>
          <div class="bg-sage-50 border border-sage-100 rounded-2xl rounded-tl-xs px-4 py-3 text-sm text-slate-700 max-w-xl space-y-2">
            <div class="whitespace-pre-line text-xs sm:text-sm leading-relaxed">${escapeHtml(m.content)}</div>
            ${tools ? `<div class="flex flex-wrap gap-1 pt-1">${tools}</div>` : ""}
            ${confirmHtml}
          </div>
        </div>`;
      })
      .join("");
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function renderRightPanel(recipe) {
    selectedChatRecipe = recipe;
    recipeCountBadge.textContent = `${conversationRecipes.length} resep`;

    if (!recipe) {
      emptyCard.classList.remove("hidden");
      breakdownCard.classList.add("hidden");
      return;
    }

    emptyCard.classList.add("hidden");
    breakdownCard.classList.remove("hidden");

    if (conversationRecipes.length > 1) {
      recipeSelectorEl.innerHTML = conversationRecipes
        .map(
          (r) =>
            `<button type="button" class="select-chat-recipe px-2.5 py-1 rounded-full text-[11px] font-semibold transition ${r.id === recipe.id ? "btn-emerald" : "bg-sage-50 border border-sage-200 text-slate-600"}" data-chat-recipe-id="${r.id}">${escapeHtml(r.recipe_name)}</button>`
        )
        .join("");
    } else {
      recipeSelectorEl.innerHTML = "";
    }

    const img = recipe.image || {};
    recipeImgEl.src = img.image_url || "/static/images/recipes/default_dish.png";
    imgStatusEl.textContent = img.generation_status === "completed" ? "AI Food Photo" : "Placeholder";
    document.getElementById("chat-regen-img-btn").innerHTML =
      img.generation_status === "completed"
        ? `<i class="fa-solid fa-camera-retro mr-1"></i>Regenerate`
        : `<i class="fa-solid fa-camera-retro mr-1"></i>Generate Again`;

    dishTitleEl.textContent = recipe.recipe_name;
    dishDescEl.textContent = (recipe.snapshot && recipe.snapshot.description) || "";
    dishServingsEl.textContent = `${recipe.servings} porsi`;
    if (recipe.recipe_id) {
      openRecipeLinkEl.href = `/recipes/${recipe.recipe_id}`;
      openRecipeLinkEl.classList.remove("hidden");
    } else {
      openRecipeLinkEl.classList.add("hidden");
    }

    totalPriceEl.textContent = formatIdr(recipe.total_estimated_cost);
    missingPriceEl.textContent = formatIdr(recipe.missing_ingredients_cost);
    costPerServingEl.textContent = formatIdr(recipe.cost_per_serving);
    missingPerServingEl.textContent = formatIdr(recipe.missing_cost_per_serving);
    priceNoteEl.textContent = (recipe.snapshot && recipe.snapshot.price_note) || "";

    const ings = recipe.ingredients || [];
    ingredientsEl.innerHTML = `
      <div class="overflow-x-auto rounded-xl border border-sage-100">
        <table class="w-full text-[11px] text-left">
          <thead class="bg-sage-50 text-slate-500 uppercase">
            <tr>
              <th class="py-2 px-2.5">Bahan</th>
              <th class="py-2 px-2 text-right">Butuh</th>
              <th class="py-2 px-2 text-right">Pantry</th>
              <th class="py-2 px-2">Status</th>
              <th class="py-2 px-2.5 text-right">Est. Harga</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-sage-100 bg-[#FFFDF9]">
            ${ings
              .map((ing) => {
                const st = ing.pantry_status || (ing.in_pantry ? "available" : "missing");
                const badgeCls =
                  st === "available"
                    ? "bg-emerald-100 text-emerald-800"
                    : st === "partial"
                      ? "bg-amber-100 text-amber-800"
                      : "bg-orange-100 text-orange-700";
                const statusTxt =
                  ing.status_label ||
                  (st === "available"
                    ? "Tersedia"
                    : st === "partial"
                      ? `Kurang ${ing.need_to_buy_qty} ${ing.unit}`
                      : "Perlu dibeli");
                const stockQty = ing.pantry_stock_qty != null ? ing.pantry_stock_qty : (ing.in_pantry ? ing.quantity : 0);
                return `
                <tr>
                  <td class="py-2 px-2.5 font-semibold text-slate-800">${escapeHtml(ing.name)}</td>
                  <td class="py-2 px-2 text-right text-slate-600 whitespace-nowrap">${ing.quantity} ${escapeHtml(ing.unit)}</td>
                  <td class="py-2 px-2 text-right text-slate-500 whitespace-nowrap">${stockQty} ${escapeHtml(ing.pantry_unit || ing.unit)}</td>
                  <td class="py-2 px-2"><span class="inline-block px-1.5 py-0.5 rounded-full text-[10px] font-bold ${badgeCls}">${escapeHtml(statusTxt)}</span></td>
                  <td class="py-2 px-2.5 text-right font-bold text-slate-700 whitespace-nowrap">${formatIdr(ing.estimated_price_idr)}</td>
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>`;

    const steps = recipe.steps || [];
    if (steps.length) {
      stepsWrapEl.classList.remove("hidden");
      stepsListEl.innerHTML = steps.map((s) => `<li>${escapeHtml(s.instruction)}</li>`).join("");
    } else {
      stepsWrapEl.classList.add("hidden");
    }

    const tips = recipe.tips || [];
    if (tips.length) {
      tipsWrapEl.classList.remove("hidden");
      tipsListEl.innerHTML = tips.map((t) => `<li>${escapeHtml(t)}</li>`).join("");
    } else {
      tipsWrapEl.classList.add("hidden");
    }
  }

  async function sendMessage(text) {
    const msg = text.trim();
    if (!msg) return;
    if (!activeConvId) {
      const created = await apiFetch("/api/v1/chat/conversations", { method: "POST", body: JSON.stringify({}) });
      activeConvId = created.conversation.id;
    }

    const userBubble = document.createElement("div");
    userBubble.className = "flex justify-end";
    userBubble.innerHTML = `<div class="bg-emerald-600 text-white rounded-2xl rounded-tr-xs px-4 py-2.5 text-sm max-w-md">${escapeHtml(msg)}</div>`;
    messagesEl.appendChild(userBubble);

    const typing = document.createElement("div");
    typing.id = "ai-typing-indicator";
    typing.className = "flex gap-3";
    typing.innerHTML = `<div class="w-8 h-8 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center"><i class="fa-solid fa-robot text-sm"></i></div><div class="bg-sage-50 border border-sage-100 rounded-2xl px-4 py-3 text-xs text-slate-500"><i class="fa-solid fa-spinner fa-spin text-emerald-600 mr-2"></i>AI Agent sedang memproses...</div>`;
    messagesEl.appendChild(typing);
    messagesEl.scrollTop = messagesEl.scrollHeight;

    chatInput.value = "";
    sendBtn.disabled = true;
    const reqId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    try {
      await apiFetch(`/api/v1/chat/conversations/${activeConvId}/messages`, {
        method: "POST",
        body: JSON.stringify({ message: msg, request_id: reqId }),
      });
      await loadConversationState(activeConvId);
    } catch (err) {
      toast(err.message, "danger");
      const t = document.getElementById("ai-typing-indicator");
      if (t) t.remove();
    } finally {
      sendBtn.disabled = false;
      chatInput.focus();
    }
  }

  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(chatInput.value);
  });

  document.querySelectorAll(".quick-chat-prompt").forEach((btn) => {
    btn.addEventListener("click", () => sendMessage(btn.textContent));
  });

  document.getElementById("new-chat-btn").addEventListener("click", async () => {
    const res = await apiFetch("/api/v1/chat/conversations", { method: "POST", body: JSON.stringify({}) });
    await loadConversationState(res.conversation.id);
    toast("Percakapan baru dibuat.");
  });

  convListEl.addEventListener("click", async (e) => {
    const ren = e.target.closest(".conv-rename");
    if (ren) {
      e.stopPropagation();
      const newTitle = window.prompt("Ubah judul percakapan:", ren.dataset.title || "");
      if (newTitle && newTitle.trim()) {
        await apiFetch(`/api/v1/chat/conversations/${ren.dataset.id}`, { method: "PATCH", body: JSON.stringify({ title: newTitle.trim() }) });
        loadConversations();
        if (Number(ren.dataset.id) === activeConvId) activeTitleEl.textContent = newTitle.trim();
      }
      return;
    }
    const arch = e.target.closest(".conv-archive");
    if (arch) {
      e.stopPropagation();
      const nextStatus = arch.dataset.status === "archived" ? "active" : "archived";
      await apiFetch(`/api/v1/chat/conversations/${arch.dataset.id}`, { method: "PATCH", body: JSON.stringify({ status: nextStatus }) });
      loadConversations();
      return;
    }
    const del = e.target.closest(".conv-delete");
    if (del) {
      e.stopPropagation();
      const ok = await confirmModal({ title: "Hapus Percakapan", message: "Hapus percakapan dan seluruh snapshot resepnya?", confirmText: "Hapus" });
      if (!ok) return;
      await apiFetch(`/api/v1/chat/conversations/${del.dataset.id}`, { method: "DELETE" });
      if (Number(del.dataset.id) === activeConvId) {
        const res = await apiFetch("/api/v1/chat/conversations", { method: "POST", body: JSON.stringify({}) });
        activeConvId = res.conversation.id;
      }
      await loadConversationState(activeConvId);
      return;
    }
    const row = e.target.closest("[data-conv-id]");
    if (row) {
      loadConversationState(Number(row.dataset.convId));
    }
  });

  messagesEl.addEventListener("click", async (e) => {
    const confirmBtn = e.target.closest(".action-confirm-btn");
    if (confirmBtn) {
      confirmBtn.disabled = true;
      try {
        const res = await apiFetch(`/api/v1/chat/actions/${confirmBtn.dataset.actionId}/confirm`, { method: "POST" });
        toast(res.message || "Tindakan berhasil dikonfirmasi.");
        loadConversationState(activeConvId);
      } catch (err) {
        toast(err.message, "danger");
      }
      return;
    }
    const cancelBtn = e.target.closest(".action-cancel-btn");
    if (cancelBtn) {
      cancelBtn.disabled = true;
      try {
        const res = await apiFetch(`/api/v1/chat/actions/${cancelBtn.dataset.actionId}/cancel`, { method: "POST" });
        toast(res.message || "Tindakan dibatalkan.", "info");
        loadConversationState(activeConvId);
      } catch (err) {
        toast(err.message, "danger");
      }
    }
  });

  recipeSelectorEl.addEventListener("click", (e) => {
    const btn = e.target.closest(".select-chat-recipe");
    if (!btn) return;
    const found = conversationRecipes.find((r) => r.id === Number(btn.dataset.chatRecipeId));
    if (found) renderRightPanel(found);
  });

  document.getElementById("chat-regen-img-btn").addEventListener("click", async () => {
    if (!selectedChatRecipe) return;
    const btn = document.getElementById("chat-regen-img-btn");
    btn.disabled = true;
    btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin mr-1"></i>Membuat...`;
    try {
      const res = await apiFetch(`/api/v1/chat/recipes/${selectedChatRecipe.id}/regenerate-image`, { method: "POST" });
      if (res.image && res.image.image_url) {
        recipeImgEl.src = `${res.image.image_url}?t=${Date.now()}`;
      }
      toast(res.ok ? "Foto baru berhasil dibuat!" : "Pembuatan foto gagal; placeholder ditampilkan.", res.ok ? "success" : "warning");
      loadConversationState(activeConvId);
    } catch (err) {
      toast(err.message, "danger");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("chat-view-img-btn").addEventListener("click", () => {
    document.getElementById("chat-view-image-full").src = recipeImgEl.src;
    document.getElementById("chat-view-image-modal").classList.remove("hidden");
    document.getElementById("chat-view-image-modal").classList.add("flex");
  });
  document.getElementById("close-chat-view-image").addEventListener("click", () => {
    document.getElementById("chat-view-image-modal").classList.add("hidden");
    document.getElementById("chat-view-image-modal").classList.remove("flex");
  });

  async function updateServings(delta) {
    if (!selectedChatRecipe) return;
    const nextServings = Math.max(1, Math.min(24, Number(selectedChatRecipe.servings || 2) + delta));
    if (nextServings === selectedChatRecipe.servings) return;
    try {
      const res = await apiFetch(`/api/v1/chat/recipes/${selectedChatRecipe.id}/servings`, {
        method: "PATCH",
        body: JSON.stringify({ servings: nextServings }),
      });
      const updated = res.chat_recipe;
      const idx = conversationRecipes.findIndex((r) => r.id === updated.id);
      if (idx >= 0) conversationRecipes[idx] = updated;
      renderRightPanel(updated);
      toast(`Porsi diperbarui menjadi ${nextServings} orang.`);
    } catch (err) {
      toast(err.message, "danger");
    }
  }
  document.getElementById("chat-servings-dec").addEventListener("click", () => updateServings(-1));
  document.getElementById("chat-servings-inc").addEventListener("click", () => updateServings(1));

  document.getElementById("chat-add-missing-btn").addEventListener("click", async () => {
    if (!selectedChatRecipe) return;
    const missing = (selectedChatRecipe.ingredients || [])
      .filter((i) => i.pantry_status !== "available" && !i.in_pantry)
      .map((i) => ({
        name: i.name,
        quantity: i.need_to_buy_qty > 0 ? i.need_to_buy_qty : i.quantity,
        unit: i.unit,
        category: i.category || "Lainnya",
        recipe_id: selectedChatRecipe.recipe_id || null,
      }));
    if (!missing.length) {
      toast("Semua bahan sudah tersedia di pantry!", "info");
      return;
    }
    try {
      const res = await apiFetch("/api/shopping-list/bulk-add", { method: "POST", body: JSON.stringify({ items: missing }) });
      toast(res.message);
    } catch (err) {
      toast(err.message, "danger");
    }
  });

  // AI Auto-Action Settings Modal
  const settingsModal = document.getElementById("ai-settings-modal");
  const settingsList = document.getElementById("ai-settings-list");
  document.getElementById("open-ai-settings-btn").addEventListener("click", async () => {
    const data = await apiFetch("/api/v1/ai/settings", { method: "GET" });
    const labels = {
      pantry: "Pantry (Tambah/Ubah Stok)",
      recipe: "Resep & Favorit",
      shopping: "Shopping List",
      meal_planner: "Meal Planner",
      preferences: "Preferensi Diet",
    };
    settingsList.innerHTML = (data.settings || [])
      .map(
        (s) => `
      <label class="flex items-center justify-between p-3 rounded-xl bg-sage-50 border border-sage-100 cursor-pointer">
        <span class="text-sm font-medium text-slate-700">${labels[s.module_name] || s.module_name}</span>
        <input type="checkbox" class="ai-setting-toggle rounded text-emerald-600" data-module="${s.module_name}" ${s.auto_execute_enabled ? "checked" : ""}>
      </label>`
      )
      .join("");
    settingsModal.classList.remove("hidden");
    settingsModal.classList.add("flex");
  });
  document.getElementById("close-ai-settings-modal").addEventListener("click", () => {
    settingsModal.classList.add("hidden");
    settingsModal.classList.remove("flex");
  });
  document.getElementById("save-ai-settings-btn").addEventListener("click", async () => {
    const payload = {};
    document.querySelectorAll(".ai-setting-toggle").forEach((cb) => (payload[cb.dataset.module] = cb.checked));
    await apiFetch("/api/v1/ai/settings", { method: "PATCH", body: JSON.stringify(payload) });
    settingsModal.classList.add("hidden");
    settingsModal.classList.remove("flex");
    toast("Pengaturan otomatisasi AI disimpan.");
  });

  convSearchEl.addEventListener("input", loadConversations);
  showArchivedEl.addEventListener("change", loadConversations);

  // Initial load & restore
  (async () => {
    if (activeConvId) {
      await loadConversationState(activeConvId);
    } else {
      await loadConversations();
    }
    if (initialQuery) {
      await sendMessage(initialQuery);
    }
  })();
});
