document.addEventListener("DOMContentLoaded", () => {
  const { apiFetch, toast, confirmModal } = window.PantryAI;

  const form = document.getElementById("meal-plan-form");
  const genBtn = document.getElementById("mp-generate-btn");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    genBtn.disabled = true;
    genBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Menyusun...`;
    try {
      const data = await apiFetch("/api/meal-plans/generate", {
        method: "POST",
        body: JSON.stringify({
          title: document.getElementById("mp-title").value.trim(),
          duration_days: Number(document.getElementById("mp-duration").value),
          servings: Number(document.getElementById("mp-servings").value || 2),
          budget_idr: document.getElementById("mp-budget").value,
          max_cook_time: Number(document.getElementById("mp-max-time").value || 45),
          include_snack: document.getElementById("mp-snack").checked,
        }),
      });
      toast(data.message);
      window.location.href = `/meal-planner?plan_id=${data.plan_id}`;
    } catch (err) {
      toast(err.message, "danger");
      genBtn.disabled = false;
      genBtn.innerHTML = `<i class="fa-solid fa-wand-magic-sparkles"></i> Buat Plan`;
    }
  });

  const actionWrap = document.querySelector("[data-active-plan-id]");
  if (actionWrap) {
    const planId = actionWrap.dataset.activePlanId;

    document.getElementById("mp-to-shopping-btn").addEventListener("click", async () => {
      try {
        const data = await apiFetch(`/api/meal-plans/${planId}/shopping-list`, { method: "POST" });
        toast(data.message);
      } catch (err) {
        toast(err.message, "danger");
      }
    });

    document.getElementById("mp-regenerate-btn").addEventListener("click", async () => {
      const ok = await confirmModal({
        title: "Regenerate Meal Plan",
        message: "Buat ulang seluruh menu pada meal plan ini?",
        confirmText: "Ya, Regenerate",
        danger: false,
      });
      if (!ok) return;
      try {
        const data = await apiFetch(`/api/meal-plans/${planId}/regenerate`, { method: "POST" });
        toast(data.message);
        window.location.href = `/meal-planner?plan_id=${data.plan_id}`;
      } catch (err) {
        toast(err.message, "danger");
      }
    });

    document.getElementById("mp-delete-btn").addEventListener("click", async () => {
      const ok = await confirmModal({
        title: "Hapus Meal Plan",
        message: "Hapus meal plan ini secara permanen?",
        confirmText: "Hapus",
      });
      if (!ok) return;
      try {
        const data = await apiFetch(`/api/meal-plans/${planId}`, { method: "DELETE" });
        toast(data.message);
        window.location.href = "/meal-planner";
      } catch (err) {
        toast(err.message, "danger");
      }
    });
  }

  document.querySelectorAll(".mp-swap-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const { planId, itemId } = btn.dataset;
      try {
        const data = await apiFetch(`/api/meal-plans/${planId}/items/${itemId}/swap`, { method: "POST" });
        toast(data.message);
        window.location.reload();
      } catch (err) {
        toast(err.message, "danger");
      }
    });
  });
});
