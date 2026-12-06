const MODEL_CONFIG_STORAGE_KEY = "event_finder_model_config_v1";
const HISTORY_STORAGE_KEY = "event_finder_opt_history_v1";
const MAX_HISTORY_ITEMS = 20;

const MODEL_PRESETS = {
  deepseek: { base_url: "https://api.deepseek.com/v1", model: "deepseek-flash" },
  "deepseek-chat": { base_url: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  openai: { base_url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  dashscope: { base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  "dashscope-vl": { base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-vl-max" },
  siliconflow: { base_url: "https://api.siliconflow.cn/v1", model: "Qwen/Qwen2.5-72B-Instruct" },
  "siliconflow-vl": { base_url: "https://api.siliconflow.cn/v1", model: "Qwen/Qwen2.5-VL-72B-Instruct" },
};

const state = {
  catalog: null,
  health: null,
  libSector: "",
  libL1: "",
  libraryOpen: false,
  imageDataUrl: "",
  imageName: "",
  topChoice: null,
  lastChoices: [],
  lastClassifyQuery: "",
  lastImageScene: "",
  selectedChoiceId: "",
  debounceTimer: null,
  modelConfig: loadStoredModelConfig(),
  optHistory: loadOptimizationHistory(),
  activeHistoryId: "",
  historyCollapsed: false,
};

const els = {
  modeBadge: document.getElementById("modeBadge"),
  toggleModelBtn: document.getElementById("toggleModelBtn"),
  toggleKbBtn: document.getElementById("toggleKbBtn"),
  modelPanel: document.getElementById("modelPanel"),
  closeModelBtn: document.getElementById("closeModelBtn"),
  textPresetSelect: document.getElementById("textPresetSelect"),
  textApiKeyInput: document.getElementById("textApiKeyInput"),
  textBaseUrlInput: document.getElementById("textBaseUrlInput"),
  textModelInput: document.getElementById("textModelInput"),
  testTextModelBtn: document.getElementById("testTextModelBtn"),
  textTestStatus: document.getElementById("textTestStatus"),
  visionSameAsTextToggle: document.getElementById("visionSameAsTextToggle"),
  visionFieldsWrap: document.getElementById("visionFieldsWrap"),
  visionPresetSelect: document.getElementById("visionPresetSelect"),
  visionApiKeyInput: document.getElementById("visionApiKeyInput"),
  visionBaseUrlInput: document.getElementById("visionBaseUrlInput"),
  visionModelInput: document.getElementById("visionModelInput"),
  testVisionModelBtn: document.getElementById("testVisionModelBtn"),
  visionTestStatus: document.getElementById("visionTestStatus"),
  saveModelsBtn: document.getElementById("saveModelsBtn"),
  resetModelsBtn: document.getElementById("resetModelsBtn"),
  modelConfigStatus: document.getElementById("modelConfigStatus"),
  kbPanel: document.getElementById("kbPanel"),
  closeKbBtn: document.getElementById("closeKbBtn"),
  kbSummaryText: document.getElementById("kbSummaryText"),
  kbFileInput: document.getElementById("kbFileInput"),
  kbModeSelect: document.getElementById("kbModeSelect"),
  kbSourceInput: document.getElementById("kbSourceInput"),
  uploadKbBtn: document.getElementById("uploadKbBtn"),
  downloadTemplateBtn: document.getElementById("downloadTemplateBtn"),
  resetKbBtn: document.getElementById("resetKbBtn"),
  kbUploadStatus: document.getElementById("kbUploadStatus"),
  statsText: document.getElementById("statsText"),
  dropZone: document.getElementById("dropZone"),
  queryInput: document.getElementById("queryInput"),
  classifyBtn: document.getElementById("classifyBtn"),
  imageInput: document.getElementById("imageInput"),
  imagePreviewBox: document.getElementById("imagePreviewBox"),
  imagePreviewImg: document.getElementById("imagePreviewImg"),
  imagePreviewName: document.getElementById("imagePreviewName"),
  removeImageBtn: document.getElementById("removeImageBtn"),
  searchForm: document.getElementById("searchForm"),
  clearBtn: document.getElementById("clearBtn"),
  useLlmToggle: document.getElementById("useLlmToggle"),
  sectorTabs: document.getElementById("sectorTabs"),
  l1Pills: document.getElementById("l1Pills"),
  statusBanner: document.getElementById("statusBanner"),
  reportBox: document.getElementById("reportBox"),
  reportTitle: document.getElementById("reportTitle"),
  reportBadge: document.getElementById("reportBadge"),
  reportCharCount: document.getElementById("reportCharCount"),
  placeholderWarn: document.getElementById("placeholderWarn"),
  optimizedDescInput: document.getElementById("optimizedDescInput"),
  copyReportBtn: document.getElementById("copyReportBtn"),
  copyReportWithTagBtn: document.getElementById("copyReportWithTagBtn"),
  reoptimizePromptInput: document.getElementById("reoptimizePromptInput"),
  reoptimizeBtn: document.getElementById("reoptimizeBtn"),
  historyBox: document.getElementById("historyBox"),
  historyCountBadge: document.getElementById("historyCountBadge"),
  toggleHistoryBtn: document.getElementById("toggleHistoryBtn"),
  clearHistoryBtn: document.getElementById("clearHistoryBtn"),
  historyList: document.getElementById("historyList"),
  queryResultsBox: document.getElementById("queryResultsBox"),
  resultsTitle: document.getElementById("resultsTitle"),
  resultsCount: document.getElementById("resultsCount"),
  resultsList: document.getElementById("resultsList"),
  moreResultsBox: document.getElementById("moreResultsBox"),
  moreResultsSummary: document.getElementById("moreResultsSummary"),
  moreResultsList: document.getElementById("moreResultsList"),
  librarySection: document.getElementById("librarySection"),
  libraryCount: document.getElementById("libraryCount"),
  toggleLibraryBtn: document.getElementById("toggleLibraryBtn"),
  libraryBody: document.getElementById("libraryBody"),
  libraryList: document.getElementById("libraryList"),
  toast: document.getElementById("toast"),
};

function defaultModelConfig() {
  return {
    text: { api_key: "", base_url: "", model: "" },
    visionSameAsText: false,
    vision: { api_key: "", base_url: "", model: "" },
  };
}

function loadOptimizationHistory() {
  try {
    const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.slice(0, MAX_HISTORY_ITEMS) : [];
  } catch {
    return [];
  }
}

function saveOptimizationHistory() {
  try {
    localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(state.optHistory.slice(0, MAX_HISTORY_ITEMS)));
  } catch {
    // Ignore storage quota errors
  }
}

function loadStoredModelConfig() {
  try {
    const raw = localStorage.getItem(MODEL_CONFIG_STORAGE_KEY);
    if (!raw) return defaultModelConfig();
    const parsed = JSON.parse(raw);
    return {
      text: {
        api_key: String(parsed?.text?.api_key || ""),
        base_url: String(parsed?.text?.base_url || ""),
        model: String(parsed?.text?.model || ""),
      },
      visionSameAsText: Boolean(parsed?.visionSameAsText),
      vision: {
        api_key: String(parsed?.vision?.api_key || ""),
        base_url: String(parsed?.vision?.base_url || ""),
        model: String(parsed?.vision?.model || ""),
      },
    };
  } catch {
    return defaultModelConfig();
  }
}

function hasCustomFields(cfg) {
  return Boolean(cfg && (cfg.api_key || cfg.base_url || cfg.model));
}

function readModelConfigFromInputs() {
  return {
    text: {
      api_key: els.textApiKeyInput.value.trim(),
      base_url: els.textBaseUrlInput.value.trim(),
      model: els.textModelInput.value.trim(),
    },
    visionSameAsText: els.visionSameAsTextToggle.checked,
    vision: {
      api_key: els.visionApiKeyInput.value.trim(),
      base_url: els.visionBaseUrlInput.value.trim(),
      model: els.visionModelInput.value.trim(),
    },
  };
}

function syncModelInputsFromState() {
  const mc = state.modelConfig;
  els.textApiKeyInput.value = mc.text.api_key;
  els.textBaseUrlInput.value = mc.text.base_url;
  els.textModelInput.value = mc.text.model;
  els.visionSameAsTextToggle.checked = mc.visionSameAsText;
  els.visionApiKeyInput.value = mc.vision.api_key;
  els.visionBaseUrlInput.value = mc.vision.base_url;
  els.visionModelInput.value = mc.vision.model;
  els.visionFieldsWrap.classList.toggle("hidden", mc.visionSameAsText);
}

function buildModelOverrides(configObj = state.modelConfig) {
  const payload = {};
  if (hasCustomFields(configObj.text)) {
    payload.llm_config = { ...configObj.text };
  }
  if (configObj.visionSameAsText && hasCustomFields(configObj.text)) {
    payload.vision_config = { ...configObj.text };
  } else if (hasCustomFields(configObj.vision)) {
    payload.vision_config = { ...configObj.vision };
  }
  return payload;
}

function updateModeBadge(health = state.health) {
  const mc = state.modelConfig;
  const customTextOn = Boolean(mc.text.api_key);
  const customVisionOn = mc.visionSameAsText ? customTextOn : Boolean(mc.vision.api_key);
  const textEnabled = customTextOn || Boolean(health?.llm_enabled);
  const visionEnabled = customVisionOn || Boolean(health?.vision_enabled);
  const textModel = mc.text.model || health?.llm_model || "自定义";
  const visionModel =
    (mc.visionSameAsText ? mc.text.model : mc.vision.model) || health?.vision_model || textModel;

  els.toggleModelBtn.textContent =
    hasCustomFields(mc.text) || hasCustomFields(mc.vision) ? "模型配置（已自定义）" : "模型配置";

  if (visionEnabled && textEnabled) {
    const tag = customTextOn || customVisionOn ? "自定义/默认" : "已启用";
    els.modeBadge.textContent = `AI 识图+优化${tag} (${textModel} / ${visionModel})`;
    els.modeBadge.classList.add("llm-on");
  } else if (visionEnabled) {
    els.modeBadge.textContent = `AI 识图已启用 (${visionModel})`;
    els.modeBadge.classList.add("llm-on");
  } else if (textEnabled) {
    els.modeBadge.textContent = `AI 文字模型已启用 (${textModel})`;
    els.modeBadge.classList.add("llm-on");
  } else {
    els.modeBadge.textContent = "本地智能匹配模式（可点击模型配置填入 Key）";
    els.modeBadge.classList.remove("llm-on");
  }
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(msg) {
  els.toast.textContent = msg;
  els.toast.classList.remove("hidden");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => els.toast.classList.add("hidden"), 2000);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(`已复制：${text.slice(0, 32)}${text.length > 32 ? "..." : ""}`);
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
    showToast(`已复制：${text.slice(0, 32)}${text.length > 32 ? "..." : ""}`);
  }
}

function compressImageFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("读取图片失败"));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("无法解析该图片格式"));
      img.onload = () => {
        const maxSide = 1600;
        let { width, height } = img;
        if (width > maxSide || height > maxSide) {
          const ratio = Math.min(maxSide / width, maxSide / height);
          width = Math.round(width * ratio);
          height = Math.round(height * ratio);
        }
        const canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, width, height);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}

