(() => {
  "use strict";
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => [...document.querySelectorAll(selector)];
  const money = (value) =>
    new Intl.NumberFormat("es-CO", {
      style: "currency",
      currency: "COP",
      maximumFractionDigits: 0,
    }).format(value);
  const nf = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 1 });
  const dateText = (value, long = false) =>
    new Intl.DateTimeFormat("es-CO", {
      day: "numeric",
      month: long ? "long" : "short",
      year: "numeric",
      timeZone: "UTC",
    }).format(new Date(`${value}T12:00:00Z`));
  const dateIn = (zone) =>
    new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      timeZone: zone,
    }).format(new Date());
  const esc = (value) =>
    String(value).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const clamp = (value) => Math.max(0, Math.min(100, value));
  const paths = {
    job_search:
      '<rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V4h8v3M3 12c6 4 12 4 18 0m-9 0v4"/>',
    travel: '<path d="m3 11 7 2 4 8 2-1-1-7 6-6c2-2 0-4-2-2l-6 6-7-1-3 1Z"/>',
    emergency:
      '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/><path d="M12 8v8m-4-4h8"/>',
    savings:
      '<path d="M5 10c0-4 13-5 14 1l2 1v4h-3l-1 4h-3v-3H9v3H6l-1-4-2-2V9l3 1m7-5V3m-3 5h5"/>',
    home: '<path d="m3 11 9-8 9 8M5 10v11h14V10M9 21v-8h6v8"/>',
    purchase: '<path d="M5 8h14l2 13H3L5 8Zm3 0V6a4 4 0 0 1 8 0v2"/>',
    education:
      '<path d="m2 8 10-5 10 5-10 5L2 8Zm4 3v7c4 3 8 3 12 0v-7m4-3v9"/>',
    event:
      '<rect x="3" y="6" width="18" height="15" rx="2"/><path d="M7 3v6m10-6v6M3 12h18m-14 4h3m4 0h3"/>',
    other: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8m-4-4v8"/>',
    food: '<path d="M5 3v7m4-7v7M3 3v4c0 5 8 5 8 0V3M7 11v10m13-18c-5 3-5 10-1 10h1V3Zm0 10v8"/>',
    transport:
      '<rect x="4" y="3" width="16" height="15" rx="3"/><path d="M4 10h16M7 18v3m10-3v3M8 14h1m6 0h1"/>',
    services: '<path d="m13 2-9 12h7l-1 8 10-13h-7l1-7Z"/>',
    health: '<path d="M8 3h8v5h5v8h-5v5H8v-5H3V8h5V3Z"/>',
    edit: '<path d="m15 4 5 5M4 20l1-6L16 3c2-2 6 2 4 4L9 18l-5 2Z"/>',
    trash: '<path d="M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/>',
  };
  const icon = (name) =>
    `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[name] || paths.other}</svg>`;
  const reasons = {
    job_search: "Búsqueda de empleo",
    travel: "Viaje",
    emergency: "Emergencia",
    savings: "Ahorro",
    home: "Hogar",
    purchase: "Compra",
    education: "Educación",
    event: "Evento",
    other: "Otro motivo",
  };
  const standardCategories = [
    "Vivienda",
    "Alimentación",
    "Servicios",
    "Transporte",
    "Salud",
    "Búsqueda de empleo",
    "Otros",
  ];
  const travelCategories = [
    "Alimentación",
    "Hospedaje",
    "Transporte",
    "Entretenimiento",
    "Compras",
    "Salud y emergencias",
    "Otros",
  ];
  const state = {
    budgets: [],
    snapshot: null,
    view: "activity",
    loadId: 0,
    busy: false,
    dirty: false,
    chart: null,
    user: null,
    wizardStep: 1,
    reason: "job_search",
    planned: [],
    wizardDirty: false,
  };
  let toastTimer;

  async function api(path, options = {}) {
    const response = await fetch(`/api${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": $("meta[name=csrf-token]").content,
        ...options.headers,
      },
    });
    if (response.status === 401) {
      location.assign("/login");
      throw new Error("Tu sesión terminó. Ingresa de nuevo.");
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok)
      throw new Error(
        data.error || "No pudimos completar la operación. Inténtalo de nuevo.",
      );
    return data;
  }
  const send = (path, method, body) =>
    api(path, {
      method,
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    });
  function feedback(selector, message = "", error = false) {
    $(selector).textContent = message;
    $(selector).classList.toggle("error", error);
  }
  function toast(message, error = false) {
    clearTimeout(toastTimer);
    $("#toast").hidden = false;
    $("#toast").textContent = message;
    $("#toast").classList.toggle("error", error);
    toastTimer = setTimeout(() => {
      $("#toast").hidden = true;
    }, 4500);
  }
  function showError(error) {
    $("#page-error").hidden = false;
    $("#page-error span").textContent =
      error.message || "No hay conexión. Inténtalo de nuevo.";
  }
  function ask(title, description, label = "Continuar", danger = false) {
    return new Promise((resolve) => {
      const dialog = $("#confirm-dialog");
      $("#confirm-title").textContent = title;
      $("#confirm-description").textContent = description;
      $("#confirm-ok").textContent = label;
      $("#confirm-ok").className = `button ${danger ? "danger" : "primary"}`;
      const finish = (answer) => {
        dialog.close();
        $("#confirm-ok").onclick = null;
        $("#confirm-cancel").onclick = null;
        dialog.oncancel = null;
        resolve(answer);
      };
      $("#confirm-ok").onclick = () => finish(true);
      $("#confirm-cancel").onclick = () => finish(false);
      dialog.oncancel = (event) => {
        event.preventDefault();
        finish(false);
      };
      dialog.showModal();
      $("#confirm-cancel").focus();
    });
  }
  async function canLeave() {
    if (state.busy) return false;
    if (!state.dirty) return true;
    if (
      !(await ask(
        "Tienes un gasto sin guardar",
        "Si cambias de presupuesto, se perderán los cambios de este formulario.",
        "Descartar cambios",
      ))
    )
      return false;
    resetExpenseForm();
    return true;
  }
  function updateDateLabel(zone) {
    $("#today-label").textContent = new Intl.DateTimeFormat("es-CO", {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
      timeZone: zone,
    }).format(new Date());
  }

  async function refreshBudgets() {
    state.budgets = (await api("/budgets")).budgets;
    renderBudgets();
  }
  function renderBudgets() {
    const previous = $("#show-previous").checked;
    const budgets = state.budgets.filter(
      (b) => previous || (b.status === "active" && b.period_state !== "ended"),
    );
    const previousCount =
      state.budgets.length -
      state.budgets.filter(
        (b) => b.status === "active" && b.period_state !== "ended",
      ).length;
    $("#budget-count").textContent = state.budgets.length;
    if (!budgets.length) {
      $("#budget-list").innerHTML =
        `<div class="empty-state"><span class="empty-symbol" aria-hidden="true">▱</span><b>${state.budgets.length ? "Tus planes anteriores están guardados." : "Aquí empieza tu próximo plan."}</b>${previousCount ? "Activa «Ver anteriores y archivados» para consultarlos." : "Crea un presupuesto con tus ahorros reales. Tú decides el punto de partida."}</div>`;
      return;
    }
    $("#budget-list").innerHTML = budgets
      .map((b) => {
        const used = (b.total_spent / b.initial_amount) * 100;
        const status =
          b.status === "archived"
            ? "Archivado"
            : b.status === "completed"
              ? "Completado"
              : b.period_state === "ended"
                ? "Período finalizado"
                : b.period_state === "upcoming"
                  ? "Próximamente"
                  : "En curso";
        return `<button type="button" class="budget-card${state.snapshot?.budget.id === b.id ? " selected" : ""}" data-budget="${b.id}"><div class="budget-card-top">${icon(b.reason_code)}<span>${status}</span></div><h3>${esc(b.title)}</h3><p>${esc(b.reason)} · ${dateText(b.start_date)} – ${dateText(b.end_date)}</p><strong class="card-balance${b.remaining < 0 ? " negative" : ""}">${money(b.remaining)}</strong><p>Disponible de ${money(b.initial_amount)}</p><div class="meter" aria-hidden="true"><i style="width:${clamp(used)}%"></i></div><div class="card-footer"><span>${nf.format(used)}% utilizado</span><span>Abrir presupuesto →</span></div></button>`;
      })
      .join("");
  }
  async function openSelector() {
    if (!(await canLeave())) return;
    ++state.loadId;
    $("#selector").hidden = false;
    $("#workspace").hidden = true;
    $$(".nav-link").forEach((b) => {
      b.classList.remove("selected");
      b.setAttribute("aria-pressed", "false");
    });
    try {
      await refreshBudgets();
    } catch (error) {
      showError(error);
    }
    $("#selector-title").focus({ preventScroll: true });
  }
  async function loadBudget(id, reset = false) {
    const ticket = ++state.loadId;
    const snapshot = await api(`/budgets/${id}`);
    if (ticket !== state.loadId) return false;
    state.snapshot = snapshot;
    if (reset) {
      $("#search").value = "";
      $("#filter-date").value = "";
    }
    $("#page-error").hidden = true;
    $("#selector").hidden = true;
    $("#workspace").hidden = false;
    renderWorkspace();
    if (reset) resetExpenseForm();
    return true;
  }
  async function chooseBudget(id) {
    if (!(await canLeave())) return;
    try {
      if (await loadBudget(id, true)) {
        document.title = `${state.snapshot.budget.title} · Margen`;
        $("#main").focus({ preventScroll: true });
      }
    } catch (error) {
      showError(error);
    }
  }
  function renderWorkspace() {
    const { budget: b, summary: s, categories } = state.snapshot;
    document.title = `${b.title} · Margen`;
    $("#switch-title").textContent = b.title;
    $("#budget-title").textContent = b.title;
    $("#budget-purpose").textContent = b.reason.toUpperCase();
    $("#budget-subtitle").textContent =
      b.reason_code === "job_search"
        ? "Cuida tus ahorros mientras llega tu próximo empleo."
        : "Tu dinero disponible y tus movimientos, en un solo lugar.";
    $("#balance-value").textContent = money(s.remaining);
    $(".balance-panel").classList.toggle("overdrawn", s.remaining < 0);
    $("#balance-value").classList.toggle(
      "long-number",
      money(s.remaining).length > 13,
    );
    $("#balance-description").textContent =
      s.future_reserved > 0
        ? `Pagos futuros ya descontados: ${money(s.future_reserved)}.`
        : "Tus ahorros, menos los gastos registrados.";
    $("#initial-value").textContent = money(s.initial_budget);
    $("#spent-value").textContent = money(s.total_spent);
    $("#used-label").textContent = `${nf.format(s.percent_used)}% utilizado`;
    $("#used-fill").style.width = `${clamp(s.percent_used)}%`;
    $("#used-meter").setAttribute("aria-valuenow", clamp(s.percent_used));
    $("#used-meter").setAttribute(
      "aria-valuetext",
      `${nf.format(s.percent_used)}% del presupuesto utilizado. ${money(s.total_spent)}.`,
    );
    const guide = s.remaining > 0 && s.remaining_days > 0;
    $("#daily-value").textContent = guide
      ? money(s.recommended_daily)
      : s.remaining <= 0
        ? "Sin disponible"
        : "Período finalizado";
    $("#daily-value").classList.toggle(
      "long-number",
      $("#daily-value").textContent.length > 13,
    );
    $("#daily-value").classList.toggle("text-state", !guide);
    $("#daily-explanation").textContent = guide
      ? "Disponible ÷ días restantes. Los pagos aún no registrados no están incluidos."
      : s.remaining <= 0
        ? "Revisa los gastos o ajusta los ahorros iniciales de tu plan."
        : "Ajusta las fechas si necesitas continuar con este plan.";
    $("#days-left").textContent = s.remaining_days
      ? `${s.remaining_days} ${s.remaining_days === 1 ? "día por delante" : "días por delante"}`
      : "0 días restantes";
    $("#period-label").textContent = `${s.trip_days} días de plan`;
    $("#period-dates").textContent =
      `${dateText(b.start_date)} — ${dateText(b.end_date)}`;
    $("#period-fill").style.width =
      `${clamp((s.elapsed_days / s.trip_days) * 100)}%`;
    $("#period-progress").textContent =
      s.period_state === "upcoming"
        ? "Aún no comienza"
        : s.period_state === "ended"
          ? "Período finalizado"
          : `Día ${s.elapsed_days} de ${s.trip_days}`;
    $("#timezone-label").textContent = b.timezone;
    $("#expense-date").min = b.start_date;
    $("#expense-date").max = b.end_date;
    const priorCategory = $("#expense-category").value;
    $("#expense-category").innerHTML =
      '<option value="">Selecciona</option>' +
      categories
        .map((c) => `<option value="${c.id}">${esc(c.name)}</option>`)
        .join("");
    if (categories.some((c) => String(c.id) === priorCategory))
      $("#expense-category").value = priorCategory;
    $("#expense-fields").disabled = b.status !== "active";
    let notice =
      b.status !== "active"
        ? `${b.status === "archived" ? "Presupuesto archivado" : "Presupuesto completado"} · Puedes consultar todos tus movimientos. Reactívalo desde Configurar plan para editar.`
        : "";
    if (s.period_state === "upcoming")
      notice += `${notice ? " " : ""}Este plan comienza el ${dateText(b.start_date, true)}. Puedes reservar pagos de ese período desde ahora.`;
    if (s.warning) notice += `${notice ? " " : ""}${s.warning}`;
    $("#period-notice").hidden = !notice;
    $("#period-notice").textContent = notice;
    $("#last-updated").textContent = `Fechas verificadas · ${b.timezone}`;
    updateDateLabel(b.timezone);
    renderExpenses();
    renderSummary();
    setView(state.view);
    updateFutureHint();
  }

  function resetExpenseForm() {
    $("#expense-form").reset();
    $("#expense-id").value = "";
    state.dirty = false;
    if (state.snapshot) {
      const b = state.snapshot.budget;
      $("#expense-date").value = [
        b.start_date,
        state.snapshot.summary.today,
        b.end_date,
      ].sort()[1];
    }
    $("#expense-form-title").textContent = "Registrar un gasto";
    $("#save-expense").innerHTML =
      'Guardar gasto <span aria-hidden="true">→</span>';
    $("#cancel-edit").hidden = true;
    feedback("#expense-feedback");
    updateFutureHint();
  }
  function updateFutureHint() {
    $("#future-hint").hidden =
      !state.snapshot ||
      $("#expense-date").value <= state.snapshot.summary.today;
  }
  function categoryIcon(category) {
    if (/aliment|comida/i.test(category)) return "food";
    if (/vivienda|hosped|aloj/i.test(category)) return "home";
    if (/transporte/i.test(category)) return "transport";
    if (/servicio/i.test(category)) return "services";
    if (/salud/i.test(category)) return "health";
    if (/empleo/i.test(category)) return "job_search";
    return "purchase";
  }
  function renderExpenses() {
    if (!state.snapshot) return;
    const { expenses, budget, summary } = state.snapshot;
    const query = $("#search").value.trim().toLocaleLowerCase("es");
    const day = $("#filter-date").value;
    const rows = expenses.filter(
      (e) =>
        (!day || e.date === day) &&
        (!query ||
          `${e.description} ${e.category}`
            .toLocaleLowerCase("es")
            .includes(query)),
    );
    const sort = $("#sort").value;
    rows.sort((a, b) =>
      sort === "amount"
        ? b.amount - a.amount || b.id - a.id
        : sort === "asc"
          ? a.date.localeCompare(b.date) || a.id - b.id
          : b.date.localeCompare(a.date) || b.id - a.id,
    );
    $("#expense-count").textContent = expenses.length;
    $("#history-subtotal").textContent =
      day || query
        ? `${rows.length} resultados · ${money(rows.reduce((sum, e) => sum + e.amount, 0))}`
        : `${expenses.length} ${expenses.length === 1 ? "movimiento" : "movimientos"} · ${money(summary.total_spent)}`;
    if (!rows.length) {
      $("#expense-list").innerHTML =
        `<div class="empty-state"><span class="empty-symbol" aria-hidden="true">↔</span><b>${expenses.length ? "No hay coincidencias." : "Tu historia empieza aquí."}</b>${expenses.length ? "Prueba otra fecha o limpia los filtros." : "Registra tu primer gasto o reserva un pago futuro.<br>Tu disponible se actualizará al guardarlo."}</div>`;
      return;
    }
    $("#expense-list").innerHTML = rows
      .map(
        (e) =>
          `<div class="expense-row"><span class="expense-icon">${icon(categoryIcon(e.category))}</span><div class="expense-info"><b>${esc(e.description || e.category)}</b><small>${esc(e.category)}${e.date > summary.today ? '<span class="future-tag">Previsto</span>' : ""}</small></div><div class="expense-value"><b>−${money(e.amount)}</b><small>${dateText(e.date)}</small></div>${budget.status === "active" ? `<div class="expense-actions"><button type="button" class="icon-button" data-edit="${e.id}" aria-label="Editar ${esc(e.description || e.category)}" title="Editar gasto">${icon("edit")}</button><button type="button" class="icon-button" data-delete="${e.id}" aria-label="Eliminar ${esc(e.description || e.category)}" title="Eliminar gasto">${icon("trash")}</button></div>` : ""}</div>`,
      )
      .join("");
  }
  async function editExpense(id) {
    if (!(await canLeave())) return;
    const e = state.snapshot.expenses.find((row) => row.id === id);
    if (!e) return;
    $("#expense-id").value = e.id;
    $("#expense-date").value = e.date;
    $("#expense-category").value = e.category_id;
    $("#expense-amount").value = e.amount;
    $("#expense-description").value = e.description;
    $("#expense-form-title").textContent = "Editar gasto";
    $("#save-expense").textContent = "Guardar cambios";
    $("#cancel-edit").hidden = false;
    feedback("#expense-feedback");
    state.dirty = true;
    updateFutureHint();
    $("#expense-amount").focus();
  }
  $("#expense-form").addEventListener("input", () => {
    state.dirty = true;
    updateFutureHint();
  });
  $("#expense-form").addEventListener("change", () => {
    state.dirty = true;
    updateFutureHint();
  });
  $("#expense-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (state.busy) return;
    const id = state.snapshot.budget.id;
    const expenseId = $("#expense-id").value;
    state.busy = true;
    $("#save-expense").disabled = true;
    feedback("#expense-feedback", "Guardando…");
    let saved = false;
    try {
      await send(
        `/budgets/${id}/expenses${expenseId ? `/${expenseId}` : ""}`,
        expenseId ? "PUT" : "POST",
        {
          date: $("#expense-date").value,
          amount: $("#expense-amount").value,
          category_id: $("#expense-category").value,
          description: $("#expense-description").value,
        },
      );
      saved = true;
      state.dirty = false;
      resetExpenseForm();
      await loadBudget(id);
      feedback(
        "#expense-feedback",
        expenseId
          ? "Cambios guardados."
          : "Gasto guardado. Tu disponible está actualizado.",
      );
    } catch (error) {
      feedback(
        "#expense-feedback",
        saved
          ? "El gasto se guardó, pero falta actualizar el saldo. Pulsa Reintentar arriba."
          : error.message,
        true,
      );
      if (saved) showError(error);
    } finally {
      state.busy = false;
      $("#save-expense").disabled = false;
    }
  });
  $("#cancel-edit").addEventListener("click", async () => {
    if (await canLeave()) resetExpenseForm();
  });
  $("#expense-list").addEventListener("click", async (event) => {
    const edit = event.target.closest("[data-edit]");
    const remove = event.target.closest("[data-delete]");
    if (edit) return editExpense(Number(edit.dataset.edit));
    if (!remove || state.busy) return;
    const expense = state.snapshot.expenses.find(
      (e) => e.id === Number(remove.dataset.delete),
    );
    if (
      !(await ask(
        "¿Eliminar este gasto?",
        `${expense.description || expense.category} · ${money(expense.amount)}. El importe volverá al disponible de este presupuesto.`,
        "Eliminar gasto",
        true,
      ))
    )
      return;
    state.busy = true;
    remove.disabled = true;
    const id = state.snapshot.budget.id;
    try {
      await send(`/budgets/${id}/expenses/${expense.id}`, "DELETE");
      if ($("#expense-id").value === String(expense.id)) resetExpenseForm();
      await loadBudget(id);
      toast("Gasto eliminado. Disponible actualizado.");
    } catch (error) {
      showError(error);
    } finally {
      state.busy = false;
      remove.disabled = false;
    }
  });
  ["#search", "#filter-date", "#sort"].forEach((selector) =>
    $(selector).addEventListener(
      selector === "#search" ? "input" : "change",
      renderExpenses,
    ),
  );
  $("#clear-filter").addEventListener("click", () => {
    $("#search").value = "";
    $("#filter-date").value = "";
    renderExpenses();
  });

  function setView(view) {
    state.view = view;
    $("#activity-view").hidden = view !== "activity";
    $("#summary-view").hidden = view !== "summary";
    $$(".nav-link").forEach((button) => {
      const chosen = button.dataset.view === view && !$("#workspace").hidden;
      button.classList.toggle("selected", chosen);
      button.setAttribute("aria-pressed", chosen);
    });
    if (view === "summary" && !$("#workspace").hidden)
      requestAnimationFrame(drawDailyChart);
  }
  function renderSummary() {
    const s = state.snapshot.summary;
    $("#category-chart").innerHTML = s.categories.length
      ? s.categories
          .map(
            (c) =>
              `<div class="category-row"><div class="category-label"><span>${esc(c.name)}</span><b>${money(c.amount)}</b></div><div class="meter" aria-hidden="true"><i style="width:${(c.amount / s.total_spent) * 100}%"></i></div><small>${nf.format((c.amount / s.total_spent) * 100)}% de los gastos</small></div>`,
          )
          .join("")
      : '<div class="empty-state">Aún no hay gastos por categoría.<br>Los verás después de tu primer registro.</div>';
    $("#daily-empty").hidden = s.total_spent > 0;
    $("#daily-chart-wrap").hidden = s.total_spent === 0;
    $("#daily-data").innerHTML = s.daily
      .map(
        (d) =>
          `<p><span>${dateText(d.date)}</span><span>${money(d.amount)}</span></p>`,
      )
      .join("");
    $("#summary-note").textContent =
      `Referencia original: ${money(s.original_daily)} por día. ${s.top_category ? `Mayor gasto: ${s.top_category}. ` : ""}${s.future_reserved ? `${money(s.future_reserved)} en pagos futuros ya están descontados del disponible. ` : ""}Los filtros de movimientos no cambian estos totales.`;
  }
  function drawDailyChart() {
    if (!state.snapshot || state.snapshot.summary.total_spent === 0) return;
    if (!window.Chart) {
      $("#daily-chart-wrap").hidden = true;
      $("#daily-empty").hidden = false;
      $("#daily-empty").textContent =
        "No se pudo cargar el gráfico. Puedes consultar sus datos abajo.";
      return;
    }
    if (state.chart) state.chart.destroy();
    const s = state.snapshot.summary;
    state.chart = new Chart($("#daily-chart"), {
      type: "bar",
      data: {
        labels: s.daily.map((d) => dateText(d.date)),
        datasets: [
          {
            label: "Gastos registrados",
            data: s.daily.map((d) => d.amount),
            backgroundColor: "#527fa3",
            borderRadius: 3,
            maxBarThickness: 16,
          },
          {
            type: "line",
            label: "Referencia diaria original",
            data: s.daily.map(() => s.original_daily),
            borderColor: "#9a6a36",
            borderDash: [5, 5],
            borderWidth: 1.7,
            pointRadius: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? false
          : { duration: 200 },
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              boxWidth: 10,
              padding: 18,
              font: { family: "Segoe UI", size: 10 },
              color: "#667789",
            },
          },
          tooltip: {
            callbacks: {
              label: (item) => `${item.dataset.label}: ${money(item.raw)}`,
            },
          },
        },
        scales: {
          x: {
            grid: { display: false },
            ticks: {
              maxTicksLimit: 5,
              maxRotation: 0,
              font: { size: 9 },
              color: "#667789",
            },
            border: { display: false },
          },
          y: {
            beginAtZero: true,
            border: { display: false },
            grid: { color: "#edf1f5" },
            ticks: {
              maxTicksLimit: 5,
              font: { size: 9 },
              color: "#667789",
              callback: (value) => money(value),
            },
          },
        },
      },
    });
  }
  $$(".nav-link").forEach((button) =>
    button.addEventListener("click", () => {
      if (state.snapshot && !$("#workspace").hidden)
        setView(button.dataset.view);
      else toast("Elige un presupuesto para ver sus movimientos y resumen.");
    }),
  );
  $("#choose-budget").addEventListener("click", openSelector);
  $("#budget-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-budget]");
    if (button) chooseBudget(Number(button.dataset.budget));
  });
  $("#show-previous").addEventListener("change", renderBudgets);

  // Three steps: purpose, a reviewed pool and period, then explicit confirmation.
  function twoMonthEnd(value) {
    const start = new Date(`${value}T12:00:00Z`);
    if (Number.isNaN(start.getTime())) return "";
    const target = new Date(
      Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 2, 1, 12),
    );
    const lastDay = new Date(
      Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0),
    ).getUTCDate();
    target.setUTCDate(Math.min(start.getUTCDate(), lastDay));
    target.setUTCDate(target.getUTCDate() - 1);
    return target.toISOString().slice(0, 10);
  }
  function reasonOptions() {
    $("#reason-options").innerHTML = Object.entries(reasons)
      .map(
        ([code, label]) =>
          `<button type="button" class="reason-option${state.reason === code ? " selected" : ""}" aria-pressed="${state.reason === code}" data-reason="${code}">${icon(code)}<span>${label}</span></button>`,
      )
      .join("");
    $("#custom-reason-wrap").hidden = state.reason !== "other";
    $("#planned-category").innerHTML = (
      state.reason === "travel" ? travelCategories : standardCategories
    )
      .map((name) => `<option>${name}</option>`)
      .join("");
  }
  function wizardStep(step) {
    state.wizardStep = step;
    [1, 2, 3].forEach((n) => {
      $(`#step-${n}`).hidden = n !== step;
      $(`[data-step="${n}"]`).classList.toggle("current", n === step);
    });
    $("#wizard-back").hidden = step === 1;
    $("#wizard-next").innerHTML =
      step === 3
        ? "Crear mi presupuesto"
        : 'Continuar <span aria-hidden="true">→</span>';
    feedback("#wizard-feedback");
    if (step === 3) renderReview();
  }
  async function openWizard() {
    if (!(await canLeave())) return;
    $("#budget-form").reset();
    state.reason = "job_search";
    state.planned = [];
    state.wizardDirty = false;
    $("#new-title").value = "Mi plan de dos meses";
    $("#new-start").value = dateIn(state.user?.timezone || "America/Bogota");
    $("#new-end").value = twoMonthEnd($("#new-start").value);
    $("#new-timezone").value = state.user?.timezone || "America/Bogota";
    $("#planned-date").value = $("#new-start").value;
    reasonOptions();
    renderPlanned();
    wizardStep(1);
    dateHint();
    $("#budget-dialog").showModal();
  }
  function dateHint() {
    const start = $("#new-start").value,
      end = $("#new-end").value;
    $("#planned-date").min = start;
    $("#planned-date").max = end;
    $("#new-end").min = start;
    const today = dateIn($("#new-timezone").value);
    $("#new-date-hint").textContent =
      end && end < start
        ? "La fecha final debe ser posterior o igual al inicio."
        : end && end < today
          ? "Este período ya terminó. Se mostrará como anterior y no habrá recomendación diaria."
          : start && start > today
            ? `El plan aún no comienza. Hoy es ${dateText(today)} en esta zona horaria.`
            : "La recomendación diaria se recalcula con la fecha actual de esta zona horaria.";
  }
  function wizardData() {
    return {
      reason_code: state.reason,
      reason_label: $("#new-reason-label").value.trim(),
      title: $("#new-title").value.trim(),
      initial_amount: $("#new-amount").value.trim(),
      currency: "COP",
      start_date: $("#new-start").value,
      end_date: $("#new-end").value,
      timezone: $("#new-timezone").value,
      planned_expenses: state.planned,
    };
  }
  function validateMoney(value) {
    return /^[0-9]{1,12}$/.test(value) && Number(value) > 0;
  }
  function validPeriod(start, end) {
    return (
      /^\d{4}-\d{2}-\d{2}$/.test(start) &&
      /^\d{4}-\d{2}-\d{2}$/.test(end) &&
      end >= start &&
      (new Date(end) - new Date(start)) / 86400000 <= 365
    );
  }
  function validateStep() {
    const d = wizardData();
    if (
      state.wizardStep === 1 &&
      d.reason_code === "other" &&
      (d.reason_label.length < 3 || d.reason_label.length > 50)
    )
      return "Escribe un motivo de 3 a 50 caracteres.";
    if (state.wizardStep === 2) {
      if (!validateMoney(d.initial_amount))
        return "Escribe los ahorros en pesos enteros entre 1 y 999.999.999.999, sin puntos ni decimales.";
      if (!validPeriod(d.start_date, d.end_date))
        return "Revisa las fechas. El período debe durar entre 1 y 366 días.";
      if (
        state.planned.some((p) => p.date < d.start_date || p.date > d.end_date)
      )
        return "Hay pagos previstos fuera del período. Ajusta sus fechas o elimínalos de la lista.";
      if (
        $("#planned-amount").value.trim() ||
        $("#planned-description").value.trim()
      )
        return "Pulsa «Añadir pago» para guardar el pago que escribiste, o limpia sus campos antes de continuar.";
    }
    return "";
  }
  function renderPlanned() {
    $("#planned-list").innerHTML = state.planned
      .map(
        (p, i) =>
          `<div class="planned-row"><span>${esc(p.description || p.category)}<small>${dateText(p.date)} · ${esc(p.category)}</small></span><b>${money(p.amount)}</b><button class="icon-button" type="button" data-remove-planned="${i}" aria-label="Quitar pago previsto">×</button></div>`,
      )
      .join("");
  }
  function renderReview() {
    const d = wizardData();
    const reserved = state.planned.reduce(
      (sum, p) => sum + Number(p.amount),
      0,
    );
    $("#budget-review").innerHTML =
      `<h3>${esc(d.title || reasons[d.reason_code])}</h3><dl><div><dt>Propósito</dt><dd>${esc(d.reason_code === "other" ? d.reason_label : reasons[d.reason_code])}</dd></div><div><dt>Ahorros iniciales</dt><dd>${money(d.initial_amount)}</dd></div><div><dt>Período</dt><dd>${dateText(d.start_date)}<br>${dateText(d.end_date)}</dd></div><div><dt>Zona horaria</dt><dd>${esc(d.timezone)}</dd></div><div><dt>Moneda</dt><dd>Pesos colombianos · COP</dd></div><div><dt>${state.planned.length} pagos reservados</dt><dd>−${money(reserved)}</dd></div><div class="review-balance"><dt>Disponible inicial</dt><dd>${money(Number(d.initial_amount) - reserved)}</dd></div></dl>${reserved > Number(d.initial_amount) ? '<p class="form-feedback error">Los pagos superan tus ahorros. El saldo negativo quedará visible; puedes volver y ajustar el plan.</p>' : ""}`;
  }
  $$(".create-open").forEach((b) => b.addEventListener("click", openWizard));
  $("#reason-options").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-reason]");
    if (!button) return;
    const reason = button.dataset.reason;
    if (
      state.planned.length &&
      (reason === "travel") !== (state.reason === "travel")
    ) {
      if (
        !(await ask(
          "¿Cambiar las categorías del plan?",
          "Los pagos previstos se quitarán de esta creación porque viaje usa otras categorías.",
          "Cambiar propósito",
        ))
      )
        return;
      state.planned = [];
      renderPlanned();
    }
    state.reason = reason;
    state.wizardDirty = true;
    reasonOptions();
    if (
      reason !== "job_search" &&
      $("#new-title").value === "Mi plan de dos meses"
    )
      $("#new-title").value = reasons[reason];
  });
  $("#budget-form").addEventListener("input", () => {
    state.wizardDirty = true;
  });
  $("#budget-form").addEventListener("change", () => {
    state.wizardDirty = true;
  });
  ["#new-start", "#new-end", "#new-timezone"].forEach((selector) =>
    $(selector).addEventListener("change", dateHint),
  );
  $("#suggest-two-months").addEventListener("click", () => {
    $("#new-end").value = twoMonthEnd($("#new-start").value);
    dateHint();
    state.wizardDirty = true;
  });
  $("#wizard-back").addEventListener("click", () => {
    if (!state.busy) wizardStep(state.wizardStep - 1);
  });
  $("#add-planned").addEventListener("click", () => {
    const amount = $("#planned-amount").value.trim(),
      date = $("#planned-date").value;
    if (!validateMoney(amount))
      return feedback(
        "#wizard-feedback",
        "Escribe un valor positivo en pesos enteros para el pago.",
        true,
      );
    if (!date || date < $("#new-start").value || date > $("#new-end").value)
      return feedback(
        "#wizard-feedback",
        "El pago debe tener una fecha dentro del período del plan.",
        true,
      );
    state.planned.push({
      amount,
      date,
      category: $("#planned-category").value,
      description: $("#planned-description").value.trim(),
    });
    $("#planned-amount").value = "";
    $("#planned-description").value = "";
    state.wizardDirty = true;
    renderPlanned();
    feedback("#wizard-feedback");
  });
  $("#planned-list").addEventListener("click", (event) => {
    const b = event.target.closest("[data-remove-planned]");
    if (b) {
      state.planned.splice(Number(b.dataset.removePlanned), 1);
      renderPlanned();
    }
  });
  $("#budget-form").noValidate = true;
  $("#budget-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (state.busy) return;
    const validation = validateStep();
    if (validation) return feedback("#wizard-feedback", validation, true);
    if (state.wizardStep < 3) return wizardStep(state.wizardStep + 1);
    state.busy = true;
    $("#wizard-next").disabled = true;
    $("#wizard-back").disabled = true;
    feedback("#wizard-feedback", "Creando tu presupuesto…");
    let created;
    try {
      created = await send("/budgets", "POST", wizardData());
      state.wizardDirty = false;
      $("#budget-dialog").close();
      $("#search").value = "";
      $("#filter-date").value = "";
      state.view = "activity";
      await loadBudget(created.id, true);
      toast("Tu plan está listo. Un día a la vez.");
    } catch (error) {
      if (created) {
        showError(error);
        await openSelector();
      } else feedback("#wizard-feedback", error.message, true);
    } finally {
      state.busy = false;
      $("#wizard-next").disabled = false;
      $("#wizard-back").disabled = false;
    }
  });

  $("#settings-open").addEventListener("click", () => {
    if (!state.snapshot || state.busy) return;
    const b = state.snapshot.budget;
    $("#setting-title").value = b.title;
    $("#setting-amount").value = b.initial_amount;
    $("#setting-start").value = b.start_date;
    $("#setting-end").value = b.end_date;
    $("#setting-status").value = b.status;
    $("#setting-reason-wrap").hidden = b.reason_code !== "other";
    $("#setting-reason").value = b.reason_label;
    feedback("#settings-feedback");
    feedback("#category-feedback");
    renderCategorySettings();
    $("#settings-dialog").showModal();
  });
  $("#settings-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (state.busy) return;
    const id = state.snapshot.budget.id;
    const button = $("#settings-form button[type=submit]");
    state.busy = true;
    button.disabled = true;
    try {
      const snapshot = await send(`/budgets/${id}`, "PUT", {
        title: $("#setting-title").value,
        initial_amount: $("#setting-amount").value,
        start_date: $("#setting-start").value,
        end_date: $("#setting-end").value,
        status: $("#setting-status").value,
        reason_label: $("#setting-reason").value,
      });
      state.snapshot = snapshot;
      renderWorkspace();
      $("#settings-dialog").close();
      toast("Plan actualizado. Tus movimientos se conservan.");
    } catch (error) {
      feedback("#settings-feedback", error.message, true);
    } finally {
      state.busy = false;
      button.disabled = false;
    }
  });
  function renderCategorySettings() {
    const readonly = state.snapshot.budget.status !== "active";
    $("#category-settings-list").innerHTML = state.snapshot.categories
      .map(
        (c) =>
          `<div class="category-setting-row"><input data-category-id="${c.id}" aria-label="Nombre de la categoría ${esc(c.name)}" value="${esc(c.name)}" maxlength="40" ${readonly ? "disabled" : ""}><button type="button" class="button secondary small" data-rename="${c.id}" ${readonly ? "disabled" : ""}>Guardar</button></div>`,
      )
      .join("");
    $("#category-form input").disabled = readonly;
    $("#category-form button").disabled = readonly;
  }
  $("#category-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (state.busy) return;
    state.busy = true;
    try {
      await send(`/budgets/${state.snapshot.budget.id}/categories`, "POST", {
        name: $("#category-name").value,
      });
      $("#category-name").value = "";
      await loadBudget(state.snapshot.budget.id);
      renderCategorySettings();
      feedback("#category-feedback", "Categoría añadida.");
    } catch (error) {
      feedback("#category-feedback", error.message, true);
    } finally {
      state.busy = false;
    }
  });
  $("#category-settings-list").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-rename]");
    if (!button || state.busy) return;
    state.busy = true;
    button.disabled = true;
    try {
      await send(
        `/budgets/${state.snapshot.budget.id}/categories/${button.dataset.rename}`,
        "PUT",
        { name: $(`[data-category-id="${button.dataset.rename}"]`).value },
      );
      await loadBudget(state.snapshot.budget.id);
      renderCategorySettings();
      feedback("#category-feedback", "Categoría actualizada.");
    } catch (error) {
      feedback("#category-feedback", error.message, true);
    } finally {
      state.busy = false;
      button.disabled = false;
    }
  });
  async function closeDialog(dialog) {
    if (state.busy) return;
    if (
      dialog.id === "budget-dialog" &&
      state.wizardDirty &&
      !(await ask(
        "¿Salir de la creación?",
        "El presupuesto todavía no se ha creado. Se perderá este borrador.",
        "Salir sin crear",
      ))
    )
      return;
    dialog.close();
  }
  $$(".dialog-close").forEach((b) =>
    b.addEventListener("click", () => closeDialog(b.closest("dialog"))),
  );
  [$("#budget-dialog"), $("#settings-dialog")].forEach((dialog) =>
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      closeDialog(dialog);
    }),
  );
  window.addEventListener("beforeunload", (event) => {
    if (state.dirty || ($("#budget-dialog").open && state.wizardDirty)) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  $("#retry").addEventListener("click", async () => {
    try {
      if (!$("#workspace").hidden && state.snapshot)
        await loadBudget(state.snapshot.budget.id);
      else await initialize();
      $("#page-error").hidden = true;
    } catch (error) {
      showError(error);
    }
  });

  // Recheck on return and across midnight; financial dates come from the server's timezone.
  async function checkDates() {
    if (document.hidden || state.busy) return;
    if (!state.snapshot || $("#workspace").hidden) {
      updateDateLabel(state.user?.timezone || "America/Bogota");
      return;
    }
    const b = state.snapshot.budget;
    if (dateIn(b.timezone) !== state.snapshot.summary.today) {
      try {
        await loadBudget(b.id);
        if (!state.dirty) resetExpenseForm();
      } catch (error) {
        showError(error);
      }
    }
  }
  document.addEventListener("visibilitychange", checkDates);
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) location.reload();
  });
  window.addEventListener("focus", checkDates);
  setInterval(checkDates, 60000);
  async function initialize() {
    state.user = await api("/me");
    updateDateLabel(state.user.timezone);
    await refreshBudgets();
  }
  initialize().catch(showError);
})();
