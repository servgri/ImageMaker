(function () {
  const app = document.getElementById("app");
  if (!app) return;

  const projectId = parseInt(app.dataset.projectId, 10);
  const activeJobs = new Map();
  const galleryItems = new Map();
  let allGalleryItems = [];
  let currentFilter = "all";
  let currentMode = "text-to-image";
  let sourcePath = null;
  let maskPath = null;
  let selectedScale = 4;
  let selectedSize = 1024;
  let currentPreview = null;
  let maskEditor = null;
  let galleryRequestId = 0;
  const mqDesktop = window.matchMedia("(min-width: 768px)");

  const UPLOAD_MODES = [
    "edit-image",
    "remove-bg",
    "inpaint-image",
    "watermark-image",
    "photo-to-3d",
    "upscale-image",
  ];
  const MASK_MODES = ["edit-image", "photo-to-3d", "inpaint-image", "watermark-image"];
  const MASK_REQUIRED = ["inpaint-image"];
  const PROMPT_REQUIRED = ["text-to-image", "edit-image"];
  const NEGATIVE_MODES = ["text-to-image", "edit-image"];
  const ADVANCED_MODES = ["text-to-image", "edit-image"];
  const EDIT_PARAM_MODES = ["edit-image"];

  const MODE_META = {
    "text-to-image": { label: "Генерация", iconClass: "mode-icon-generate" },
    "edit-image": { label: "Редактирование", iconClass: "mode-icon-edit" },
    "remove-bg": { label: "Удалить фон", iconClass: "mode-icon-bg" },
    "inpaint-image": { label: "Удалить объект", iconClass: "mode-icon-inpaint" },
    "watermark-image": { label: "Убрать водяной знак", iconClass: "mode-icon-watermark" },
    "photo-to-3d": { label: "3D-модель", iconClass: "mode-icon-3d" },
    "upscale-image": { label: "Увеличить", iconClass: "mode-icon-upscale" },
  };

  const FILTER_MAP = {
    all: () => true,
    "text-to-image": (item) => item.mode === "text-to-image",
    "edit-image": (item) => item.mode === "edit-image",
    "remove-bg": (item) => item.mode === "remove-bg",
    "inpaint-image": (item) => item.mode === "inpaint-image",
    "watermark-image": (item) => item.mode === "watermark-image",
    "photo-to-3d": (item) => item.mode === "photo-to-3d",
    "upscale-image": (item) => item.mode === "upscale-image",
  };

  const GENERATE_LABELS = {
    "text-to-image": "Сгенерировать",
    "edit-image": "Исправить",
    "remove-bg": "Удалить фон",
    "inpaint-image": "Удалить объект",
    "watermark-image": "Убрать водяной знак",
    "photo-to-3d": "Собрать 3D",
    "upscale-image": "Увеличить",
  };

  const STATUS_LABELS = {
    queued: "В очереди",
    pending: "Ожидание",
    running: "В работе",
    completed: "Готово",
    failed: "Ошибка",
  };

  const MASK_HINTS = {
    "edit-image": "Область правки (по желанию)",
    "photo-to-3d": "Область для 3D (по желанию)",
    "inpaint-image": "Закрасьте объект, который нужно убрать",
    "watermark-image": "Маска водяного знака (по желанию)",
  };

  const PROMPT_PLACEHOLDERS = {
    "text-to-image": "Опишите сцену: свет, стиль, композиция…",
    "edit-image": "Что изменить на фото…",
  };

  const EMPTY_INITIAL = "Опишите сцену или загрузите фото — результаты появятся здесь";
  const EMPTY_FILTERED = "В этом фильтре пока ничего нет";

  const els = {
    modeSelect: document.getElementById("mode-select"),
    modePicker: document.getElementById("mode-picker"),
    modeTrigger: document.getElementById("mode-trigger"),
    modeTriggerIcon: document.getElementById("mode-trigger-icon"),
    modeTriggerLabel: document.getElementById("mode-trigger-label"),
    modeMenu: document.getElementById("mode-menu"),
    promptSection: document.getElementById("prompt-section"),
    prompt: document.getElementById("prompt"),
    negativePrompt: document.getElementById("negative-prompt"),
    generateBtn: document.getElementById("generate-btn"),
    gallery: document.getElementById("gallery"),
    emptyState: document.getElementById("empty-state"),
    emptyStateText: document.getElementById("empty-state-text"),
    emptyShowAll: document.getElementById("empty-show-all"),
    uploadSection: document.getElementById("upload-section"),
    options3d: document.getElementById("options-3d"),
    optionsUpscale: document.getElementById("options-upscale"),
    optionsSize: document.getElementById("options-size"),
    maskSection: document.getElementById("mask-section"),
    maskLabel: document.getElementById("mask-label"),
    maskEditorRoot: document.getElementById("mask-editor-root"),
    negativeSection: document.getElementById("negative-section"),
    paramsSection: document.getElementById("params-section"),
    advancedWrap: document.getElementById("advanced-wrap"),
    paramSteps: document.getElementById("param-steps"),
    paramGuidance: document.getElementById("param-guidance"),
    dropZone: document.getElementById("drop-zone"),
    fileInput: document.getElementById("file-input"),
    sourcePreview: document.getElementById("source-preview"),
    sourcePreviewWrap: document.getElementById("source-preview-wrap"),
    progressBar: document.getElementById("progress-bar"),
    progressFill: document.getElementById("progress-fill"),
    progressMsg: document.getElementById("progress-msg"),
    ingredientsDrawer: document.getElementById("ingredients-drawer"),
    previewModal: document.getElementById("preview-modal"),
    previewMedia: document.getElementById("preview-media"),
    previewTitle: document.getElementById("preview-title"),
    previewMeta: document.getElementById("preview-meta"),
    previewPrompt: document.getElementById("preview-prompt"),
    previewNegative: document.getElementById("preview-negative"),
    previewDownload: document.getElementById("preview-download"),
    previewStatus: document.getElementById("preview-status"),
    previewActionsImage: document.getElementById("preview-actions-image"),
    previewActions3d: document.getElementById("preview-actions-3d"),
    rightPanel: document.getElementById("right-panel"),
    sheetBackdrop: document.getElementById("sheet-backdrop"),
    sheetToggle: document.getElementById("sheet-toggle"),
    closeSheet: document.getElementById("close-sheet"),
    filterTabs: document.getElementById("filter-tabs"),
  };

  function escapeHtml(value) {
    return String(value || "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[char]));
  }

  function modeLabel(mode) {
    return (MODE_META[mode] || {}).label || mode;
  }

  function statusLabel(status) {
    return STATUS_LABELS[status] || status || "";
  }

  function isDesktop() {
    return mqDesktop.matches;
  }

  function hasOutput(item) {
    return !!(item.output_path || item.preview_path);
  }

  function isCompletedWithOutput(item) {
    return item.status === "completed" && hasOutput(item);
  }

  function isFailed(item) {
    return item.status === "failed" || item.job?.status === "failed";
  }

  function isActiveJob(item) {
    const status = item.job?.status || item.status;
    return ["queued", "running", "pending"].includes(status);
  }

  function updateFabVisibility() {
    if (isDesktop()) {
      els.sheetToggle?.classList.add("hidden");
      return;
    }
    const sheetOpen = els.rightPanel?.classList.contains("sheet-open");
    const previewOpen = !els.previewModal?.classList.contains("hidden");
    els.sheetToggle?.classList.toggle("hidden", sheetOpen || previewOpen);
  }

  function setPanelInert(inert) {
    if (!els.rightPanel || isDesktop()) return;
    if (inert) {
      els.rightPanel.setAttribute("inert", "");
      els.rightPanel.setAttribute("aria-hidden", "true");
    } else {
      els.rightPanel.removeAttribute("inert");
      els.rightPanel.removeAttribute("aria-hidden");
    }
  }

  function focusFirstPanelControl() {
    const first = els.rightPanel?.querySelector(
      "button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled])"
    );
    first?.focus();
  }

  function openSheet() {
    els.rightPanel?.classList.add("sheet-open");
    if (els.sheetBackdrop) {
      els.sheetBackdrop.hidden = false;
      els.sheetBackdrop.classList.remove("hidden");
    }
    setPanelInert(false);
    if (!isDesktop()) {
      document.body.classList.add("overflow-hidden");
      focusFirstPanelControl();
    }
    updateFabVisibility();
  }

  function closeSheet() {
    els.rightPanel?.classList.remove("sheet-open");
    if (els.sheetBackdrop) {
      els.sheetBackdrop.hidden = true;
      els.sheetBackdrop.classList.add("hidden");
    }
    setPanelInert(true);
    document.body.classList.remove("overflow-hidden");
    updateFabVisibility();
  }

  function initMaskEditor() {
    if (!els.maskEditorRoot || maskEditor || typeof MaskEditor === "undefined") return;
    maskEditor = new MaskEditor(els.maskEditorRoot, {
      onChange: () => { maskPath = null; },
    });
  }

  function refreshMaskEditor() {
    if (!MASK_MODES.includes(currentMode) || !maskEditor) return;
    if (els.sourcePreview?.src && !els.sourcePreviewWrap?.classList.contains("hidden")) {
      maskEditor.loadImage(els.sourcePreview.src);
    }
  }

  function updateSourcePreview(url) {
    if (els.sourcePreview) {
      els.sourcePreview.src = url;
      els.sourcePreviewWrap?.classList.remove("hidden");
    }
    if (MASK_MODES.includes(currentMode)) {
      maskEditor?.loadImage(url);
    }
  }

  function updateModeTrigger(mode) {
    const meta = MODE_META[mode] || MODE_META["text-to-image"];
    els.modeTriggerLabel.textContent = meta.label;
    els.modeTriggerIcon.className = `mode-trigger-icon ${meta.iconClass}`;
    document.querySelectorAll(".mode-option").forEach((btn) => {
      btn.classList.toggle("mode-option-active", btn.dataset.mode === mode);
    });
  }

  function closeModeMenu() {
    els.modeMenu?.classList.add("hidden");
    els.modePicker?.classList.remove("mode-picker--open");
    els.modeTrigger?.setAttribute("aria-expanded", "false");
  }

  function openModeMenu() {
    els.modeMenu?.classList.remove("hidden");
    els.modePicker?.classList.add("mode-picker--open");
    els.modeTrigger?.setAttribute("aria-expanded", "true");
  }

  function setMode(mode) {
    currentMode = mode;
    maskPath = null;
    if (els.modeSelect) els.modeSelect.value = mode;
    updateModeTrigger(mode);
    closeModeMenu();

    const needsUpload = UPLOAD_MODES.includes(mode);
    const needsMask = MASK_MODES.includes(mode);
    const needsPrompt = PROMPT_REQUIRED.includes(mode) || mode === "edit-image";

    els.uploadSection?.classList.toggle("hidden", !needsUpload);
    els.options3d?.classList.toggle("hidden", mode !== "photo-to-3d");
    els.optionsUpscale?.classList.toggle("hidden", mode !== "upscale-image");
    els.optionsSize?.classList.toggle("hidden", mode !== "text-to-image");
    els.maskSection?.classList.toggle("hidden", !needsMask);
    els.promptSection?.classList.toggle("hidden", !needsPrompt);
    els.negativeSection?.classList.toggle("hidden", !NEGATIVE_MODES.includes(mode));
    els.advancedWrap?.classList.toggle("hidden", !ADVANCED_MODES.includes(mode));
    els.paramSteps?.classList.toggle("hidden", !EDIT_PARAM_MODES.includes(mode));
    els.paramGuidance?.classList.toggle("hidden", !EDIT_PARAM_MODES.includes(mode));

    if (els.prompt) {
      els.prompt.placeholder = PROMPT_PLACEHOLDERS[mode] || "";
    }
    if (els.maskLabel) {
      els.maskLabel.textContent = MASK_HINTS[mode] || "Область — закрасьте или выделите";
    }

    els.generateBtn.textContent = GENERATE_LABELS[mode] || "Сгенерировать";

    if (needsMask) {
      initMaskEditor();
      refreshMaskEditor();
    }
  }

  function setFilter(filter) {
    currentFilter = filter;
    document.querySelectorAll("[data-filter]").forEach((tab) => {
      tab.classList.toggle("filter-tab-active", tab.dataset.filter === filter);
    });
    renderGallery();
  }

  function showProgress(show) {
    els.progressBar.classList.toggle("hidden", !show);
  }

  function updateProgress(progress, message) {
    const pct = Math.max(0, Math.min(100, Math.round((progress || 0) * 100)));
    els.progressFill.style.width = `${pct}%`;
    els.progressBar.setAttribute("aria-valuenow", String(pct));
    els.progressMsg.textContent = message || "";
  }

  function progressRing(progress, message) {
    const pct = Math.max(0, Math.min(100, Math.round((progress || 0) * 100)));
    const dash = `${pct}, 100`;
    return `
      <div class="absolute inset-0 flex flex-col items-center justify-center bg-black/70" data-progress-overlay role="status">
        <svg viewBox="0 0 36 36" class="h-20 w-20 -rotate-90" aria-hidden="true">
          <circle cx="18" cy="18" r="15.5" fill="none" stroke="rgba(255,255,255,.12)" stroke-width="3"></circle>
          <circle cx="18" cy="18" r="15.5" fill="none" stroke="currentColor" stroke-width="3" stroke-dasharray="${dash}" class="text-neon-cyan"></circle>
        </svg>
        <span class="absolute text-sm font-medium">${pct}%</span>
        <p class="mt-3 max-w-[80%] truncate text-center text-[10px] text-muted">${escapeHtml(message || "В очереди")}</p>
      </div>
    `;
  }

  function failedOverlay(item) {
    const err = item.job?.error || item.error || "Не удалось выполнить";
    return `
      <div class="absolute inset-0 flex flex-col items-center justify-center bg-black/85 p-3 text-center">
        <p class="text-xs font-medium text-neon-magenta">Ошибка</p>
        <p class="mt-1 line-clamp-4 text-[10px] text-muted">${escapeHtml(err)}</p>
      </div>
    `;
  }

  function isTransparentMode(item) {
    return item.mode === "remove-bg";
  }

  function mediaMarkup(item) {
    if (item.mode === "photo-to-3d" && item.status === "completed") {
      return `<div class="flex h-full w-full items-center justify-center text-2xl text-neon-cyan">◆</div>`;
    }
    if (hasOutput(item)) {
      const checker = isTransparentMode(item) ? "bg-checkerboard" : "";
      return `<div class="h-full w-full ${checker}"><img src="/api/generations/${item.id}/download" class="h-full w-full object-cover" alt=""></div>`;
    }
    return `<div class="flex h-full w-full items-center justify-center text-xs text-muted">${escapeHtml(statusLabel(item.status))}</div>`;
  }

  function isImageItem(item) {
    return item.mode !== "photo-to-3d" && isCompletedWithOutput(item);
  }

  function cardActionsMarkup(item) {
    const completed = isCompletedWithOutput(item);
    const parts = [];

    if (completed) {
      parts.push('<button data-action="download" type="button" class="card-action text-neon-cyan" title="Скачать">Скачать</button>');
    }

    parts.push(`<button data-action="favorite" type="button" class="card-action ${item.is_favorite ? "text-neon-green" : "text-muted"}" title="В избранное">★</button>`);

    if (isImageItem(item)) {
      parts.push('<button data-action="ingredient" type="button" class="card-action text-muted" title="В референсы">Реф.</button>');
    }

    if (completed && item.mode === "photo-to-3d") {
      const meshes = (item.params || {}).mesh_paths || {};
      parts.push('<button data-action="view3d" type="button" class="card-action text-neon-cyan">3D</button>');
      if (meshes.fbx) {
        parts.push('<button data-action="dl-fbx" type="button" class="card-action text-neon-cyan">FBX</button>');
      }
      if (meshes.obj) {
        parts.push('<button data-action="dl-obj" type="button" class="card-action text-muted">OBJ</button>');
      }
    }

    if (isImageItem(item)) {
      parts.push('<button data-action="to-edit" type="button" class="card-action text-neon-cyan">Правка</button>');
    }

    return parts.join("");
  }

  function renderCard(item) {
    const job = item.job || {};
    const active = isActiveJob(item);
    const failed = isFailed(item);
    const card = document.createElement("div");
    card.id = `generation-${item.id}`;
    card.dataset.generationId = item.id;
    card.className = "card-interactive group relative aspect-square overflow-hidden";
    card.tabIndex = 0;
    card.setAttribute("role", "button");
    card.setAttribute("aria-label", item.prompt || modeLabel(item.mode));
    card.innerHTML = `
      ${mediaMarkup(item)}
      ${active ? progressRing(job.progress || 0, job.message || statusLabel(item.status)) : ""}
      ${failed ? failedOverlay(item) : ""}
      <button data-action="delete" type="button" class="card-action absolute right-2 top-2 bg-black/80 text-muted hover:text-neon-magenta md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100" aria-label="Удалить">×</button>
      <div class="absolute inset-x-0 bottom-0 bg-black/75 p-2">
        <p class="truncate text-[10px] text-white/80">${escapeHtml(item.prompt || modeLabel(item.mode))}</p>
        <div class="card-actions">${cardActionsMarkup(item)}</div>
      </div>
    `;

    card.addEventListener("click", (event) => {
      if (event.target.closest("button")) return;
      openPreview(item);
    });
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openPreview(item);
      }
    });
    card.querySelectorAll("button").forEach((btn) => btn.addEventListener("click", (event) => event.stopPropagation()));
    bindCardActions(card, item);
    return card;
  }

  function bindCardActions(card, item) {
    card.querySelector('[data-action="delete"]')?.addEventListener("click", () => deleteGeneration(item));
    card.querySelector('[data-action="download"]')?.addEventListener("click", () => {
      window.open(`/api/generations/${item.id}/download`, "_blank", "noopener");
    });
    card.querySelector('[data-action="favorite"]')?.addEventListener("click", async () => {
      const res = await fetch(`/api/generations/${item.id}/favorite`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_favorite: !item.is_favorite }),
      });
      if (!res.ok) {
        showToast("error", "Не удалось обновить избранное");
        return;
      }
      loadGallery();
    });
    card.querySelector('[data-action="ingredient"]')?.addEventListener("click", () => addIngredient(item));
    card.querySelector('[data-action="view3d"]')?.addEventListener("click", () => openPreview(item));
    card.querySelector('[data-action="to-edit"]')?.addEventListener("click", () => useAsSource(item, "edit-image", true));
    card.querySelector('[data-action="dl-obj"]')?.addEventListener("click", () => window.open(`/api/generations/${item.id}/download?format=obj`, "_blank", "noopener"));
    card.querySelector('[data-action="dl-fbx"]')?.addEventListener("click", () => window.open(`/api/generations/${item.id}/download?format=fbx`, "_blank", "noopener"));
  }

  function updateEmptyState(items) {
    const hasAnyItems = allGalleryItems.length > 0;
    const isFiltered = currentFilter !== "all";

    if (items.length > 0) {
      els.emptyState.classList.add("hidden");
      els.gallery.classList.remove("hidden");
      return;
    }

    els.gallery.classList.add("hidden");
    els.emptyState.classList.remove("hidden");

    if (isFiltered && hasAnyItems) {
      els.emptyStateText.textContent = EMPTY_FILTERED;
      els.emptyShowAll.classList.remove("hidden");
    } else {
      els.emptyStateText.textContent = EMPTY_INITIAL;
      els.emptyShowAll.classList.add("hidden");
    }
  }

  function renderGallery() {
    const predicate = FILTER_MAP[currentFilter] || FILTER_MAP.all;
    const items = allGalleryItems.filter(predicate);

    galleryItems.clear();
    els.gallery.innerHTML = "";
    updateEmptyState(items);

    items.forEach((item) => {
      galleryItems.set(item.id, item);
      els.gallery.appendChild(renderCard(item));
    });
  }

  async function loadGallery() {
    const requestId = ++galleryRequestId;
    try {
      const res = await fetch("/api/generations");
      if (!res.ok) {
        showToast("error", "Не удалось загрузить галерею");
        return;
      }
      const data = await res.json();
      if (requestId !== galleryRequestId) return;

      allGalleryItems = data;
      renderGallery();

      allGalleryItems.forEach((item) => {
        if (item.job && ["queued", "running", "pending"].includes(item.job.status)) {
          trackJob(item.job.id, item.id);
        }
      });
    } catch {
      if (requestId !== galleryRequestId) return;
      showToast("error", "Не удалось загрузить галерею");
    }
  }

  function mapStreamError(data) {
    const raw = data.error || data.message || "";
    if (raw === "Connection lost") return "Связь потеряна";
    return raw || "Ошибка";
  }

  function trackJob(jobId, generationId) {
    if (!jobId || activeJobs.has(jobId)) return;
    activeJobs.set(jobId, generationId);
    showProgress(true);
    updateProgress(0.02, "Запуск…");
    streamJob(jobId, (data) => {
      updateProgress(data.progress, data.message);
      updateQueuedCard(generationId, data);
      if (currentPreview?.id === generationId) {
        updatePreviewProgress(generationId, data);
      }
    }, async (data) => {
      activeJobs.delete(jobId);
      showProgress(activeJobs.size > 0);
      await loadGallery();
      if (data.status === "completed") {
        showToast("ready", "Готово", `#generation-${generationId}`, "Открыть");
      } else if (data.status === "failed") {
        showToast("error", mapStreamError(data), `#generation-${generationId}`, "Открыть");
      }
    });
  }

  function updateQueuedCard(generationId, data) {
    const item = galleryItems.get(generationId) || allGalleryItems.find((g) => g.id === generationId);
    const card = document.getElementById(`generation-${generationId}`);
    if (!item || !card) return;
    item.job = { ...(item.job || {}), ...data };
    card.querySelectorAll("[data-progress-overlay]").forEach((el) => el.remove());
    if (isActiveJob({ ...item, job: data })) {
      card.insertAdjacentHTML("beforeend", progressRing(data.progress || 0, data.message));
    }
  }

  function previewCloseButton() {
    return `
      <button type="button" id="preview-media-close"
        class="absolute right-3 top-3 z-10 flex h-8 w-8 min-h-8 min-w-8 items-center justify-center rounded-full bg-black/70 text-lg text-muted transition-colors hover:bg-black hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan/60"
        title="Закрыть" aria-label="Закрыть">×</button>
    `;
  }

  function previewErrorMarkup(item) {
    const err = item.job?.error || item.error || "Не удалось выполнить";
    return `
      <div class="flex max-w-sm flex-col items-center justify-center p-6 text-center">
        <p class="text-sm font-medium text-neon-magenta">Ошибка</p>
        <p class="mt-2 text-xs text-muted">${escapeHtml(err)}</p>
      </div>
    `;
  }

  function updatePreviewProgress(generationId, data) {
    if (!currentPreview || currentPreview.id !== generationId) return;
    if (hasOutput(currentPreview)) return;
    if (isFailed({ ...currentPreview, job: data })) {
      currentPreview.job = { ...(currentPreview.job || {}), ...data };
      els.previewMeta.textContent = `${modeLabel(currentPreview.mode)} · ${statusLabel("failed")}`;
      els.previewStatus.textContent = data.error || data.message || "";
      els.previewMedia.innerHTML = previewErrorMarkup(currentPreview);
      els.previewActionsImage?.classList.add("hidden");
      els.previewActions3d?.classList.add("hidden");
      els.previewDownload.classList.add("hidden");
      return;
    }
    currentPreview.job = { ...(currentPreview.job || {}), ...data };
    els.previewMeta.textContent = `${modeLabel(currentPreview.mode)} · ${statusLabel(data.status || currentPreview.status)}`;
    els.previewStatus.textContent = data.message || statusLabel(data.status) || "";
    els.previewMedia.innerHTML = `
      ${previewCloseButton()}
      ${progressRing(data.progress || 0, data.message || statusLabel(data.status))}
    `;
    document.getElementById("preview-media-close")?.addEventListener("click", (event) => {
      event.stopPropagation();
      closePreview();
    });
  }

  window.onJobStarted = (jobId, generationId) => {
    if (generationId) {
      trackJob(jobId, generationId);
      loadGallery();
    } else {
      trackJob(jobId, null);
    }
  };

  async function uploadFile(file) {
    const form = new FormData();
    form.append("file", file);
    form.append("project_id", projectId);
    const res = await fetch("/api/assets/upload", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) {
      showToast("error", data.error || "Не удалось загрузить");
      return null;
    }
    sourcePath = data.file_path;
    maskPath = null;
    updateSourcePreview(`/api/assets/${data.id}/download`);
    return data;
  }

  async function uploadMask() {
    if (!maskEditor?.hasMask()) return null;
    const blob = await maskEditor.exportMaskBlob();
    if (!blob) return null;
    const form = new FormData();
    form.append("file", blob, "mask.png");
    form.append("project_id", projectId);
    const res = await fetch("/api/assets/mask", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) {
      showToast("error", data.error || "Не удалось сохранить маску");
      return null;
    }
    maskPath = data.file_path;
    return data;
  }

  async function loadIngredients() {
    const res = await fetch(`/api/assets/${projectId}`);
    if (!res.ok) {
      showToast("error", "Не удалось загрузить референсы");
      return;
    }
    const assets = await res.json();
    const ingredients = assets.filter((a) => a.is_ingredient && a.asset_type === "image");

    els.ingredientsDrawer.innerHTML = "";
    if (!ingredients.length) {
      els.ingredientsDrawer.innerHTML = '<p class="col-span-3 text-[10px] text-muted">Пока нет сохранённых референсов</p>';
      return;
    }

    ingredients.forEach((a) => {
      const img = document.createElement("img");
      img.src = `/api/assets/${a.id}/download`;
      img.className = "aspect-square w-full cursor-pointer rounded-xl border border-subtle object-cover transition-all duration-200 hover:border-neon-cyan/50";
      img.title = a.name;
      img.alt = a.name || "Референс";
      img.addEventListener("error", () => img.remove());
      img.addEventListener("click", () => {
        sourcePath = a.file_path;
        maskPath = null;
        if (currentMode === "text-to-image") setMode("edit-image");
        updateSourcePreview(img.src);
      });
      els.ingredientsDrawer.appendChild(img);
    });
  }

  function seedValue() {
    const raw = document.getElementById("seed")?.value;
    return raw ? parseInt(raw, 10) : null;
  }

  function buildPayload() {
    if (currentMode === "text-to-image") {
      return {
        endpoint: "/api/generate/image",
        payload: {
          project_id: projectId,
          prompt: els.prompt.value,
          negative_prompt: els.negativePrompt.value,
          width: selectedSize,
          height: selectedSize,
          seed: seedValue(),
        },
      };
    }

    if (currentMode === "remove-bg") {
      return {
        endpoint: "/api/generate/remove-bg",
        payload: {
          project_id: projectId,
          source_path: sourcePath,
        },
      };
    }

    if (currentMode === "upscale-image") {
      return {
        endpoint: "/api/generate/upscale",
        payload: {
          project_id: projectId,
          source_path: sourcePath,
          scale: selectedScale,
        },
      };
    }

    if (currentMode === "inpaint-image" || currentMode === "watermark-image") {
      const payload = {
        project_id: projectId,
        source_path: sourcePath,
        task: currentMode === "watermark-image" ? "watermark" : "object",
      };
      if (maskPath) payload.mask_path = maskPath;
      const prompt = els.prompt?.value?.trim();
      if (prompt) payload.prompt = prompt;
      return { endpoint: "/api/generate/inpaint", payload };
    }

    if (currentMode === "edit-image") {
      return {
        endpoint: "/api/generate/edit",
        payload: {
          project_id: projectId,
          prompt: els.prompt.value,
          negative_prompt: els.negativePrompt.value,
          source_path: sourcePath,
          mask_path: maskPath || undefined,
          steps: parseInt(document.getElementById("steps").value, 10) || 28,
          guidance_scale: parseFloat(document.getElementById("guidance").value) || 7.5,
          seed: seedValue(),
        },
      };
    }

    return {
      endpoint: "/api/generate/3d",
      payload: {
        project_id: projectId,
        source_path: sourcePath,
        mask_path: maskPath || undefined,
        remove_background: document.getElementById("remove-bg")?.checked ?? true,
      },
    };
  }

  async function generate() {
    els.generateBtn.disabled = true;

    if (UPLOAD_MODES.includes(currentMode) && !sourcePath) {
      showToast("error", "Сначала загрузите фото");
      els.generateBtn.disabled = false;
      return;
    }

    if (PROMPT_REQUIRED.includes(currentMode) && !els.prompt.value.trim()) {
      const msg = currentMode === "edit-image" ? "Опишите, что исправить" : "Опишите сцену";
      showToast("error", msg);
      els.generateBtn.disabled = false;
      return;
    }

    if (MASK_MODES.includes(currentMode) && maskEditor?.hasMask()) {
      const maskResult = await uploadMask();
      if (!maskResult) {
        els.generateBtn.disabled = false;
        return;
      }
    } else if (MASK_REQUIRED.includes(currentMode)) {
      showToast("error", "Закрасьте объект на маске");
      els.generateBtn.disabled = false;
      return;
    } else {
      maskPath = null;
    }

    const { endpoint, payload } = buildPayload();
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast("error", data.error || "Ошибка");
        return;
      }
      if (data.job_id) {
        if (!isDesktop()) closeSheet();
        await loadGallery();
        trackJob(data.job_id, data.generation_id);
      }
    } catch (err) {
      showToast("error", err.message || "Ошибка");
    } finally {
      els.generateBtn.disabled = false;
    }
  }

  function setPreviewActionsVisibility(item) {
    const is3d = item.mode === "photo-to-3d";
    const completedImage = !is3d && isCompletedWithOutput(item);
    const completed3d = is3d && isCompletedWithOutput(item);

    els.previewActionsImage?.classList.toggle("hidden", !completedImage);
    els.previewActions3d?.classList.toggle("hidden", !completed3d);
    els.previewDownload.classList.toggle("hidden", is3d || !completedImage);
  }

  function openPreview(item) {
    currentPreview = item;
    const is3d = item.mode === "photo-to-3d";
    const failed = isFailed(item);
    const inProgress = !hasOutput(item) && isActiveJob(item);

    els.previewTitle.textContent = item.prompt || modeLabel(item.mode);
    els.previewMeta.textContent = `${modeLabel(item.mode)} · ${statusLabel(item.status)}`;
    els.previewPrompt.value = item.prompt || "";
    els.previewNegative.value = item.negative_prompt || "";
    els.previewDownload.href = `/api/generations/${item.id}/download`;
    els.previewStatus.textContent = item.job?.error || item.job?.message || statusLabel(item.status) || "";

    setPreviewActionsVisibility(item);

    const meshes = (item.params || {}).mesh_paths || {};
    const glb = document.getElementById("preview-dl-glb");
    const fbx = document.getElementById("preview-dl-fbx");
    const obj = document.getElementById("preview-dl-obj");
    if (glb) {
      glb.href = `/api/generations/${item.id}/preview.glb`;
      glb.classList.toggle("hidden", !(meshes.glb || item.preview_path));
    }
    if (fbx) {
      fbx.href = `/api/generations/${item.id}/download?format=fbx`;
      fbx.classList.toggle("hidden", !meshes.fbx);
    }
    if (obj) {
      obj.href = `/api/generations/${item.id}/download?format=obj`;
      obj.classList.toggle("hidden", !meshes.obj);
    }

    els.previewMedia.classList.remove("bg-checkerboard");

    if (failed) {
      els.previewMedia.innerHTML = previewErrorMarkup(item);
      els.previewActionsImage?.classList.add("hidden");
      els.previewActions3d?.classList.add("hidden");
      els.previewDownload.classList.add("hidden");
    } else if (is3d && isCompletedWithOutput(item)) {
      els.previewMedia.innerHTML = `<model-viewer src="/api/generations/${item.id}/preview.glb" camera-controls auto-rotate style="width:100%;height:100%;min-height:420px;background:#0a0a0a"></model-viewer>`;
    } else if (hasOutput(item)) {
      const checker = isTransparentMode(item) ? "bg-checkerboard rounded-xl p-2" : "";
      els.previewMedia.classList.toggle("bg-checkerboard", isTransparentMode(item));
      els.previewMedia.innerHTML = `<img src="/api/generations/${item.id}/download" class="max-h-full max-w-full rounded-xl ${checker}" alt="">`;
    } else if (inProgress) {
      els.previewMedia.innerHTML = `
        ${previewCloseButton()}
        ${progressRing(item.job?.progress || 0, item.job?.message || statusLabel(item.status))}
      `;
      document.getElementById("preview-media-close")?.addEventListener("click", (event) => {
        event.stopPropagation();
        closePreview();
      });
    } else {
      els.previewMedia.innerHTML = previewErrorMarkup(item);
      els.previewActionsImage?.classList.add("hidden");
      els.previewActions3d?.classList.add("hidden");
      els.previewDownload.classList.add("hidden");
    }

    els.previewModal.classList.remove("hidden");
    els.previewModal.setAttribute("aria-hidden", "false");
    updateFabVisibility();
  }

  function closePreview() {
    currentPreview = null;
    els.previewMedia.classList.remove("bg-checkerboard");
    els.previewModal.classList.add("hidden");
    els.previewModal.setAttribute("aria-hidden", "true");
    updateFabVisibility();
  }

  function useAsSource(item, mode, closeModal = false) {
    if (!hasOutput(item)) {
      showToast("error", "Результат ещё не готов");
      return;
    }
    sourcePath = item.output_path || item.preview_path;
    maskPath = null;
    setMode(mode);
    updateSourcePreview(`/api/generations/${item.id}/download`);
    if (item.prompt) els.prompt.value = item.prompt;
    if (closeModal) closePreview();
    if (!isDesktop()) openSheet();
  }

  async function addIngredient(item) {
    if (item.mode === "photo-to-3d") {
      showToast("error", "3D-модель нельзя сохранить как референс");
      return;
    }
    const res = await fetch(`/api/generations/${item.id}/ingredient`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      showToast("error", data.error || "Не удалось сохранить референс");
      return;
    }
    loadIngredients();
  }

  async function deleteGeneration(item) {
    const ok = await showConfirm({
      title: "Удалить результат?",
      message: "",
      confirmLabel: "Удалить",
      cancelLabel: "Отмена",
      destructive: true,
    });
    if (!ok) return;

    const res = await fetch(`/api/generations/${item.id}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) {
      showToast("error", data.error || "Не удалось удалить");
      return;
    }

    allGalleryItems = allGalleryItems.filter((g) => g.id !== item.id);
    galleryItems.delete(item.id);
    document.getElementById(`generation-${item.id}`)?.remove();
    renderGallery();
    loadIngredients();
    if (currentPreview?.id === item.id) closePreview();
  }

  function setupSheet() {
    els.sheetToggle?.addEventListener("click", () => {
      if (els.rightPanel?.classList.contains("sheet-open")) closeSheet();
      else openSheet();
    });
    els.closeSheet?.addEventListener("click", closeSheet);
    els.sheetBackdrop?.addEventListener("click", closeSheet);

    mqDesktop.addEventListener("change", (event) => {
      if (event.matches) {
        closeSheet();
        els.rightPanel?.removeAttribute("inert");
        els.rightPanel?.removeAttribute("aria-hidden");
      } else {
        if (!els.rightPanel?.classList.contains("sheet-open")) {
          setPanelInert(true);
        }
        updateFabVisibility();
      }
    });

    if (isDesktop()) {
      els.rightPanel?.removeAttribute("inert");
      els.rightPanel?.removeAttribute("aria-hidden");
    } else {
      setPanelInert(true);
    }

    updateFabVisibility();
  }

  function setupModePicker() {
    els.modeTrigger?.addEventListener("click", (event) => {
      event.stopPropagation();
      const isOpen = !els.modeMenu?.classList.contains("hidden");
      if (isOpen) closeModeMenu();
      else openModeMenu();
    });

    document.querySelectorAll(".mode-option").forEach((btn) => {
      btn.addEventListener("click", () => setMode(btn.dataset.mode));
    });

    document.addEventListener("click", (event) => {
      if (!els.modePicker?.contains(event.target)) closeModeMenu();
    });
  }

  function setupFilterTabs() {
    els.filterTabs?.querySelectorAll("[data-filter]").forEach((tab) => {
      tab.addEventListener("click", () => setFilter(tab.dataset.filter));
    });
  }

  function setupScaleChips() {
    document.querySelectorAll("[data-scale]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedScale = parseInt(btn.dataset.scale, 10) || 4;
        document.querySelectorAll("[data-scale]").forEach((b) => {
          b.classList.toggle("chip-active", b === btn);
        });
      });
    });
  }

  function setupSizeChips() {
    document.querySelectorAll("[data-size]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedSize = parseInt(btn.dataset.size, 10) || 1024;
        document.querySelectorAll("[data-size]").forEach((b) => {
          b.classList.toggle("chip-active", b === btn);
        });
      });
    });
  }

  function bindPreviewActions() {
    document.getElementById("close-preview")?.addEventListener("click", closePreview);
    els.previewModal?.addEventListener("click", (event) => {
      if (event.target === els.previewModal) closePreview();
    });

    document.querySelector('[data-preview-action="edit"]')?.addEventListener("click", () => {
      if (!currentPreview) return;
      els.prompt.value = els.previewPrompt.value;
      els.negativePrompt.value = els.previewNegative.value;
      useAsSource(currentPreview, "edit-image", true);
    });

    document.querySelector('[data-preview-action="remove-bg"]')?.addEventListener("click", () => {
      if (!currentPreview) return;
      useAsSource(currentPreview, "remove-bg", true);
    });

    document.querySelector('[data-preview-action="to3d"]')?.addEventListener("click", () => {
      if (!currentPreview) return;
      useAsSource(currentPreview, "photo-to-3d", true);
    });

    document.querySelector('[data-preview-action="upscale"]')?.addEventListener("click", () => {
      if (!currentPreview) return;
      useAsSource(currentPreview, "upscale-image", true);
    });

    document.querySelector('[data-preview-action="remove-object"]')?.addEventListener("click", () => {
      if (!currentPreview) return;
      useAsSource(currentPreview, "inpaint-image", true);
    });

    document.querySelector('[data-preview-action="remove-watermark"]')?.addEventListener("click", () => {
      if (!currentPreview) return;
      useAsSource(currentPreview, "watermark-image", true);
    });

    document.querySelector('[data-preview-action="ingredient"]')?.addEventListener("click", () => {
      if (currentPreview) addIngredient(currentPreview);
    });
  }

  document.addEventListener("imagestudio:open-generation", (event) => {
    const id = event.detail?.id;
    if (!id) return;
    const item = galleryItems.get(id) || allGalleryItems.find((g) => g.id === id);
    if (item) openPreview(item);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    closeModeMenu();
    if (!els.previewModal?.classList.contains("hidden")) {
      closePreview();
      return;
    }
    if (!isDesktop() && els.rightPanel?.classList.contains("sheet-open")) {
      closeSheet();
    }
  });

  els.generateBtn.addEventListener("click", generate);

  els.emptyShowAll?.addEventListener("click", () => setFilter("all"));

  els.dropZone?.addEventListener("dragover", (e) => {
    e.preventDefault();
    els.dropZone.classList.add("border-neon-cyan/40");
  });
  els.dropZone?.addEventListener("dragleave", () => els.dropZone.classList.remove("border-neon-cyan/40"));
  els.dropZone?.addEventListener("drop", (e) => {
    e.preventDefault();
    els.dropZone.classList.remove("border-neon-cyan/40");
    if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]);
  });
  els.fileInput?.addEventListener("change", (e) => {
    if (e.target.files[0]) uploadFile(e.target.files[0]);
  });

  document.getElementById("toggle-ingredients")?.addEventListener("click", () => {
    els.ingredientsDrawer.classList.toggle("hidden");
    loadIngredients();
  });

  document.getElementById("toggle-advanced")?.addEventListener("click", () => {
    const toggle = document.getElementById("toggle-advanced");
    const open = els.paramsSection.classList.toggle("hidden");
    toggle?.classList.toggle("advanced-toggle--open", !open);
  });

  initMaskEditor();
  setupFilterTabs();
  setupModePicker();
  setupScaleChips();
  setupSizeChips();
  setupSheet();
  bindPreviewActions();
  setMode("text-to-image");
  loadGallery();
})();