async function handleImageSelected(file) {
  if (!file || !file.type.startsWith("image/")) {
    showToast("请选择或粘贴图片文件");
    return;
  }
  try {
    const dataUrl = await compressImageFile(file);
    state.imageDataUrl = dataUrl;
    state.imageName = file.name || "剪贴板图片.jpg";
    els.imagePreviewImg.src = dataUrl;
    const kb = Math.round((dataUrl.length * 3) / 4 / 1024);
    els.imagePreviewName.textContent = `${state.imageName}（约 ${kb} KB）`;
    els.imagePreviewBox.classList.remove("hidden");
    await runClassify();
  } catch (err) {
    showToast(err.message || "图片处理失败");
  }
}

function clearSelectedImage() {
  state.imageDataUrl = "";
  state.imageName = "";
  els.imageInput.value = "";
  els.imagePreviewImg.removeAttribute("src");
  els.imagePreviewBox.classList.add("hidden");
}

function renderSectorTabs() {
  const sectors = state.catalog?.sectors || [];
  const total = state.catalog?.total_items || 0;
  els.sectorTabs.innerHTML = [
    `<button type="button" class="sector-tab ${state.libSector === "" ? "active" : ""}" data-sector="">全部板块 (${total})</button>`,
    ...sectors.map((s) => {
      const active = state.libSector === s.name ? "active" : "";
      return `<button type="button" class="sector-tab ${active}" data-sector="${escapeHtml(s.name)}">${escapeHtml(s.name)} (${escapeHtml(s.code_range)})</button>`;
    }),
  ].join("");
}

function renderL1Pills() {
  const cats = (state.catalog?.l1_categories || []).filter(
    (c) => !state.libSector || c.sector === state.libSector
  );
  els.l1Pills.innerHTML = [
    `<button type="button" class="l1-pill ${state.libL1 === "" ? "active" : ""}" data-l1="">全部一级分类</button>`,
    ...cats.map((c) => {
      const active = state.libL1 === c.code ? "active" : "";
      return `<button type="button" class="l1-pill ${active}" data-l1="${escapeHtml(c.code)}">${escapeHtml(c.code)} ${escapeHtml(c.name)} (${c.count})</button>`;
    }),
  ].join("");
}

async function renderLibrary() {
  els.toggleLibraryBtn.textContent = state.libraryOpen ? "收起学习" : "展开学习";
  els.libraryBody.classList.toggle("hidden", !state.libraryOpen);
  if (!state.libraryOpen) {
    const total = state.catalog?.total_items || 0;
    const l1Count = state.catalog?.l1_categories?.length || 0;
    els.libraryCount.textContent = `共 ${l1Count} 类 / ${total} 条`;
    return;
  }
  const params = new URLSearchParams({
    q: "",
    sector: state.libSector,
    l1: state.libL1,
    limit: state.libSector || state.libL1 ? "100" : "50",
  });
  const resp = await fetch(`/api/search?${params.toString()}`);
  const data = await resp.json();
  const items = data.results || [];
  els.libraryCount.textContent = `显示 ${items.length} 条`;
  els.libraryList.innerHTML = items.map((item) => renderCard(item)).join("");
}

function getLeafTitle(item) {
  return item.l3 || item.l2 || item.l1_name;
}

function scoreClass(score) {
  if (score >= 85) return "score-high";
  if (score >= 68) return "score-mid";
  return "score-low";
}

function renderCard(item, { rank = null, showScore = false, showSelectAction = false } = {}) {
  const title = getLeafTitle(item);
  const seqBadge = item.seq ? `<span class="badge seq-badge">#${escapeHtml(item.seq)}</span>` : "";
  const rankBadge = rank
    ? `<span class="badge rank-badge rank-${rank}">${rank === 1 ? "第 1 推荐" : `第 ${rank} 备选`}</span>`
    : "";
  const scoreVal = typeof item.match_score === "number" ? item.match_score : null;
  const sClass = scoreVal !== null ? scoreClass(scoreVal) : "";
  const scoreBadge =
    showScore && scoreVal !== null
      ? `<span class="score-pill ${sClass}">匹配度 ${scoreVal} 分</span>`
      : "";
  const scoreBar =
    showScore && scoreVal !== null
      ? `<div class="score-bar-track"><div class="score-bar-fill ${sClass}" style="width: ${scoreVal}%"></div></div>`
      : "";
  const noteHtml = item.note ? `<div class="card-note">备注：${escapeHtml(item.note)}</div>` : "";
  const kwHtml =
    item.keywords && item.keywords.length
      ? `<div class="card-note">常见子类 / 关键词：${escapeHtml(item.keywords.join("、"))}</div>`
      : "";
  const reasonHtml = item.ai_reason
    ? `<div class="ai-reason">判别依据：${escapeHtml(item.ai_reason)}</div>`
    : "";
  const hitsHtml =
    item.matched_terms && item.matched_terms.length
      ? `<div class="card-meta">${item.matched_terms
          .map((t) => `<span class="hit-tag">${escapeHtml(t)}</span>`)
          .join("")}</div>`
      : "";
  const selectBtn = showSelectAction
    ? `<button type="button" class="copy-btn use-type-btn" data-select-id="${escapeHtml(item.id)}">按此类型重拟描述</button>`
    : "";

  const isSelected = state.selectedChoiceId && state.selectedChoiceId === item.id;
  return `
    <article class="card ${rank === 1 ? "top-choice-1" : ""} ${item.ai_picked ? "ai-picked" : ""} ${isSelected ? "selected-choice" : ""}" data-card-id="${escapeHtml(item.id)}">
      <div class="card-top">
        <div class="badges">
          ${rankBadge}
          ${scoreBadge}
          <span class="badge sector-${escapeHtml(item.sector)}">${escapeHtml(item.sector)}</span>
          ${seqBadge}
        </div>
        <div class="card-actions">
          ${selectBtn}
          <button type="button" class="copy-btn" data-copy="${escapeHtml(title)}">复制标签</button>
          <button type="button" class="copy-btn" data-copy="${escapeHtml(item.path)}">复制全路径</button>
        </div>
      </div>
      ${scoreBar}
      <div class="card-title">${escapeHtml(title)}</div>
      <div class="card-path">${escapeHtml(item.path)}</div>
      ${reasonHtml}
      ${noteHtml}
      ${kwHtml}
      ${hitsHtml}
    </article>
  `;
}

function updateReportStats() {
  const text = els.optimizedDescInput.value.trim();
  els.reportCharCount.textContent = `${text.length} 字`;
  const hasPlaceholder = /【请补充[^】]*】/.test(text);
  els.placeholderWarn.classList.toggle("hidden", !hasPlaceholder);
}

function renderHistoryList() {
  const list = state.optHistory;
  if (!list.length) {
    els.historyBox.classList.add("hidden");
    els.historyList.innerHTML = "";
    return;
  }
  els.historyBox.classList.remove("hidden");
  els.historyCountBadge.textContent = `${list.length} 条`;
  els.toggleHistoryBtn.textContent = state.historyCollapsed ? "展开" : "收起";
  els.historyList.classList.toggle("hidden", state.historyCollapsed);

  els.historyList.innerHTML = list
    .map((entry) => {
      const active = entry.id === state.activeHistoryId;
      const catTag = entry.categoryPath
        ? `<span class="badge seq-badge">${escapeHtml(entry.categoryPath)}</span>`
        : "";
      return `
        <div class="history-item ${active ? "active-ver" : ""}" data-history-id="${escapeHtml(entry.id)}">
          <div class="history-meta">
            <div class="history-tags">
              <span class="history-ver">第 ${entry.version} 版${active ? " · 当前" : ""}</span>
              <span>${escapeHtml(entry.time)}</span>
              <span class="history-label">${escapeHtml(entry.label)}</span>
              <span>${entry.text.length} 字</span>
              ${catTag}
            </div>
            <div class="history-btns">
              <button type="button" class="copy-btn use-history-btn" data-history-id="${escapeHtml(entry.id)}">选用此版</button>
              <button type="button" class="copy-btn copy-history-btn" data-history-id="${escapeHtml(entry.id)}">复制</button>
            </div>
          </div>
          <div class="history-text">${escapeHtml(entry.text)}</div>
        </div>
      `;
    })
    .join("");
}

