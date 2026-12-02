"use strict";

const STATE = {
  models: [],
  jobs: {},
  selectedTagByModel: {},
  pendingDeleteTag: "",
  pollTimer: null,
};

const POLL_INTERVAL_MS = 2000;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function getSelectedVariant(model) {
  const chosen = STATE.selectedTagByModel[model.name] || model.recommended_tag;
  return model.variants.find((v) => v.tag === chosen) || model.variants[0];
}

function showBanner(message) {
  const banner = document.getElementById("alert-banner");
  banner.hidden = !message;
  banner.textContent = message || "";
}

function renderHardware(data) {
  const hw = data.hardware;
  document.getElementById("hw-arch").textContent = hw.arch.toUpperCase();
  document.getElementById("hw-ram").textContent = `${hw.total_ram_gb} GB (${hw.available_ram_gb} GB free)`;
  document.getElementById("hw-gpu").textContent = hw.gpu_name ? `${hw.gpu_name} (${hw.gpu_vram_gb} GB)` : "CPU Only";
  document.getElementById("catalog-source").textContent = data.catalog_source === "ollama.com" ? "Live (ollama.com)" : "Built-in Catalog";
  const badge = document.getElementById("daemon-badge");
  badge.textContent = data.daemon_online ? "Ollama Online" : "Ollama Starting...";
  badge.className = data.daemon_online ? "badge badge-fits" : "badge badge-tight";
}

function buildModelHeaderCell(model) {
  const th = el("th");
  th.scope = "row";
  th.append(el("strong", "", model.name), el("span", "model-desc", model.description));
  const capsWrap = el("div", "cap-tags");
  for (const cap of model.capabilities) {
    capsWrap.append(el("span", "cap-tag", cap));
  }
  th.append(capsWrap);
  return th;
}

function syncVariantSelect(cell, model, onChange) {
  let select = cell.querySelector("select");
  if (!select) {
    select = el("select");
    select.setAttribute("aria-label", `Select tag for ${model.name}`);
    select.addEventListener("change", () => {
      STATE.selectedTagByModel[model.name] = select.value;
      onChange();
    });
    cell.replaceChildren(select);
  }
  const activeTag = getSelectedVariant(model).tag;
  const labels = model.variants.map((v) => {
    const suffix = v.installed ? " (Installed)" : (v.tag === model.recommended_tag ? " (Best fit)" : "");
    return { value: v.tag, text: `${v.tag}${suffix}` };
  });
  if (select.options.length !== labels.length) {
    select.replaceChildren(...labels.map((item) => {
      const opt = el("option", "", item.text);
      opt.value = item.value;
      return opt;
    }));
  } else {
    labels.forEach((item, idx) => { select.options[idx].textContent = item.text; });
  }
  select.value = activeTag;
}

function renderActionCell(td, variant) {
  td.replaceChildren();
  const group = el("div", "action-group");
  const job = STATE.jobs[variant.full_name];
  if (job && job.state === "running") {
    const wrap = el("div", "progress-wrap");
    const bar = document.createElement("progress");
    bar.max = 100;
    bar.value = job.percent || 0;
    wrap.append(el("div", "", `${job.status} (${job.percent || 0}%)`), bar);
    group.append(wrap);
  } else if (variant.installed) {
    group.append(el("span", "badge badge-fits", "Installed"));
    const delBtn = el("button", "btn btn-danger", "Delete");
    delBtn.type = "button";
    delBtn.addEventListener("click", () => openDeleteDialog(variant.full_name));
    group.append(delBtn);
  } else {
    const pullBtn = el("button", "btn btn-primary", "Pull");
    pullBtn.type = "button";
    pullBtn.addEventListener("click", () => triggerPull(variant.full_name));
    group.append(pullBtn);
  }
  td.append(group);
}

function updateRowCells(tr, model) {
  const variant = getSelectedVariant(model);
  tr.cells[2].textContent = `~${variant.required_gb} GB`;
  const fitBadge = el("span", `badge badge-${variant.compatibility.status}`, variant.compatibility.label);
  tr.cells[3].replaceChildren(fitBadge);
  tr.cells[4].textContent = `${model.pulls_text} pulls`;
  renderActionCell(tr.cells[5], variant);
}

function createOrUpdateRow(existingRows, model) {
  let tr = existingRows.get(model.name);
  if (!tr) {
    tr = document.createElement("tr");
    tr.dataset.modelName = model.name;
    tr.append(buildModelHeaderCell(model), el("td"), el("td"), el("td"), el("td"), el("td"));
  }
  syncVariantSelect(tr.cells[1], model, () => applyFilterAndSort(false));
  updateRowCells(tr, model);
  return tr;
}

function matchesFilter(model, query, filterMode) {
  const variant = getSelectedVariant(model);
  const textMatch = !query || model.name.toLowerCase().includes(query) ||
    model.description.toLowerCase().includes(query) || model.capabilities.some((c) => c.includes(query));
  if (!textMatch) return false;
  if (filterMode === "fits") return variant.compatibility.status === "fits";
  if (filterMode === "compatible") return variant.compatibility.status !== "too_large";
  if (filterMode === "installed") return variant.installed || model.installed_count > 0;
  return true;
}