function recordOptimizationHistory(text, label = "检索优化", badgeText = "可直接复制报事件") {
  const cleanText = String(text || "").trim();
  if (!cleanText) return;
  const latest = state.optHistory[0];
  if (latest && latest.text === cleanText && latest.label === label) {
    state.activeHistoryId = latest.id;
    renderHistoryList();
    return;
  }
  const maxVer = state.optHistory.reduce((acc, item) => Math.max(acc, item.version || 0), 0);
  const now = new Date();
  const timeStr = now.toTimeString().slice(0, 8);
  const entry = {
    id: `opt-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    version: maxVer + 1,
    time: timeStr,
    label,
    badgeText,
    categoryPath: state.topChoice?.path || "",
    text: cleanText,
  };
  state.optHistory = [entry, ...state.optHistory].slice(0, MAX_HISTORY_ITEMS);
  state.activeHistoryId = entry.id;
  saveOptimizationHistory();
  renderHistoryList();
}

function renderOptimizedReport(text, badgeText = "可直接复制报事件", historyLabel = "") {
  if (text) {
    els.optimizedDescInput.value = text;
    els.reportBadge.textContent = badgeText;
    els.copyReportBtn.textContent = "复制";
    els.copyReportWithTagBtn.classList.toggle("hidden", !state.topChoice);
    els.reportBox.classList.remove("hidden");
    updateReportStats();
    if (historyLabel) {
      recordOptimizationHistory(text, historyLabel, badgeText);
    }
  } else {
    els.optimizedDescInput.value = "";
    els.copyReportWithTagBtn.classList.add("hidden");
    els.reportBox.classList.add("hidden");
    updateReportStats();
  }
}

function renderResults(
  results,
  {
    bannerMsg = "",
    imageAnalysis = null,
    optimizedDescription = "",
    reportBadgeText = "可直接复制报事件",
    historyLabel = "",
    topChoices = null,
    isQueryMode = false,
  } = {}
) {
  const bannerLines = [];
  if (imageAnalysis && imageAnalysis.scene_description) {
    const kws = (imageAnalysis.keywords || []).join("、");
    bannerLines.push(
      `图片识别场景：${imageAnalysis.scene_description}` + (kws ? `（线索词：${kws}）` : "")
    );
  }
  if (bannerMsg) {
    bannerLines.push(bannerMsg);
  }

  if (bannerLines.length) {
    els.statusBanner.textContent = bannerLines.join(" ｜ ");
    els.statusBanner.classList.remove("hidden");
  } else {
    els.statusBanner.classList.add("hidden");
  }

  const choices = topChoices && topChoices.length ? topChoices : isQueryMode ? results.slice(0, 3) : [];
  state.lastChoices = choices;
  state.topChoice = choices[0] || results[0] || null;
  renderOptimizedReport(optimizedDescription, reportBadgeText, historyLabel);

  const q = els.queryInput.value.trim();
  if (isQueryMode) {
    els.queryResultsBox.classList.remove("hidden");
    if (state.imageDataUrl && q) {
      els.resultsTitle.textContent = `“${q}” + 图片 · 全库契合度推荐（3 个选择）`;
    } else if (state.imageDataUrl) {
      els.resultsTitle.textContent = "图片识别 · 全库契合度推荐（3 个选择）";
    } else {
      els.resultsTitle.textContent = `“${q}” · 全库契合度推荐（3 个选择）`;
    }
    els.resultsCount.textContent = choices.length
      ? `精选 ${choices.length} 项${results.length > choices.length ? `（另有 ${results.length - choices.length} 条备查）` : ""}`
      : "0 条匹配";

    if (!choices.length) {
      els.resultsList.innerHTML = `
        <div class="empty-state">
          未找到完全匹配的事件类型。<br>
          可以尝试换用更通俗的关键词（如“井盖”“噪声”“占道”“电动车”“漏水”），或补充文字描述后点击「检索优化」。
        </div>
      `;
      els.moreResultsBox.classList.add("hidden");
      return;
    }

    els.resultsList.innerHTML = choices
      .map((item, idx) =>
        renderCard(item, {
          rank: item.rank || idx + 1,
          showScore: true,
          showSelectAction: true,
        })
      )
      .join("");

    const choiceIds = new Set(choices.map((c) => c.id));
    const extras = results.filter((r) => !choiceIds.has(r.id));
    if (extras.length) {
      els.moreResultsSummary.textContent = `展开更多候选目录（另有 ${extras.length} 条）`;
      els.moreResultsList.innerHTML = extras
        .map((item) => renderCard(item, { showScore: true, showSelectAction: true }))
        .join("");
      els.moreResultsBox.open = false;
      els.moreResultsBox.classList.remove("hidden");
    } else {
      els.moreResultsBox.classList.add("hidden");
    }
    return;
  }

  // Idle state (no active query or image): keep main workspace clean above the bottom learning library
  els.queryResultsBox.classList.add("hidden");
  els.moreResultsBox.classList.add("hidden");
  els.resultsList.innerHTML = "";
}

async function runLiveSearch() {
  const q = els.queryInput.value.trim();
  if (q !== state.lastClassifyQuery) {
    state.selectedChoiceId = "";
  }
  if (!q) {
    state.lastClassifyQuery = "";
    renderResults([], { isQueryMode: false });
    return;
  }
  const params = new URLSearchParams({
    q,
    limit: "15",
  });
  const resp = await fetch(`/api/search?${params.toString()}`);
  const data = await resp.json();
  const results = data.results || [];
  renderResults(results, {
    optimizedDescription: "",
    topChoices: results.slice(0, 3).map((item, idx) => ({ ...item, rank: idx + 1 })),
    isQueryMode: true,
  });
}

async function callOptimizeApi({ query = "", currentText = "", instruction = "", selectedId = "" }) {
  const resp = await fetch("/api/optimize", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query,
      current_text: currentText,
      instruction,
      selected_id: selectedId,
      use_llm: els.useLlmToggle.checked,
      ...buildModelOverrides(),
    }),
  });
  const data = await resp.json();
  return { ok: resp.ok, data };
}

async function rephraseForChoice(selectedId) {
  const q = els.queryInput.value.trim();
  const sourceText = q || state.lastImageScene;
  if (!sourceText) {
    showToast("请先输入事件描述文字");
    els.queryInput.focus();
    return;
  }

  state.selectedChoiceId = selectedId;
  document.querySelectorAll(".card[data-card-id]").forEach((card) => {
    card.classList.toggle("selected-choice", card.dataset.cardId === selectedId);
  });

  els.classifyBtn.disabled = true;
  els.reoptimizeBtn.disabled = true;
  els.statusBanner.textContent = "正在按选定事件类型重拟上报描述...";
  els.statusBanner.classList.remove("hidden");

  try {
    const { ok, data } = await callOptimizeApi({ query: sourceText, selectedId });
    if (!ok) {
      els.statusBanner.textContent = data.error || "重拟失败";
      return;
    }
    const badge = data.mode === "llm" ? `文字模型已优化 (${data.model || "LLM"})` : "本地模板已整理";
    const chosenCard = state.lastChoices.find((c) => c.id === selectedId);
    const chosenTitle = chosenCard ? getLeafTitle(chosenCard) : "已选分类";
    els.statusBanner.textContent = data.summary || "已按选定分类重拟上报内容，可点击右侧「复制」。";
    renderOptimizedReport(data.optimized_description || "", badge, `按类型重拟：${chosenTitle}`);
  } finally {
    els.classifyBtn.disabled = false;
    els.reoptimizeBtn.disabled = false;
  }
}

async function runReoptimize() {
  const currentText = els.optimizedDescInput.value.trim();
  const q = els.queryInput.value.trim() || state.lastImageScene;
  const instruction = els.reoptimizePromptInput.value.trim();
  if (!currentText && !q) {
    showToast("当前没有可再优化的内容，请先检索优化或输入文本");
    return;
  }

  els.reoptimizeBtn.disabled = true;
  els.reoptimizeBtn.textContent = "再优化中...";
  els.statusBanner.textContent = instruction
    ? `正在按要求「${instruction}」重新生成上报内容...`
    : "正在调用文字模型重新润色上报内容...";
  els.statusBanner.classList.remove("hidden");

  try {
    const { ok, data } = await callOptimizeApi({
      query: q,
      currentText,
      instruction,
      selectedId: state.selectedChoiceId || state.topChoice?.id || "",
    });
    if (!ok) {
      els.statusBanner.textContent = data.error || "再优化失败";
      return;
    }
    const badge = data.mode === "llm" ? `文字模型已再优化 (${data.model || "LLM"})` : "本地模板已调整";
    const label = instruction ? `再优化：${instruction.slice(0, 18)}${instruction.length > 18 ? "..." : ""}` : "再优化润色";
    els.statusBanner.textContent = data.summary || "已根据优化要求生成新内容，请核对后点击「复制」。";
    renderOptimizedReport(data.optimized_description || "", badge, label);
  } finally {
    els.reoptimizeBtn.disabled = false;
    els.reoptimizeBtn.textContent = "再优化";
  }
}

async function runClassify(selectedId = "") {
  const q = els.queryInput.value.trim();
  if (!q && !state.imageDataUrl) {
    showToast("请先输入事件描述或上传现场照片");
    els.queryInput.focus();
    await runLiveSearch();
    return;
  }
  state.lastClassifyQuery = q;
  state.selectedChoiceId = selectedId || "";
  els.classifyBtn.disabled = true;
  els.classifyBtn.textContent = "处理中...";
  els.statusBanner.textContent = state.imageDataUrl
    ? "正在识图、优化上报内容并打分推荐 3 个事件类型..."
    : "正在通过文字模型优化上报内容并打分推荐 3 个事件类型...";
  els.statusBanner.classList.remove("hidden");

  try {
    const resp = await fetch("/api/classify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: q,
        image_data_url: state.imageDataUrl,
        selected_id: selectedId,
        use_llm: els.useLlmToggle.checked,
        limit: 15,
        ...buildModelOverrides(),
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      renderResults([], { bannerMsg: data.error || "请求失败", isQueryMode: true });
      return;
    }
    state.lastImageScene = data.image_analysis?.scene_description || "";
    const badge =
      data.mode === "vision_llm"
        ? "AI 识图+文字优化"
        : data.mode === "llm"
          ? "文字模型已优化"
          : "本地模板已整理";
    renderResults(data.results || [], {
      bannerMsg: data.summary || "",
      imageAnalysis: data.image_analysis || null,
      optimizedDescription: data.optimized_description || "",
      reportBadgeText: badge,
      historyLabel: state.imageDataUrl ? "识图检索优化" : "检索优化",
      topChoices: data.top_choices || [],
      isQueryMode: true,
    });
  } finally {
    els.classifyBtn.disabled = false;
    els.classifyBtn.textContent = "检索优化";
  }
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  let binary = "";
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

async function refreshCatalogState() {
  updateAppModeUI();
  let healthResp;
  try {
    healthResp = await fetch("/api/health");
  } catch (err) {
    if (isPackagedApp() && getAppMode() === "cloud") {
      syncServerControlsFromStorage();
      showLoginGate(`无法连接服务器（${getServerBaseUrl()}），可切换服务器或点下方进入离线检索模式`);
      return;
    }
    throw err;
  }
  const health = await healthResp.json();
  state.health = health;
  applyAuthState(health);
  if (health.auth_required && !health.authenticated) {
    return;
  }
  const catalogResp = await fetch("/api/catalog");
  if (!catalogResp.ok) {
    return;
  }
  state.catalog = await catalogResp.json();
  state.libSector = "";
  state.libL1 = "";

  els.statsText.textContent = `已加载 ${health.l1_count} 个一级分类 / ${health.total_items} 条事件标签`;
  els.kbSummaryText.textContent = `当前版本：${health.catalog_source || health.catalog_title || "2024年事件类型库"}（共 ${health.l1_count} 个一级分类 / ${health.total_items} 条）`;
  updateModeBadge(health);
  renderSectorTabs();
  renderL1Pills();
  await renderLibrary();
  await runLiveSearch();
}

async function init() {
  syncModelInputsFromState();
  renderHistoryList();
  await refreshCatalogState();
}

els.queryInput.addEventListener("input", () => {
  if (state.imageDataUrl) return;
  clearTimeout(state.debounceTimer);
  state.debounceTimer = setTimeout(() => {
    runLiveSearch().catch(console.error);
  }, 220);
});

els.searchForm.addEventListener("submit", (e) => {
  e.preventDefault();
  runClassify().catch(console.error);
});

els.queryInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    runClassify().catch(console.error);
  }
});

els.imageInput.addEventListener("change", (e) => {
  const file = e.target.files?.[0];
  if (file) handleImageSelected(file);
});

els.removeImageBtn.addEventListener("click", () => {
  clearSelectedImage();
  runLiveSearch().catch(console.error);
});

document.addEventListener("paste", (e) => {
  const items = e.clipboardData?.items || [];
  for (const item of items) {
    if (item.type.startsWith("image/")) {
      const file = item.getAsFile();
      if (file) {
        e.preventDefault();
        handleImageSelected(file);
        return;
      }
    }
  }
});

els.dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  els.dropZone.classList.add("drag-over");
});

els.dropZone.addEventListener("dragleave", () => {
  els.dropZone.classList.remove("drag-over");
});

els.dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  els.dropZone.classList.remove("drag-over");
  const file = e.dataTransfer?.files?.[0];
  if (file) handleImageSelected(file);
});

els.clearBtn.addEventListener("click", () => {
  els.queryInput.value = "";
  els.reoptimizePromptInput.value = "";
  clearSelectedImage();
  state.topChoice = null;
  state.lastChoices = [];
  state.lastClassifyQuery = "";
  state.lastImageScene = "";
  state.selectedChoiceId = "";
  runLiveSearch().catch(console.error);
});

els.copyReportBtn.addEventListener("click", async () => {
  const text = els.optimizedDescInput.value.trim();
  if (!text) return;
  await copyText(text);
  if (/【请补充[^】]*】/.test(text)) {
    showToast("已复制（记得在平台补全【】里的具体点位）");
  }
  els.copyReportBtn.textContent = "已复制";
  clearTimeout(els.copyReportBtn.resetTimer);
  els.copyReportBtn.resetTimer = setTimeout(() => {
    els.copyReportBtn.textContent = "复制";
  }, 1500);
});

els.copyReportWithTagBtn.addEventListener("click", () => {
  const text = els.optimizedDescInput.value.trim();
  if (!text) return;
  const tagLine = state.topChoice ? `【推荐事件类型】${state.topChoice.path}\n` : "";
  copyText(`${tagLine}【事件描述】${text}`);
});

function toggleHeaderDrawer(targetPanel) {
  const showModel = targetPanel === "model" && els.modelPanel.classList.contains("hidden");
  const showKb = targetPanel === "kb" && els.kbPanel.classList.contains("hidden");
  const passwordPanel = document.getElementById("passwordPanel");
  const togglePasswordBtn = document.getElementById("togglePasswordBtn");
  const usersPanel = document.getElementById("usersPanel");
  const toggleUsersBtn = document.getElementById("toggleUsersBtn");
  const showPassword = Boolean(
    targetPanel === "password" && passwordPanel && passwordPanel.classList.contains("hidden")
  );
  const showUsers = Boolean(
    targetPanel === "users" && usersPanel && usersPanel.classList.contains("hidden")
  );
  els.modelPanel.classList.toggle("hidden", !showModel);
  els.kbPanel.classList.toggle("hidden", !showKb);
  els.toggleModelBtn.classList.toggle("active", showModel);
  els.toggleKbBtn.classList.toggle("active", showKb);
  if (passwordPanel) passwordPanel.classList.toggle("hidden", !showPassword);
  if (togglePasswordBtn) togglePasswordBtn.classList.toggle("active", showPassword);
  if (usersPanel) usersPanel.classList.toggle("hidden", !showUsers);
  if (toggleUsersBtn) toggleUsersBtn.classList.toggle("active", showUsers);
  if (showUsers && typeof refreshUsersList === "function") {
    refreshUsersList().catch(console.error);
  }
}

els.toggleModelBtn.addEventListener("click", () => toggleHeaderDrawer("model"));
els.closeModelBtn.addEventListener("click", () => toggleHeaderDrawer("none"));
els.toggleKbBtn.addEventListener("click", () => toggleHeaderDrawer("kb"));
els.closeKbBtn.addEventListener("click", () => toggleHeaderDrawer("none"));

els.textPresetSelect.addEventListener("change", () => {
  const preset = MODEL_PRESETS[els.textPresetSelect.value];
  if (!preset) return;
  els.textBaseUrlInput.value = preset.base_url;
  els.textModelInput.value = preset.model;
});

els.visionPresetSelect.addEventListener("change", () => {
  const preset = MODEL_PRESETS[els.visionPresetSelect.value];
  if (!preset) return;
  els.visionBaseUrlInput.value = preset.base_url;
  els.visionModelInput.value = preset.model;
});

els.visionSameAsTextToggle.addEventListener("change", () => {
  els.visionFieldsWrap.classList.toggle("hidden", els.visionSameAsTextToggle.checked);
});

document.querySelectorAll(".toggle-vis-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const input = document.getElementById(btn.dataset.target || "");
    if (!input) return;
    const isHidden = input.type === "password";
    input.type = isHidden ? "text" : "password";
    btn.textContent = isHidden ? "隐藏" : "显示";
  });
});

els.saveModelsBtn.addEventListener("click", () => {
  state.modelConfig = readModelConfigFromInputs();
  localStorage.setItem(MODEL_CONFIG_STORAGE_KEY, JSON.stringify(state.modelConfig));
  updateModeBadge();
  els.modelConfigStatus.textContent = "已保存到当前浏览器，立即生效。";
  els.modelConfigStatus.className = "inline-status ok";
});

els.resetModelsBtn.addEventListener("click", () => {
  state.modelConfig = defaultModelConfig();
  localStorage.removeItem(MODEL_CONFIG_STORAGE_KEY);
  syncModelInputsFromState();
  els.textPresetSelect.value = "";
  els.visionPresetSelect.value = "";
  updateModeBadge();
  els.modelConfigStatus.textContent = "已清空本地自定义配置，恢复服务端默认模型。";
  els.modelConfigStatus.className = "inline-status ok";
});

async function runModelTest(role, statusEl) {
  const draft = readModelConfigFromInputs();
  const cfg =
    role === "vision" ? (draft.visionSameAsText ? draft.text : draft.vision) : draft.text;
  statusEl.textContent = "测试连接中...";
  statusEl.className = "inline-status";
  try {
    const resp = await fetch("/api/model-test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role, config: cfg }),
    });
    const data = await resp.json();
    if (data.ok) {
      statusEl.textContent = data.message || "连通正常";
      statusEl.className = "inline-status ok";
    } else {
      statusEl.textContent = data.error || "连接失败";
      statusEl.className = "inline-status err";
    }
  } catch (err) {
    statusEl.textContent = `测试失败：${err.message}`;
    statusEl.className = "inline-status err";
  }
}

els.testTextModelBtn.addEventListener("click", () => {
  runModelTest("text", els.textTestStatus);
});

els.testVisionModelBtn.addEventListener("click", () => {
  runModelTest("vision", els.visionTestStatus);
});

els.downloadTemplateBtn.addEventListener("click", () => {
  const csv = [
    "板块,一级代码,一级标签,二级标签,三级标签,备注,关键词",
    "经济生态,09,城市管理,共享单车占道,盲道违停占道,共享单车在人行道或盲道乱停放影响通行,单车、占道、盲道",
    "平安法治,18,消防安全,电动自行车隐患,楼道飞线充电,高层住宅楼道或门厅私拉电线充电,电瓶车、飞线、消防",
  ].join("\n");
  const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "社区网格治理知识库导入模板.csv";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
});

els.uploadKbBtn.addEventListener("click", async () => {
  const file = els.kbFileInput.files?.[0];
  if (!file) {
    els.kbUploadStatus.textContent = "请先选择一个知识库文件（支持 .pdf/.md/.csv/.xlsx/.docx/.json）";
    els.kbUploadStatus.className = "inline-status err";
    return;
  }
  if (file.size > 6 * 1024 * 1024) {
    els.kbUploadStatus.textContent = "文件大小超过 6MB 限制";
    els.kbUploadStatus.className = "inline-status err";
    return;
  }

  els.uploadKbBtn.disabled = true;
  els.kbUploadStatus.textContent = "正在解析并更新知识库...";
  els.kbUploadStatus.className = "inline-status";
  try {
    const buffer = await file.arrayBuffer();
    const contentBase64 = arrayBufferToBase64(buffer);
    const resp = await fetch("/api/catalog/upload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: file.name,
        content_base64: contentBase64,
        mode: els.kbModeSelect.value,
        source: els.kbSourceInput.value.trim(),
        ...buildModelOverrides(),
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      els.kbUploadStatus.textContent = data.error || "更新失败";
      els.kbUploadStatus.className = "inline-status err";
      return;
    }
    const s = data.stats || {};
    els.kbUploadStatus.textContent = `更新成功：新增 ${s.added || 0} 条，更新 ${s.updated || 0} 条，当前共 ${data.total_items} 条。`;
    els.kbUploadStatus.className = "inline-status ok";
    els.kbFileInput.value = "";
    await refreshCatalogState();
  } catch (err) {
    els.kbUploadStatus.textContent = `上传失败：${err.message}`;
    els.kbUploadStatus.className = "inline-status err";
  } finally {
    els.uploadKbBtn.disabled = false;
  }
});

els.resetKbBtn.addEventListener("click", async () => {
  els.resetKbBtn.disabled = true;
  els.kbUploadStatus.textContent = "正在恢复默认知识库...";
  els.kbUploadStatus.className = "inline-status";
  try {
    const resp = await fetch("/api/catalog/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    const data = await resp.json();
    els.kbUploadStatus.textContent = data.message || "已恢复默认知识库。";
    els.kbUploadStatus.className = "inline-status ok";
    await refreshCatalogState();
  } catch (err) {
    els.kbUploadStatus.textContent = `恢复失败：${err.message}`;
    els.kbUploadStatus.className = "inline-status err";
  } finally {
    els.resetKbBtn.disabled = false;
  }
});

els.optimizedDescInput.addEventListener("input", () => {
  updateReportStats();
});

els.toggleHistoryBtn.addEventListener("click", () => {
  state.historyCollapsed = !state.historyCollapsed;
  renderHistoryList();
});

els.clearHistoryBtn.addEventListener("click", () => {
  state.optHistory = [];
  state.activeHistoryId = "";
  saveOptimizationHistory();
  renderHistoryList();
  showToast("已清空优化历史记录");
});

els.reoptimizeBtn.addEventListener("click", () => {
  runReoptimize().catch(console.error);
});

els.reoptimizePromptInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    runReoptimize().catch(console.error);
  }
});

document.querySelectorAll(".reopt-chip").forEach((btn) => {
  btn.addEventListener("click", () => {
    const req = btn.dataset.req || "";
    const cur = els.reoptimizePromptInput.value.trim();
    els.reoptimizePromptInput.value = cur && !cur.includes(req) ? `${cur}；${req}` : req;
    els.reoptimizePromptInput.focus();
  });
});

document.querySelectorAll(".chip").forEach((btn) => {
  btn.addEventListener("click", () => {
    els.queryInput.value = btn.dataset.q || "";
    runClassify().catch(console.error);
  });
});

els.toggleLibraryBtn.addEventListener("click", () => {
  state.libraryOpen = !state.libraryOpen;
  renderLibrary().catch(console.error);
});

els.sectorTabs.addEventListener("click", (e) => {
  const btn = e.target.closest(".sector-tab");
  if (!btn) return;
  state.libSector = btn.dataset.sector || "";
  state.libL1 = "";
  state.libraryOpen = true;
  renderSectorTabs();
  renderL1Pills();
  renderLibrary().catch(console.error);
});

els.l1Pills.addEventListener("click", (e) => {
  const btn = e.target.closest(".l1-pill");
  if (!btn) return;
  state.libL1 = btn.dataset.l1 || "";
  state.libraryOpen = true;
  renderL1Pills();
  renderLibrary().catch(console.error);
});

document.addEventListener("click", (e) => {
  const useHistBtn = e.target.closest(".use-history-btn");
  if (useHistBtn) {
    const hid = useHistBtn.dataset.historyId || "";
    const entry = state.optHistory.find((item) => item.id === hid);
    if (entry) {
      state.activeHistoryId = entry.id;
      if (!entry.categoryPath) {
        state.topChoice = null;
      } else if (!state.topChoice || state.topChoice.path !== entry.categoryPath) {
        state.topChoice = { path: entry.categoryPath };
      }
      renderOptimizedReport(entry.text, entry.badgeText || "历史版本已载入");
      renderHistoryList();
      els.statusBanner.textContent = `已恢复第 ${entry.version} 版（${entry.label}），可继续再优化或直接复制。`;
      els.statusBanner.classList.remove("hidden");
    }
    return;
  }
  const copyHistBtn = e.target.closest(".copy-history-btn");
  if (copyHistBtn) {
    const hid = copyHistBtn.dataset.historyId || "";
    const entry = state.optHistory.find((item) => item.id === hid);
    if (entry) copyText(entry.text);
    return;
  }
  const selectBtn = e.target.closest(".use-type-btn");
  if (selectBtn) {
    const selectedId = selectBtn.dataset.selectId || "";
    const chosen = state.lastChoices.find((c) => c.id === selectedId) || null;
    if (chosen) state.topChoice = chosen;
    rephraseForChoice(selectedId).catch(console.error);
    return;
  }
  const copyBtn = e.target.closest(".copy-btn");
  if (copyBtn && copyBtn.dataset.copy !== undefined) {
    copyText(copyBtn.dataset.copy || "");
  }
});

const authEls = {
  loginGate: document.getElementById("loginGate"),
  appShell: document.getElementById("appShell"),
  loginForm: document.getElementById("loginForm"),
  loginUsernameInput: document.getElementById("loginUsernameInput"),
  loginPasswordInput: document.getElementById("loginPasswordInput"),
  loginError: document.getElementById("loginError"),
  loginSubmitBtn: document.getElementById("loginSubmitBtn"),
  userBar: document.getElementById("userBar"),
  userRoleBadge: document.getElementById("userRoleBadge"),
  togglePasswordBtn: document.getElementById("togglePasswordBtn"),
  logoutBtn: document.getElementById("logoutBtn"),
  passwordPanel: document.getElementById("passwordPanel"),
  closePasswordBtn: document.getElementById("closePasswordBtn"),
  passwordForm: document.getElementById("passwordForm"),
  oldPasswordInput: document.getElementById("oldPasswordInput"),
  newPasswordInput: document.getElementById("newPasswordInput"),
  confirmPasswordInput: document.getElementById("confirmPasswordInput"),
  savePasswordBtn: document.getElementById("savePasswordBtn"),
  passwordStatus: document.getElementById("passwordStatus"),
  toggleUsersBtn: document.getElementById("toggleUsersBtn"),
  usersPanel: document.getElementById("usersPanel"),
  closeUsersBtn: document.getElementById("closeUsersBtn"),
  createUserForm: document.getElementById("createUserForm"),
  newUserNameInput: document.getElementById("newUserNameInput"),
  newUserRoleSelect: document.getElementById("newUserRoleSelect"),
  newUserDisplayInput: document.getElementById("newUserDisplayInput"),
  newUserPasswordInput: document.getElementById("newUserPasswordInput"),
  genUserPwBtn: document.getElementById("genUserPwBtn"),
  createUserBtn: document.getElementById("createUserBtn"),
  createUserStatus: document.getElementById("createUserStatus"),
  refreshUsersBtn: document.getElementById("refreshUsersBtn"),
  usersListBody: document.getElementById("usersListBody"),
  appServerBox: document.getElementById("appServerBox"),
  appServerSelect: document.getElementById("appServerSelect"),
  appCustomServerWrap: document.getElementById("appCustomServerWrap"),
  appCustomServerInput: document.getElementById("appCustomServerInput"),
  appOfflineEntry: document.getElementById("appOfflineEntry"),
  enterOfflineBtn: document.getElementById("enterOfflineBtn"),
  appModeBar: document.getElementById("appModeBar"),
  appConnBadge: document.getElementById("appConnBadge"),
  switchModeBtn: document.getElementById("switchModeBtn"),
  switchServerBtn: document.getElementById("switchServerBtn"),
};

const APP_MODE_KEY = "etf_app_mode_v1";
const APP_SERVER_KEY = "etf_app_server_url_v1";
const APP_TOKENS_KEY = "etf_app_tokens_v1";
const APP_CACHED_CATALOG_KEY = "etf_cached_catalog_v1";
const PRESET_SERVER_URLS = [
  "https://events.fyg456.bond",
  "https://events.leonfung.xyz",
  "http://116.62.147.4",
];

function isPackagedApp() {
  return Boolean(
    window.ETF_NATIVE?.isApp ||
      window.Capacitor?.isNativePlatform?.() ||
      window.Capacitor ||
      window.location.protocol === "file:" ||
      new URLSearchParams(window.location.search).get("app") === "1"
  );
}

function getAppMode() {
  if (!isPackagedApp()) return "cloud";
  try {
    return localStorage.getItem(APP_MODE_KEY) === "offline" ? "offline" : "cloud";
  } catch {
    return "cloud";
  }
}

function setAppMode(mode) {
  try {
    localStorage.setItem(APP_MODE_KEY, mode === "offline" ? "offline" : "cloud");
  } catch {
    // ignore storage errors
  }
}

function normalizeServerUrl(raw) {
  const cleaned = String(raw || "").trim().replace(/\/+$/, "");
  if (/^https?:\/\/[^/\s]+/i.test(cleaned)) {
    return cleaned;
  }
  return "https://events.fyg456.bond";
}

function getServerBaseUrl() {
  if (!isPackagedApp()) return "";
  try {
    return normalizeServerUrl(localStorage.getItem(APP_SERVER_KEY) || PRESET_SERVER_URLS[0]);
  } catch {
    return PRESET_SERVER_URLS[0];
  }
}

function saveServerBaseUrl(url) {
  const norm = normalizeServerUrl(url);
  try {
    localStorage.setItem(APP_SERVER_KEY, norm);
  } catch {
    // ignore
  }
  return norm;
}

function readTokenMap() {
  try {
    const raw = JSON.parse(localStorage.getItem(APP_TOKENS_KEY) || "{}");
    return raw && typeof raw === "object" ? raw : {};
  } catch {
    return {};
  }
}

function getSavedToken(baseUrl) {
  return readTokenMap()[baseUrl] || "";
}

function saveTokenForServer(baseUrl, token) {
  if (!baseUrl || !token) return;
  try {
    const map = readTokenMap();
    map[baseUrl] = token;
    localStorage.setItem(APP_TOKENS_KEY, JSON.stringify(map));
  } catch {
    // ignore
  }
}

function clearTokenForServer(baseUrl) {
  if (!baseUrl) return;
  try {
    const map = readTokenMap();
    delete map[baseUrl];
    localStorage.setItem(APP_TOKENS_KEY, JSON.stringify(map));
  } catch {
    // ignore
  }
}

function cacheCatalogSnapshot(catalog) {
  if (!catalog || !Array.isArray(catalog.items) || !catalog.items.length) return;
  try {
    localStorage.setItem(
      APP_CACHED_CATALOG_KEY,
      JSON.stringify({ savedAt: Date.now(), catalog })
    );
  } catch {
    // ignore quota issues
  }
}

async function getOfflineCatalog() {
  try {
    const cached = JSON.parse(localStorage.getItem(APP_CACHED_CATALOG_KEY) || "null");
    if (cached?.catalog?.items?.length) {
      return { catalog: cached.catalog, fromCache: true };
    }
  } catch {
    // ignore
  }
  if (window.ETF_BUNDLED_CATALOG?.items?.length) {
    return { catalog: window.ETF_BUNDLED_CATALOG, fromCache: false };
  }
  const resp = await nativeFetch("./catalog.json");
  if (resp.ok) {
    const data = await resp.json();
    window.ETF_BUNDLED_CATALOG = data;
    return { catalog: data, fromCache: false };
  }
  throw new Error("未找到离线事件目录数据");
}

function syncServerControlsFromStorage() {
  const packaged = isPackagedApp();
  if (authEls.appServerBox) authEls.appServerBox.classList.toggle("hidden", !packaged);
  if (authEls.appOfflineEntry) authEls.appOfflineEntry.classList.toggle("hidden", !packaged);
  if (!packaged || !authEls.appServerSelect) return;

  const saved = getServerBaseUrl();
  if (PRESET_SERVER_URLS.includes(saved)) {
    authEls.appServerSelect.value = saved;
    if (authEls.appCustomServerWrap) authEls.appCustomServerWrap.classList.add("hidden");
  } else {
    authEls.appServerSelect.value = "__custom__";
    if (authEls.appCustomServerWrap) authEls.appCustomServerWrap.classList.remove("hidden");
    if (authEls.appCustomServerInput) authEls.appCustomServerInput.value = saved;
  }
}

function updateAppModeUI() {
  const packaged = isPackagedApp();
  if (authEls.appModeBar) authEls.appModeBar.classList.toggle("hidden", !packaged);
  if (!packaged) return;

  const isOffline = getAppMode() === "offline";
  const base = getServerBaseUrl();
  const hostLabel = base.replace(/^https?:\/\//i, "");
  if (authEls.appConnBadge) {
    authEls.appConnBadge.textContent = isOffline ? "离线单机模式" : `云端：${hostLabel}`;
    authEls.appConnBadge.className = `app-conn-badge ${isOffline ? "is-offline" : ""}`;
  }
  if (authEls.switchModeBtn) {
    authEls.switchModeBtn.textContent = isOffline ? "切回云端" : "切离线查库";
  }
  if (authEls.switchServerBtn) {
    authEls.switchServerBtn.classList.toggle("hidden", isOffline);
  }
}

function showLoginGate(errorMsg = "") {
  syncServerControlsFromStorage();
  if (authEls.appShell) authEls.appShell.classList.add("hidden");
  if (authEls.loginGate) authEls.loginGate.classList.remove("hidden");
  if (authEls.loginError) {
    if (errorMsg) {
      authEls.loginError.textContent = errorMsg;
      authEls.loginError.classList.remove("hidden");
    } else {
      authEls.loginError.textContent = "";
      authEls.loginError.classList.add("hidden");
    }
  }
  if (authEls.loginUsernameInput && !authEls.loginUsernameInput.value) {
    authEls.loginUsernameInput.focus();
  }
}

function showAppShell() {
  if (authEls.loginGate) authEls.loginGate.classList.add("hidden");
  if (authEls.appShell) authEls.appShell.classList.remove("hidden");
}

function applyAuthState(health) {
  const authRequired = Boolean(health?.auth_required);
  const authenticated = Boolean(health?.authenticated);
  const user = health?.user || null;
  state.user = user;

  if (authRequired && !authenticated) {
    toggleHeaderDrawer("none");
    showLoginGate("");
    return;
  }

  showAppShell();
  if (authEls.userBar) authEls.userBar.classList.toggle("hidden", !authRequired);

  if (authRequired && user) {
    const isAdmin = user.role === "admin";
    const roleLabel = isAdmin ? "管理员" : "网格员";
    const displayName = user.display_name || user.username || "";
    if (authEls.userRoleBadge) {
      authEls.userRoleBadge.textContent = `${roleLabel}：${displayName}`;
      authEls.userRoleBadge.className = `role-badge ${isAdmin ? "role-admin" : "role-grid"}`;
    }
    els.toggleKbBtn.classList.toggle("hidden", !isAdmin);
    if (authEls.toggleUsersBtn) authEls.toggleUsersBtn.classList.toggle("hidden", !isAdmin);
    if (!isAdmin && !els.kbPanel.classList.contains("hidden")) {
      toggleHeaderDrawer("none");
    }
    if (!isAdmin && authEls.usersPanel && !authEls.usersPanel.classList.contains("hidden")) {
      toggleHeaderDrawer("none");
    }
  } else {
    const isOfflineApp = isPackagedApp() && getAppMode() === "offline";
    els.toggleKbBtn.classList.toggle("hidden", isOfflineApp);
    if (authEls.toggleUsersBtn) authEls.toggleUsersBtn.classList.add("hidden");
    if (isOfflineApp && !els.kbPanel.classList.contains("hidden")) {
      toggleHeaderDrawer("none");
    }
  }
  updateAppModeUI();
}

const nativeFetch = window.fetch.bind(window);

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

async function handleOfflineApiRequest(url, initOpts = {}) {
  const engine = window.ETFOfflineEngine;
  if (!engine) {
    return jsonResponse({ error: "离线检索模块未加载" }, 500);
  }
  const { catalog, fromCache } = await getOfflineCatalog();
  const [route, rawQuery = ""] = url.split("?");
  let body = {};
  if (initOpts?.body && typeof initOpts.body === "string") {
    try {
      body = JSON.parse(initOpts.body);
    } catch {
      body = {};
    }
  }

  if (route === "/api/health") {
    const mc = state.modelConfig;
    const customText = Boolean(mc.text.api_key);
    const customVision = mc.visionSameAsText ? customText : Boolean(mc.vision.api_key);
    const baseSource = catalog.source || "2024年事件类型库";
    return jsonResponse({
      status: "ok",
      auth_required: false,
      authenticated: true,
      user: null,
      catalog_title: catalog.title || "",
      catalog_source: `${baseSource}${fromCache ? "（已缓存云端库）" : "（离线内置）"}`,
      total_items: catalog.items.length,
      l1_count: (catalog.l1_categories || []).length,
      has_backup: false,
      llm_enabled: customText,
      llm_model: customText ? mc.text.model || "deepseek-flash" : "",
      vision_enabled: customVision,
      vision_model: customVision ? (mc.visionSameAsText ? mc.text.model : mc.vision.model) || "gpt-4o-mini" : "",
      offline_mode: true,
    });
  }

  if (route === "/api/catalog") {
    return jsonResponse(catalog);
  }

  if (route === "/api/search") {
    const qs = new URLSearchParams(rawQuery);
    const q = qs.get("q") || "";
    const sector = qs.get("sector") || "";
    const l1 = qs.get("l1") || "";
    const limit = Math.max(1, Math.min(100, parseInt(qs.get("limit") || "30", 10) || 30));
    const results = engine.searchItems(catalog, q, { sector, l1, limit });
    return jsonResponse({ query: q, count: results.length, results });
  }

  if (route === "/api/classify") {
    return jsonResponse(await engine.classifyOffline(catalog, body));
  }

  if (route === "/api/optimize") {
    return jsonResponse(await engine.optimizeOffline(catalog, body));
  }

  if (route === "/api/model-test") {
    return jsonResponse(await engine.testModelConnection(body.role || "text", body.config));
  }

  return jsonResponse({ error: "离线模式暂不支持该云端操作，请切回云端模式。" }, 400);
}

async function performCloudFetch(apiPath, initOpts = {}) {
  const packaged = isPackagedApp();
  const base = getServerBaseUrl();
  const targetUrl = packaged ? `${base}${apiPath}` : apiPath;
  const headers = { ...(initOpts.headers || {}) };
  if (packaged) {
    const token = getSavedToken(base);
    if (token && !headers.Authorization) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  if (packaged && typeof window.ETF_NATIVE?.httpRequest === "function") {
    const nativeRes = await window.ETF_NATIVE.httpRequest({
      url: targetUrl,
      method: initOpts.method || "GET",
      headers,
      body: typeof initOpts.body === "string" ? initOpts.body : undefined,
      timeoutMs: 45000,
    });
    return new Response(nativeRes.text, {
      status: nativeRes.status,
      headers: nativeRes.headers || { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  return nativeFetch(targetUrl, { ...initOpts, headers });
}

window.fetch = async function wrappedAuthFetch(input, initOpts) {
  const url = typeof input === "string" ? input : input?.url || "";
  if (!url.startsWith("/api/")) {
    return nativeFetch(input, initOpts);
  }
  if (isPackagedApp() && getAppMode() === "offline") {
    return handleOfflineApiRequest(url, initOpts);
  }

  let resp;
  try {
    resp = await performCloudFetch(url, initOpts);
  } catch (err) {
    if (isPackagedApp() && url !== "/api/health") {
      showToast("网络连接失败，可点顶部「切离线查库」继续使用");
    }
    throw err;
  }

  if (resp.ok && url === "/api/catalog" && isPackagedApp()) {
    try {
      const catJson = await resp.clone().json();
      cacheCatalogSnapshot(catJson);
    } catch {
      // ignore
    }
  }

  if (resp.status === 401 && !url.startsWith("/api/auth/login")) {
    let isAuthRequired = !url.startsWith("/api/auth/");
    try {
      const cloned = await resp.clone().json();
      if (cloned?.code === "AUTH_REQUIRED") isAuthRequired = true;
    } catch {
      // keep default
    }
    if (isAuthRequired) {
      if (isPackagedApp()) clearTokenForServer(getServerBaseUrl());
      showLoginGate("登录状态已过期，请重新登录");
    }
  }
  return resp;
};

function readSelectedServerInput() {
  if (!authEls.appServerSelect) return getServerBaseUrl();
  const choice = authEls.appServerSelect.value;
  if (choice === "__custom__") {
    const raw = (authEls.appCustomServerInput?.value || "").trim();
    if (!/^https?:\/\/[^/\s]+/i.test(raw)) {
      throw new Error("请输入以 http:// 或 https:// 开头的有效服务器地址");
    }
    return raw.replace(/\/+$/, "");
  }
  return choice;
}

if (authEls.appServerSelect) {
  authEls.appServerSelect.addEventListener("change", () => {
    const isCustom = authEls.appServerSelect.value === "__custom__";
    if (authEls.appCustomServerWrap) {
      authEls.appCustomServerWrap.classList.toggle("hidden", !isCustom);
    }
    if (isCustom && authEls.appCustomServerInput) {
      authEls.appCustomServerInput.focus();
    }
  });
}

if (authEls.enterOfflineBtn) {
  authEls.enterOfflineBtn.addEventListener("click", async () => {
    setAppMode("offline");
    if (authEls.loginError) authEls.loginError.classList.add("hidden");
    await refreshCatalogState();
    showToast("已进入离线单机模式，可直接使用内置目录");
  });
}

if (authEls.switchModeBtn) {
  authEls.switchModeBtn.addEventListener("click", async () => {
    const nextMode = getAppMode() === "offline" ? "cloud" : "offline";
    setAppMode(nextMode);
    toggleHeaderDrawer("none");
    await refreshCatalogState();
    showToast(nextMode === "offline" ? "已切换到离线检索模式" : "已切回云端模式");
  });
}

if (authEls.switchServerBtn) {
  authEls.switchServerBtn.addEventListener("click", () => {
    toggleHeaderDrawer("none");
    syncServerControlsFromStorage();
    showLoginGate("");
  });
}

if (authEls.loginForm) {
  authEls.loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const username = (authEls.loginUsernameInput?.value || "").trim();
    const password = authEls.loginPasswordInput?.value || "";
    if (!username || !password) {
      showLoginGate("请输入账号和密码");
      return;
    }
    if (authEls.loginSubmitBtn) {
      authEls.loginSubmitBtn.disabled = true;
      authEls.loginSubmitBtn.textContent = "登录中...";
    }
    try {
      if (isPackagedApp()) {
        const chosenUrl = readSelectedServerInput();
        saveServerBaseUrl(chosenUrl);
        setAppMode("cloud");
      }
      const resp = await performCloudFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          password,
          include_token: isPackagedApp(),
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        showLoginGate(data.error || "账号或密码错误");
        return;
      }
      if (isPackagedApp() && data.token) {
        saveTokenForServer(getServerBaseUrl(), data.token);
      }
      if (authEls.loginPasswordInput) authEls.loginPasswordInput.value = "";
      if (authEls.loginError) authEls.loginError.classList.add("hidden");
      await refreshCatalogState();
      showToast(`欢迎回来，${data.user?.display_name || data.user?.username || ""}`);
    } catch (err) {
      showLoginGate(err?.message?.includes("http") ? err.message : "连接服务器失败，请检查网络或切换离线模式");
      console.error(err);
    } finally {
      if (authEls.loginSubmitBtn) {
        authEls.loginSubmitBtn.disabled = false;
        authEls.loginSubmitBtn.textContent = "登录系统";
      }
    }
  });
}

if (authEls.togglePasswordBtn) {
  authEls.togglePasswordBtn.addEventListener("click", () => toggleHeaderDrawer("password"));
}

if (authEls.closePasswordBtn) {
  authEls.closePasswordBtn.addEventListener("click", () => toggleHeaderDrawer("none"));
}

if (authEls.logoutBtn) {
  authEls.logoutBtn.addEventListener("click", async () => {
    try {
      await performCloudFetch("/api/auth/logout", { method: "POST" });
    } catch (err) {
      console.error(err);
    }
    if (isPackagedApp()) clearTokenForServer(getServerBaseUrl());
    state.user = null;
    toggleHeaderDrawer("none");
    showLoginGate("");
    showToast("已退出登录");
  });
}

if (authEls.passwordForm) {
  authEls.passwordForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const oldPassword = authEls.oldPasswordInput?.value || "";
    const newPassword = authEls.newPasswordInput?.value || "";
    const confirmPassword = authEls.confirmPasswordInput?.value || "";
    const statusEl = authEls.passwordStatus;
    const setStatus = (msg, ok = false) => {
      if (!statusEl) return;
      statusEl.textContent = msg;
      statusEl.className = `status-text ${msg ? (ok ? "status-ok" : "status-err") : ""}`;
    };

    if (newPassword.length < 6) {
      setStatus("新密码至少需要 6 位", false);
      return;
    }
    if (newPassword !== confirmPassword) {
      setStatus("两次输入的新密码不一致", false);
      return;
    }

    if (authEls.savePasswordBtn) authEls.savePasswordBtn.disabled = true;
    setStatus("正在提交修改...", true);
    try {
      const resp = await fetch("/api/auth/change-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        setStatus(data.error || "修改失败", false);
        return;
      }
      if (authEls.oldPasswordInput) authEls.oldPasswordInput.value = "";
      if (authEls.newPasswordInput) authEls.newPasswordInput.value = "";
      if (authEls.confirmPasswordInput) authEls.confirmPasswordInput.value = "";
      setStatus(data.message || "密码已修改成功", true);
      showToast("密码已修改成功");
    } catch (err) {
      setStatus("网络错误，修改失败", false);
      console.error(err);
    } finally {
      if (authEls.savePasswordBtn) authEls.savePasswordBtn.disabled = false;
    }
  });
}

function generateStrongPassword(length = 12) {
  const upper = "ABCDEFGHJKLMNPQRSTUVWXYZ";
  const lower = "abcdefghjkmnpqrstuvwxyz";
  const digits = "23456789";
  const all = upper + lower + digits;
  const pick = (chars) => {
    const buf = new Uint32Array(1);
    window.crypto.getRandomValues(buf);
    return chars[buf[0] % chars.length];
  };
  const arr = [pick(upper), pick(upper), pick(lower), pick(lower), pick(digits), pick(digits)];
  while (arr.length < length) arr.push(pick(all));
  for (let i = arr.length - 1; i > 0; i -= 1) {
    const buf = new Uint32Array(1);
    window.crypto.getRandomValues(buf);
    const j = buf[0] % (i + 1);
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr.join("");
}

function renderUsersList(users = []) {
  if (!authEls.usersListBody) return;
  if (!users.length) {
    authEls.usersListBody.innerHTML = '<div class="users-empty">暂无账号记录</div>';
    return;
  }
  const adminCount = users.filter((u) => u.role === "admin").length;
  const currentUsername = state.user?.username || "";
  authEls.usersListBody.innerHTML = users
    .map((u) => {
      const isAdmin = u.role === "admin";
      const isSelf = u.username === currentUsername;
      const canDelete = !isSelf && !(isAdmin && adminCount <= 1);
      const roleCls = isAdmin ? "role-admin" : "role-grid";
      const roleText = isAdmin ? "管理员" : "网格员";
      const safeUser = escapeHtml(u.username);
      const safeDisplay = escapeHtml(u.display_name || roleText);
      const delTitle = isSelf
        ? "不能删除当前登录账号"
        : isAdmin && adminCount <= 1
          ? "至少保留 1 个管理员账号"
          : "删除该账号";
      return `
        <div class="user-row" data-username="${safeUser}">
          <div class="user-row-main">
            <div class="user-row-meta">
              <span class="role-badge ${roleCls}">${roleText}</span>
              <span class="user-row-name">${safeUser}</span>
              <span class="user-row-display">${safeDisplay}</span>
              ${isSelf ? '<span class="self-tag">当前登录</span>' : ""}
            </div>
            <div class="user-row-actions">
              <button type="button" class="btn-ghost btn-xs user-reset-toggle-btn" data-username="${safeUser}">重置密码</button>
              <button type="button" class="btn-ghost btn-xs btn-danger-ghost user-delete-btn" data-username="${safeUser}" title="${escapeHtml(delTitle)}" ${canDelete ? "" : "disabled"}>删除</button>
            </div>
          </div>
          <div class="user-reset-inline hidden">
            <input type="password" class="user-reset-input" placeholder="输入新密码（至少 6 位）" minlength="6" autocomplete="new-password">
            <button type="button" class="btn-primary btn-xs user-reset-save-btn" data-username="${safeUser}">保存新密码</button>
            <button type="button" class="btn-ghost btn-xs user-reset-cancel-btn">取消</button>
          </div>
        </div>
      `;
    })
    .join("");
}

async function refreshUsersList() {
  if (!authEls.usersListBody) return;
  const resp = await fetch("/api/auth/users");
  const data = await resp.json();
  if (!resp.ok) {
    authEls.usersListBody.innerHTML = `<div class="users-empty">${escapeHtml(data.error || "加载账号列表失败")}</div>`;
    return;
  }
  renderUsersList(data.users || []);
}

if (authEls.toggleUsersBtn) {
  authEls.toggleUsersBtn.addEventListener("click", () => toggleHeaderDrawer("users"));
}

if (authEls.closeUsersBtn) {
  authEls.closeUsersBtn.addEventListener("click", () => toggleHeaderDrawer("none"));
}

if (authEls.refreshUsersBtn) {
  authEls.refreshUsersBtn.addEventListener("click", () => {
    refreshUsersList().catch(console.error);
  });
}

if (authEls.genUserPwBtn && authEls.newUserPasswordInput) {
  authEls.genUserPwBtn.addEventListener("click", () => {
    const pw = generateStrongPassword(12);
    authEls.newUserPasswordInput.value = pw;
    authEls.newUserPasswordInput.type = "text";
    const visBtn = authEls.createUserForm?.querySelector('.toggle-vis-btn[data-target="newUserPasswordInput"]');
    if (visBtn) visBtn.textContent = "隐藏";
  });
}

if (authEls.createUserForm) {
  authEls.createUserForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const username = (authEls.newUserNameInput?.value || "").trim();
    const role = authEls.newUserRoleSelect?.value || "grid";
    const displayName = (authEls.newUserDisplayInput?.value || "").trim();
    const password = authEls.newUserPasswordInput?.value || "";
    const statusEl = authEls.createUserStatus;
    const setStatus = (msg, ok = false) => {
      if (!statusEl) return;
      statusEl.textContent = msg;
      statusEl.className = `status-text ${msg ? (ok ? "status-ok" : "status-err") : ""}`;
    };

    if (password.length < 6) {
      setStatus("初始密码至少需要 6 位", false);
      return;
    }
    if (authEls.createUserBtn) authEls.createUserBtn.disabled = true;
    setStatus("正在创建账号...", true);
    try {
      const resp = await fetch("/api/auth/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, role, password, display_name: displayName }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        setStatus(data.error || "新增账号失败", false);
        return;
      }
      if (authEls.newUserNameInput) authEls.newUserNameInput.value = "";
      if (authEls.newUserDisplayInput) authEls.newUserDisplayInput.value = "";
      if (authEls.newUserPasswordInput) authEls.newUserPasswordInput.value = "";
      renderUsersList(data.users || []);
      setStatus(data.message || `已新增账号「${username}」`, true);
      showToast(`已新增账号：${username}`);
    } catch (err) {
      setStatus("网络错误，新增失败", false);
      console.error(err);
    } finally {
      if (authEls.createUserBtn) authEls.createUserBtn.disabled = false;
    }
  });
}

if (authEls.usersListBody) {
  authEls.usersListBody.addEventListener("click", async (e) => {
    const row = e.target.closest(".user-row");
    if (!row) return;

    const resetToggle = e.target.closest(".user-reset-toggle-btn");
    if (resetToggle) {
      const box = row.querySelector(".user-reset-inline");
      if (box) {
        box.classList.toggle("hidden");
        if (!box.classList.contains("hidden")) {
          box.querySelector(".user-reset-input")?.focus();
        }
      }
      return;
    }

    const resetCancel = e.target.closest(".user-reset-cancel-btn");
    if (resetCancel) {
      const box = row.querySelector(".user-reset-inline");
      if (box) {
        const inp = box.querySelector(".user-reset-input");
        if (inp) inp.value = "";
        box.classList.add("hidden");
      }
      return;
    }

    const resetSave = e.target.closest(".user-reset-save-btn");
    if (resetSave) {
      const username = resetSave.dataset.username || "";
      const inp = row.querySelector(".user-reset-input");
      const newPassword = inp?.value || "";
      if (newPassword.length < 6) {
        showToast("新密码至少需要 6 位");
        inp?.focus();
        return;
      }
      resetSave.disabled = true;
      try {
        const resp = await fetch("/api/auth/users/reset-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, new_password: newPassword }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          showToast(data.error || "重设密码失败");
          return;
        }
        renderUsersList(data.users || []);
        showToast(data.message || `已重设「${username}」密码`);
      } catch (err) {
        showToast("网络错误，重设失败");
        console.error(err);
      } finally {
        resetSave.disabled = false;
      }
      return;
    }

    const delBtn = e.target.closest(".user-delete-btn");
    if (delBtn && !delBtn.disabled) {
      const username = delBtn.dataset.username || "";
      if (delBtn.dataset.confirm !== "1") {
        delBtn.dataset.confirm = "1";
        delBtn.textContent = "确认删除?";
        window.setTimeout(() => {
          if (delBtn.isConnected && delBtn.dataset.confirm === "1") {
            delBtn.dataset.confirm = "";
            delBtn.textContent = "删除";
          }
        }, 4000);
        return;
      }
      delBtn.disabled = true;
      try {
        const resp = await fetch("/api/auth/users/delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          showToast(data.error || "删除账号失败");
          delBtn.disabled = false;
          delBtn.dataset.confirm = "";
          delBtn.textContent = "删除";
          return;
        }
        renderUsersList(data.users || []);
        showToast(data.message || `已删除账号「${username}」`);
      } catch (err) {
        showToast("网络错误，删除失败");
        delBtn.disabled = false;
        console.error(err);
      }
    }
  });
}

init().catch((err) => {
  showAppShell();
  els.modeBadge.textContent = "加载失败，请刷新重试";
  console.error(err);
});