function compareModels(a, b, sortMode) {
  const va = getSelectedVariant(a);
  const vb = getSelectedVariant(b);
  if (sortMode === "popular") return (b.pulls_count - a.pulls_count) || a.name.localeCompare(b.name);
  if (sortMode === "memory") return (va.required_gb - vb.required_gb) || (b.pulls_count - a.pulls_count);
  return (va.compatibility.rank - vb.compatibility.rank) || (b.pulls_count - a.pulls_count);
}

function reorderDomNodes(container, orderedNodes) {
  const canMove = typeof container.moveBefore === "function" && Boolean(container.isConnected);
  const keep = new Set(orderedNodes);
  for (const child of Array.from(container.children)) {
    if (!keep.has(child)) child.remove();
  }
  for (const node of orderedNodes) {
    if (canMove && node.parentNode === container) {
      try {
        container.moveBefore(node, null);
      } catch {
        container.append(node);
      }
    } else {
      container.append(node);
    }
  }
}

function applyFilterAndSort(announce) {
  const tbody = document.getElementById("models-tbody");
  const query = document.getElementById("search-input").value.trim().toLowerCase();
  const filterMode = document.getElementById("compat-filter").value;
  const sortMode = document.getElementById("sort-select").value;
  const rowMap = new Map(Array.from(tbody.rows, (r) => [r.dataset.modelName, r]));
  const sorted = [...STATE.models].sort((a, b) => compareModels(a, b, sortMode));
  const orderedRows = sorted.map((m) => {
    const tr = createOrUpdateRow(rowMap, m);
    tr.hidden = !matchesFilter(m, query, filterMode);
    return tr;
  });
  const performReorder = () => reorderDomNodes(tbody, orderedRows);
  if (announce && sorted.length <= 200 && document.startViewTransition) {
    document.startViewTransition(performReorder);
  } else {
    performReorder();
  }
  if (announce) {
    const visibleCount = orderedRows.filter((r) => !r.hidden).length;
    const sortEl = document.getElementById("sort-select");
    const sortLabel = sortEl.options[sortEl.selectedIndex].text;
    document.getElementById("reorder-status").textContent = `Sorted by ${sortLabel}, ${visibleCount} models`;
  }
}

async function loadOverview(forceRefresh = false) {
  try {
    const suffix = forceRefresh ? "?refresh=1" : "";
    const res = await fetch(`./api/overview${suffix}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to load catalog");
    STATE.models = data.models || [];
    STATE.jobs = data.jobs || {};
    showBanner("");
    renderHardware(data);
    applyFilterAndSort(false);
    syncPolling();
  } catch (err) {
    showBanner(`Connection warning: ${err.message}`);
  }
}

function syncPolling() {
  const hasRunning = Object.values(STATE.jobs).some((j) => j.state === "running");
  if (hasRunning && !STATE.pollTimer) {
    STATE.pollTimer = setInterval(() => loadOverview(false), POLL_INTERVAL_MS);
  } else if (!hasRunning && STATE.pollTimer) {
    clearInterval(STATE.pollTimer);
    STATE.pollTimer = null;
  }
}

async function triggerPull(modelTag) {
  showBanner("");
  const res = await fetch("./api/pull", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model: modelTag }),
  });
  const data = await res.json();
  if (!res.ok) {
    showBanner(data.error || "Unable to start model pull.");
    return;
  }
  STATE.jobs[modelTag] = data.job;
  applyFilterAndSort(false);
  syncPolling();
}

function openDeleteDialog(modelTag) {
  STATE.pendingDeleteTag = modelTag;
  document.getElementById("delete-dialog-desc").textContent =
    `Delete "${modelTag}" from local storage? You can pull it again anytime.`;
  document.getElementById("delete-dialog").showModal();
}

function setupDialogLightDismissFallback(dialog) {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  const isOutside = (e) => {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  let pressedOut = false;
  dialog.addEventListener("pointerdown", (e) => { pressedOut = isOutside(e); });
  dialog.addEventListener("pointerup", (e) => { if (pressedOut && isOutside(e)) dialog.close(); });
}

function initEvents() {
  document.getElementById("search-input").addEventListener("input", () => applyFilterAndSort(true));
  document.getElementById("compat-filter").addEventListener("change", () => applyFilterAndSort(true));
  document.getElementById("sort-select").addEventListener("change", () => applyFilterAndSort(true));
  document.getElementById("refresh-btn").addEventListener("click", () => loadOverview(true));
  document.getElementById("custom-pull-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById("custom-model-input");
    if (input.value.trim()) triggerPull(input.value.trim());
    input.value = "";
  });
  const dialog = document.getElementById("delete-dialog");
  setupDialogLightDismissFallback(dialog);
  dialog.addEventListener("close", async () => {
    const choice = dialog.returnValue;
    dialog.returnValue = "";
    if (choice !== "delete" || !STATE.pendingDeleteTag) return;
    const res = await fetch("./api/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: STATE.pendingDeleteTag }),
    });
    if (!res.ok) showBanner("Failed to delete model.");
    await loadOverview(false);
  });
}

initEvents();
loadOverview(false);
