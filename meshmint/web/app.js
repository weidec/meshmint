/* MeshMint web studio — vanilla JS, no dependencies, no network beyond this server. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const TAU = Math.PI * 2;
  const INT = new Intl.NumberFormat("en-US");
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const nfmt = (v, d = 1) => {
    const n = Number(v);
    if (!Number.isFinite(n)) return "—";
    return n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  };
  const bytesLabel = (n) => {
    if (n >= 1048576) return `${(n / 1048576).toFixed(1)} MB`;
    if (n >= 1024) return `${(n / 1024).toFixed(n >= 102400 ? 0 : 1)} KB`;
    return `${n} B`;
  };

  // ------------------------------------------------------------------ state

  const AUTO_DEFAULTS = { size_mm: 120, detail: 80, ribs: 8, twist: 0.25, wall_mm: 2.4 };
  const TEXT_KEYS = ["size_mm", "detail", "ribs", "twist", "wall_mm"];
  const RELIEF_KEYS = ["width_mm", "depth_mm", "base_mm", "max_grid"];
  const TEXT_DEFS = {
    size_mm: { key: "size_mm", label: "主尺寸", unit: " mm", decimals: 0, step: 1 },
    detail: { key: "detail", label: "细节密度", unit: "", decimals: 0, step: 1 },
    ribs: { key: "ribs", label: "棱 / 瓣 / 齿 / 槽数", unit: "", decimals: 0, step: 1 },
    twist: { key: "twist", label: "扭转 / 螺旋圈数", unit: " 圈", decimals: 2, step: 0.01 },
    wall_mm: { key: "wall_mm", label: "壁厚", unit: " mm", decimals: 2, step: 0.01 },
  };
  const RELIEF_DEFS = {
    width_mm: { key: "width_mm", label: "底板宽度", unit: " mm", decimals: 0, step: 1 },
    depth_mm: { key: "depth_mm", label: "最大浮雕深度", unit: " mm", decimals: 1, step: 0.1 },
    base_mm: { key: "base_mm", label: "底板厚度", unit: " mm", decimals: 1, step: 0.1 },
    max_grid: { key: "max_grid", label: "采样网格 · 最长边", unit: " 格", decimals: 0, step: 1 },
  };
  const IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/bmp", "image/x-ms-bmp"]);

  const state = {
    catalog: null,
    health: null,
    family: "auto",
    detectedFamily: null,
    textValues: {},
    textDirty: new Set(),
    reliefValues: {},
    reliefMode: "blend",
    image: null,
    last: null,
    busy: false,
    requestId: 0,
    examples: {},
    familySpecs: {},
    maxPrompt: 500,
    maxImageBytes: 12 * 1024 * 1024,
  };

  const textRows = {};
  const reliefRows = {};
  let familyCards = [];
  let exampleButtons = [];
  let exportButtons = [];
  let modeButtons = [];
  let toastTimer = 0;

  // ------------------------------------------------------------------ toast

  function toast(message, kind = "info") {
    const el = $("toast");
    el.textContent = message;
    el.className = "toast is-visible" + (kind === "error" ? " is-error" : kind === "ok" ? " is-ok" : "");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => el.classList.remove("is-visible"), kind === "error" ? 5600 : 2800);
  }

  function showError(which, message) {
    const el = $(which === "text" ? "text-error" : "image-error");
    el.textContent = message;
    el.hidden = false;
  }
  function hideError(which) {
    const el = $(which === "text" ? "text-error" : "image-error");
    el.hidden = true;
    el.textContent = "";
  }

  // -------------------------------------------------------------------- api

  async function readError(res) {
    try {
      const data = await res.json();
      if (data && data.error && data.error.message) return data.error.message;
    } catch (err) { /* not JSON */ }
    return `请求失败（HTTP ${res.status}）`;
  }

  async function apiGet(path) {
    let res;
    try {
      res = await fetch(path, { headers: { Accept: "application/json" } });
    } catch (err) {
      throw new Error("无法连接本地服务，请确认 MeshMint 仍在运行。");
    }
    if (!res.ok) throw new Error(await readError(res));
    return res.json();
  }

  async function apiPost(path, payload) {
    let res;
    try {
      res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } catch (err) {
      throw new Error("无法连接本地服务，请确认 MeshMint 仍在运行。");
    }
    if (!res.ok) throw new Error(await readError(res));
    return res.json();
  }

  // --------------------------------------------------------------- catalog

  function safeIcon(name) {
    return typeof name === "string" && /^[a-z0-9-]+$/.test(name) ? name : "auto";
  }

  function setEngine(ok, detail) {
    const pill = $("engine-pill");
    pill.classList.toggle("is-ok", !!ok);
    pill.classList.toggle("is-bad", !ok);
    $("engine-text").textContent = ok ? (detail || "本地引擎就绪") : (detail || "本地引擎离线");
  }

  function populateCatalog(catalog, health) {
    state.maxPrompt = health.max_prompt_length || 500;
    state.maxImageBytes = (health.max_upload_mb || 12) * 1024 * 1024;
    $("prompt").maxLength = state.maxPrompt;

    // one-click examples
    const exWrap = $("examples");
    exWrap.textContent = "";
    exampleButtons = [];
    for (const ex of catalog.examples) {
      state.examples[ex.id] = ex;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "example";
      btn.dataset.example = ex.id;
      btn.title = ex.prompt;
      const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      icon.setAttribute("class", "icon");
      icon.setAttribute("aria-hidden", "true");
      const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
      use.setAttribute("href", `#i-${safeIcon(ex.icon)}`);
      icon.appendChild(use);
      const label = document.createElement("span");
      label.textContent = ex.label;
      btn.append(icon, label);
      btn.addEventListener("click", () => useExample(ex));
      exWrap.appendChild(btn);
      exampleButtons.push(btn);
    }

    // family cards and the auto-detect card
    const famWrap = $("families");
    famWrap.textContent = "";
    const auto = document.createElement("button");
    auto.type = "button";
    auto.className = "family family-auto";
    auto.dataset.family = "auto";
    auto.title = "不锁定家族：按提示词里的关键词选择六个家族之一";
    auto.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-auto"></use></svg><span>自动识别</span><span class="family-auto-hint">按提示词匹配</span>';
    auto.addEventListener("click", () => {
      if (state.busy) return;
      clearExampleHighlight();
      selectFamily("auto", { applyDefaults: true });
    });
    famWrap.appendChild(auto);
    for (const fam of catalog.families) {
      state.familySpecs[fam.id] = fam;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "family";
      btn.dataset.family = fam.id;
      btn.title = `${fam.description}（${fam.hollow ? "空心壳" : "实心"}）`;
      btn.innerHTML = `<svg class="icon" aria-hidden="true"><use href="#i-${safeIcon(fam.icon)}"></use></svg><span></span>`;
      btn.querySelector("span").textContent = fam.name;
      btn.addEventListener("click", () => {
        if (state.busy) return;
        clearExampleHighlight();
        selectFamily(fam.id, { applyDefaults: true });
      });
      famWrap.appendChild(btn);
    }
    familyCards = Array.from(famWrap.querySelectorAll("[data-family]"));

    // text parameter sliders
    const tp = $("text-params");
    tp.textContent = "";
    for (const key of TEXT_KEYS) {
      delete textRows[key];
      const def = TEXT_DEFS[key];
      const lim = catalog.text_limits[key] || [0, 1];
      const row = makeParamRow(`p-text-${key}`, def, lim, (value) => {
        state.textValues[key] = value;
        state.textDirty.add(key);
        textRows[key].el.classList.add("is-dirty");
        refreshTextRow(key);
      });
      tp.appendChild(row.el);
      textRows[key] = row;
    }

    // relief modes
    const seg = $("relief-modes");
    seg.textContent = "";
    modeButtons = [];
    for (const mode of catalog.relief.modes) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "seg-btn";
      btn.dataset.mode = mode.id;
      const label = document.createElement("span");
      label.textContent = mode.label;
      const code = document.createElement("i");
      code.textContent = mode.id;
      btn.append(label, code);
      btn.addEventListener("click", () => setReliefMode(mode.id));
      seg.appendChild(btn);
      modeButtons.push(btn);
    }

    // relief sliders
    const rp = $("relief-params");
    rp.textContent = "";
    for (const key of RELIEF_KEYS) {
      delete reliefRows[key];
      const def = RELIEF_DEFS[key];
      const lim = catalog.relief.limits[key] || [0, 1];
      const row = makeParamRow(`p-relief-${key}`, def, lim, (value) => {
        state.reliefValues[key] = value;
        refreshReliefRow(key);
      });
      rp.appendChild(row.el);
      reliefRows[key] = row;
    }

    setReliefMode(catalog.relief.defaults.mode || "blend");
    applyReliefValues(catalog.relief.defaults);
    $("pillow-note").hidden = !!health.pillow;
  }

  function makeParamRow(id, def, limits, onInput) {
    const el = document.createElement("div");
    el.className = "param";
    const head = document.createElement("div");
    head.className = "param-head";
    const label = document.createElement("label");
    label.className = "param-label";
    label.htmlFor = id;
    const labelText = document.createElement("span");
    labelText.textContent = def.label;
    const code = document.createElement("i");
    code.textContent = def.key;
    label.append(labelText, code);
    const out = document.createElement("output");
    out.className = "param-value";
    out.htmlFor = id;
    head.append(label, out);
    const input = document.createElement("input");
    input.type = "range";
    input.id = id;
    input.min = String(limits[0]);
    input.max = String(limits[1]);
    input.step = String(def.step);
    const start = (Number(limits[0]) + Number(limits[1])) / 2;
    input.value = String(start);
    input.setAttribute("aria-label", def.label);
    input.addEventListener("input", () => onInput(Number(input.value)));
    el.append(head, input);
    return { el, input, out, labelText, label, key: def.key };
  }

  function setFill(input, value) {
    const lo = Number(input.min);
    const hi = Number(input.max);
    const pct = hi > lo ? ((value - lo) / (hi - lo)) * 100 : 0;
    input.style.setProperty("--fill", `${clamp(pct, 0, 100).toFixed(2)}%`);
  }

  function refreshTextRow(key) {
    const row = textRows[key];
    const def = TEXT_DEFS[key];
    const value = state.textValues[key];
    row.out.textContent = `${nfmt(value, def.decimals)}${def.unit}`;
    setFill(row.input, value);
  }

  function refreshReliefRow(key) {
    const row = reliefRows[key];
    const def = RELIEF_DEFS[key];
    const value = state.reliefValues[key];
    row.out.textContent = `${nfmt(value, def.decimals)}${def.unit}`;
    setFill(row.input, value);
  }

  function applyTextValues(values, markClean = true) {
    for (const key of TEXT_KEYS) {
      const row = textRows[key];
      if (!row) continue;
      const limits = state.catalog.text_limits[key] || [0, 1];
      let lo = Number(limits[0]);
      let hi = Number(limits[1]);
      const raw = Number(values[key]);
      const value = Number.isFinite(raw) ? raw : (state.textValues[key] ?? (lo + hi) / 2);
      // A prompt such as "300 mm" may exceed the friendly slider range; widen
      // the slider so the displayed value stays truthful.
      lo = Math.min(lo, value);
      hi = Math.max(hi, value);
      row.input.min = String(lo);
      row.input.max = String(hi);
      row.input.value = String(value);
      state.textValues[key] = Number(row.input.value);
      refreshTextRow(key);
      if (markClean) row.el.classList.remove("is-dirty");
    }
    if (markClean) state.textDirty.clear();
  }

  function applyReliefValues(values) {
    for (const key of RELIEF_KEYS) {
      const row = reliefRows[key];
      if (!row) continue;
      const raw = Number(values[key]);
      if (Number.isFinite(raw)) {
        row.input.value = String(raw);
        state.reliefValues[key] = Number(row.input.value);
        refreshReliefRow(key);
      }
    }
  }

  // ------------------------------------------------------------ text mode

  function updatePromptCount() {
    const len = $("prompt").value.length;
    const el = $("prompt-count");
    el.textContent = `${len} / ${state.maxPrompt}`;
    el.classList.toggle("is-max", len >= state.maxPrompt);
  }

  function clearExampleHighlight() {
    for (const btn of exampleButtons) btn.classList.remove("is-current");
  }

  function markDetected(familyId) {
    for (const card of familyCards) card.classList.remove("is-detected");
    if (state.family !== "auto" || !familyId) return;
    const card = familyCards.find((c) => c.dataset.family === familyId);
    if (card) card.classList.add("is-detected");
  }

  function selectFamily(familyId, { applyDefaults = true } = {}) {
    state.family = familyId;
    for (const card of familyCards) card.classList.toggle("is-active", card.dataset.family === familyId);
    const spec = familyId === "auto" ? null : state.familySpecs[familyId];
    if (spec) {
      textRows.ribs.labelText.textContent = spec.ribs_label;
      textRows.twist.labelText.textContent = spec.twist_label;
      textRows.wall_mm.el.hidden = !spec.hollow;
      $("family-mode-hint").textContent = `手动指定 · ${spec.hollow ? "空心壳" : "实心"}`;
      if (!spec.hollow) state.textDirty.delete("wall_mm");
    } else {
      textRows.ribs.labelText.textContent = TEXT_DEFS.ribs.label;
      textRows.twist.labelText.textContent = TEXT_DEFS.twist.label;
      textRows.wall_mm.el.hidden = false;
      $("family-mode-hint").textContent = "按提示词关键词自动识别";
    }
    if (applyDefaults) {
      applyTextValues(spec ? spec.defaults : AUTO_DEFAULTS, true);
    }
    markDetected(state.detectedFamily);
  }

  function resetParams() {
    if (state.busy) return;
    const spec = state.family === "auto" ? null : state.familySpecs[state.family];
    applyTextValues(spec ? spec.defaults : AUTO_DEFAULTS, true);
    hideError("text");
    toast(spec ? `已恢复「${spec.name}」的默认参数` : "已恢复通用默认参数");
  }

  function buildOverrides() {
    const overrides = {};
    for (const key of state.textDirty) {
      if (!TEXT_KEYS.includes(key)) continue;
      const row = textRows[key];
      if (!row || row.el.hidden) continue;
      overrides[key] = state.textValues[key];
    }
    return overrides;
  }

  function syncAfterText(design) {
    const spec = state.familySpecs[design.family];
    if (!spec) return;
    if (state.family !== "auto") {
      // Manual family is unchanged; keep its labels. Auto keeps generic labels.
      textRows.wall_mm.el.hidden = !spec.hollow;
    }
    applyTextValues(design.params, true);
    // Re-apply the hidden state for a manual solid family (applyTextValues
    // does not touch visibility) and make sure no hidden dirty value leaks.
    if (state.family !== "auto" && !spec.hollow) state.textDirty.delete("wall_mm");
  }

  function readSeed() {
    const raw = $("seed").value.trim();
    if (!/^\d+$/.test(raw)) return null;
    const seed = Number(raw);
    if (!Number.isSafeInteger(seed) || seed < 0 || seed > 2147483647) return null;
    return seed;
  }

  function useExample(ex) {
    if (state.busy) return;
    clearExampleHighlight();
    $("prompt").value = ex.prompt;
    updatePromptCount();
    $("seed").value = String(ex.seed ?? 0);
    selectFamily(ex.family_hint, { applyDefaults: true });
    hideError("text");
    const btn = exampleButtons.find((b) => b.dataset.example === ex.id);
    if (btn) btn.classList.add("is-current");
    runText();
  }

  async function runText() {
    if (state.busy) return;
    hideError("text");
    const prompt = $("prompt").value.trim();
    if (!prompt) {
      showError("text", "请先输入提示词，例如「扭转花瓶」。");
      $("prompt").focus();
      return;
    }
    const seed = readSeed();
    if (seed === null) {
      showError("text", "随机种子应为 0–2147483647 的整数。");
      $("seed").focus();
      return;
    }
    const payload = { prompt, seed, family: state.family };
    const overrides = buildOverrides();
    if (Object.keys(overrides).length) payload.params = overrides;

    setBusy(true);
    const reqId = ++state.requestId;
    try {
      const data = await apiPost("/api/generate", payload);
      if (reqId !== state.requestId) return;
      state.last = {
        kind: "text",
        payload,
        design: data.design,
        report: data.report,
        mesh: data.mesh,
      };
      state.detectedFamily = data.design.family;
      syncAfterText(data.design);
      markDetected(state.family === "auto" ? data.design.family : null);
      setModel(data.mesh, "text");
      renderResult();
    } catch (err) {
      if (reqId === state.requestId) {
        showError("text", err.message);
        toast(err.message, "error");
      }
    } finally {
      if (reqId === state.requestId) setBusy(false);
    }
  }

  // ----------------------------------------------------------- image mode

  function setReliefMode(mode) {
    state.reliefMode = mode;
    for (const btn of modeButtons) {
      const on = btn.dataset.mode === mode;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    }
    const info = state.catalog && state.catalog.relief.modes.find((m) => m.id === mode);
    $("relief-mode-hint").textContent = info ? info.hint : "";
  }

  function setImage(img) {
    state.image = img;
    const zone = $("dropzone");
    zone.classList.add("has-image");
    $("drop-empty").hidden = true;
    $("drop-preview").hidden = false;
    $("image-preview").src = img.dataUrl;
    $("image-name").textContent = img.name;
    $("image-dims").textContent = `${img.width}×${img.height} · ${bytesLabel(img.size)}`;
  }

  function handleImageFile(file) {
    hideError("image");
    if (!file) return;
    const name = file.name || "image";
    const extOk = /\.(png|jpe?g|webp|bmp)$/i.test(name);
    const typeOk = IMAGE_TYPES.has((file.type || "").toLowerCase());
    if (!extOk && !typeOk) {
      showError("image", "仅支持 PNG / JPG / WebP / BMP 栅格图片（不支持 SVG、GIF、PDF）。");
      return;
    }
    if (file.size === 0) {
      showError("image", "图片内容为空。");
      return;
    }
    if (file.size > state.maxImageBytes) {
      showError("image", `图片过大：最大 ${Math.round(state.maxImageBytes / 1048576)} MB。`);
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => showError("image", "读取图片失败，请重试。");
    reader.onload = () => {
      const dataUrl = String(reader.result || "");
      const probe = new Image();
      probe.onload = () => {
        setImage({ dataUrl, name, size: file.size, width: probe.naturalWidth, height: probe.naturalHeight });
        hideError("image");
      };
      probe.onerror = () => showError("image", "无法识别这张图片，请换一张 PNG / JPG / WebP / BMP 文件。");
      probe.src = dataUrl;
    };
    reader.readAsDataURL(file);
  }

  async function loadDemoImage(generate) {
    try {
      const res = await fetch("/static/demo-relief.png");
      if (!res.ok) throw new Error("无法读取示例图片。");
      const blob = await res.blob();
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("读取示例图片失败。"));
        reader.readAsDataURL(blob);
      });
      const probe = await new Promise((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve(img);
        img.onerror = () => reject(new Error("示例图片解码失败。"));
        img.src = dataUrl;
      });
      setImage({
        dataUrl,
        name: "像素远山 · demo-relief.png",
        size: blob.size,
        width: probe.naturalWidth,
        height: probe.naturalHeight,
      });
      hideError("image");
      if (generate) await runRelief();
    } catch (err) {
      showError("image", err.message);
      toast(err.message, "error");
    }
  }

  async function runRelief() {
    if (state.busy) return;
    hideError("image");
    if (!state.image) {
      showError("image", "请先选择一张图片，或点击「载入示例图 · 像素远山」。");
      return;
    }
    const params = { ...state.reliefValues, mode: state.reliefMode };
    for (const key of RELIEF_KEYS) params[key] = Number(params[key]);
    params.max_grid = Math.round(params.max_grid);
    const payload = { params, image_base64: state.image.dataUrl };

    setBusy(true);
    const reqId = ++state.requestId;
    try {
      const data = await apiPost("/api/relief", payload);
      if (reqId !== state.requestId) return;
      state.last = {
        kind: "relief",
        payload,
        design: data.design,
        report: data.report,
        mesh: data.mesh,
      };
      state.detectedFamily = null;
      markDetected(null);
      setModel(data.mesh, "relief");
      renderResult();
    } catch (err) {
      if (reqId === state.requestId) {
        showError("image", err.message);
        toast(err.message, "error");
      }
    } finally {
      if (reqId === state.requestId) setBusy(false);
    }
  }

  // -------------------------------------------------------------- exports

  function refreshExportButtons() {
    for (const btn of exportButtons) {
      btn.disabled = !state.last || state.busy;
    }
  }

  async function exportMesh(fmt, btn) {
    if (!state.last || state.busy) return;
    hideError("text");
    hideError("image");
    btn.classList.add("is-busy");
    btn.disabled = true;
    try {
      const res = await fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...state.last.payload, kind: state.last.kind, format: fmt }),
      });
      if (!res.ok) throw new Error(await readError(res));
      const blob = await res.blob();
      const filename = `${state.last.design.filename_base}.${fmt}`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.style.display = "none";
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 3000);
      toast(`已导出 ${filename} · ${bytesLabel(blob.size)}`, "ok");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.classList.remove("is-busy");
      refreshExportButtons();
    }
  }

  // ---------------------------------------------------------- result panel

  function setVal(el, text, cls) {
    el.textContent = text;
    el.classList.remove("is-ok", "is-bad");
    if (cls) el.classList.add(cls);
  }

  function emptyEl(el) {
    while (el.firstChild) el.removeChild(el.firstChild);
  }

  function designRow(dl, name, value, isText) {
    const row = document.createElement("div");
    const dt = document.createElement("dt");
    dt.textContent = name;
    const dd = document.createElement("dd");
    dd.textContent = value;
    if (isText) dd.classList.add("is-text");
    row.append(dt, dd);
    dl.appendChild(row);
  }

  function renderResult() {
    const last = state.last;
    if (!last) return;
    const { design, report } = last;
    const s = report.stats;
    const size = s.bbox_mm.size;

    $("stat-tris").textContent = INT.format(s.triangles);
    $("stat-verts").textContent = INT.format(s.vertices);
    $("stat-bbox").textContent = `${nfmt(size[0], 1)} × ${nfmt(size[1], 1)} × ${nfmt(size[2], 1)}`;
    $("stat-volume").textContent = nfmt(s.volume_cm3, 2);
    setVal($("stat-nonmanifold"), String(s.nonmanifold_edges), s.nonmanifold_edges === 0 ? "is-ok" : "is-bad");
    setVal($("stat-watertight"), s.watertight ? "是" : "否", s.watertight ? "is-ok" : "is-bad");

    const ok = !!report.print_ready;
    const verdict = $("verdict");
    verdict.className = `verdict ${ok ? "is-ok" : "is-warn"}`;
    $("verdict-title").textContent = ok ? "通过 · 可进入切片检查" : `需留意 · ${report.warnings.length} 项提示`;
    $("verdict-sub").textContent = ok
      ? "水密闭合 · 流形 · 绕序一致 · 体积为正"
      : "几何已生成并可导出；导出前请先阅读提示。";
    const use = $("verdict-icon").querySelector("use");
    if (use) use.setAttribute("href", ok ? "#i-check" : "#i-alert");

    const warnings = $("warnings");
    emptyEl(warnings);
    if (report.warnings.length) {
      warnings.hidden = false;
      for (const warning of report.warnings) {
        const li = document.createElement("li");
        li.textContent = warning;
        warnings.appendChild(li);
      }
    } else {
      warnings.hidden = true;
    }

    $("spec-volume").textContent = `${nfmt(s.volume_cm3, 2)} cm³`;
    $("spec-area").textContent = `${nfmt(s.surface_area_cm2, 2)} cm²`;
    setVal($("spec-volume"), `${nfmt(s.volume_cm3, 2)} cm³`, s.volume_mm3 > 0 ? "is-ok" : "is-bad");
    setVal($("spec-boundary"), String(s.boundary_edges), s.boundary_edges === 0 ? "is-ok" : "is-bad");
    setVal($("spec-nonmanifold"), String(s.nonmanifold_edges), s.nonmanifold_edges === 0 ? "is-ok" : "is-bad");
    setVal($("spec-inconsistent"), String(s.inconsistent_edges), s.inconsistent_edges === 0 ? "is-ok" : "is-bad");
    setVal($("spec-degenerate"), String(s.degenerate_triangles), s.degenerate_triangles === 0 ? "is-ok" : "is-bad");
    $("spec-components").textContent = String(s.components);

    const info = $("design-info");
    emptyEl(info);
    if (last.kind === "text") {
      designRow(info, "造型", `${design.family_name} · ${design.family_en}`);
      if (design.variant) designRow(info, "款式", design.variant === "gear" ? "齿轮 · gear" : "纪念章 · medal");
      designRow(info, "种子", String(design.seed));
      const p = design.params;
      designRow(
        info,
        "参数",
        `${nfmt(p.size_mm, 0)} mm · 细节 ${p.detail} · 数量 ${p.ribs} · 扭转 ${nfmt(p.twist, 2)} · 壁厚 ${nfmt(p.wall_mm, 1)} mm`
      );
      designRow(info, "输入", design.prompt, true);
    } else {
      const modes = state.catalog ? state.catalog.relief.modes : [];
      const info2 = modes.find((m) => m.id === design.mode);
      designRow(info, "造型", "图片浮雕 · Bas-relief");
      designRow(info, "高度模式", `${info2 ? info2.label + " · " : ""}${design.mode}`);
      designRow(info, "采样网格", `${design.cols} × ${design.rows} · 最长边 ${design.max_grid}`);
      designRow(
        info,
        "浮雕尺寸",
        `${nfmt(design.width_mm, 0)} × ${nfmt(design.height_mm, 0)} mm · 深 ${nfmt(design.depth_mm, 1)} · 底 ${nfmt(design.base_mm, 1)}`
      );
      designRow(info, "图片", `${design.source.width} × ${design.source.height} · ${design.source.format}`, true);
    }

    $("vp-name").textContent = last.kind === "text"
      ? `${design.family} · seed ${design.seed}`
      : `image_relief · ${design.mode} · ${design.cols}×${design.rows}`;
    const badge = $("vp-badge");
    badge.classList.remove("is-idle", "is-warn");
    badge.classList.toggle("is-warn", !s.watertight);
    $("vp-badge-text").textContent = s.watertight ? "水密 · WATERTIGHT" : "未水密 · CHECK MESH";
    $("vp-empty").hidden = true;

    refreshExportButtons();
  }

  function setBusy(busy) {
    state.busy = busy;
    $("btn-generate-text").disabled = busy;
    $("btn-generate-image").disabled = busy;
    $("vp-loading").hidden = !busy;
    document.querySelector(".controls").classList.toggle("is-busy", busy);
    refreshExportButtons();
  }

  // ------------------------------------------------------------ 3D viewer

  const MESH_VS = `
    attribute vec3 aPosition;
    attribute vec3 aNormal;
    uniform mat4 uViewProj;
    varying vec3 vNormal;
    varying vec3 vPos;
    void main() {
      vNormal = aNormal;
      vPos = aPosition;
      gl_Position = uViewProj * vec4(aPosition, 1.0);
    }`;

  const MESH_FS = `
    #ifdef GL_FRAGMENT_PRECISION_HIGH
    precision highp float;
    #else
    precision mediump float;
    #endif
    uniform vec3 uEye;
    uniform vec3 uBase;
    uniform vec3 uAccent;
    varying vec3 vNormal;
    varying vec3 vPos;
    void main() {
      vec3 N = normalize(vNormal);
      vec3 V = normalize(uEye - vPos);
      vec3 L1 = normalize(vec3(-0.42, 0.82, 0.55));
      vec3 L2 = normalize(vec3(0.78, 0.25, 0.42));
      float wrap = 0.5 + 0.5 * dot(N, L1);
      float fill = max(dot(N, L2), 0.0);
      vec3 H = normalize(L1 + V);
      float spec = pow(max(dot(N, H), 0.0), 38.0);
      float rim = pow(1.0 - clamp(dot(N, V), 0.0, 1.0), 3.0);
      float hemi = 0.5 + 0.5 * N.y;
      vec3 col = uBase * (0.10 + 0.12 * hemi);
      col += uBase * pow(wrap, 1.6) * 0.70;
      col += uAccent * fill * 0.20 * (0.35 + 0.65 * hemi);
      col += mix(uBase, vec3(1.0, 0.98, 0.93), 0.75) * spec * 0.55;
      col += uAccent * rim * 0.26;
      col = col / (col + vec3(0.62)) * 1.34;
      gl_FragColor = vec4(col, 1.0);
    }`;

  const LINE_VS = `
    attribute vec3 aPosition;
    attribute float aAlpha;
    uniform mat4 uViewProj;
    varying float vAlpha;
    void main() {
      vAlpha = aAlpha;
      gl_Position = uViewProj * vec4(aPosition, 1.0);
    }`;

  const LINE_FS = `
    #ifdef GL_FRAGMENT_PRECISION_HIGH
    precision highp float;
    #else
    precision mediump float;
    #endif
    uniform vec4 uColor;
    varying float vAlpha;
    void main() {
      gl_FragColor = vec4(uColor.rgb, uColor.a * vAlpha);
    }`;

  const FOV = (36 * Math.PI) / 180;
  const viewer = {
    ok: false,
    canvas: null,
    gl: null,
    gizmo: null,
    gctx: null,
    progMesh: null,
    progLine: null,
    fill: null,
    wire: null,
    grid: null,
    meshRef: null,
    meshInfo: null,
    hasMesh: false,
    az: -0.64,
    el: 0.3,
    zoom: 1,
    pan: [0, 0, 0],
    autoRotate: true,
    wireframe: false,
    dragging: false,
    dragMode: "rotate",
    pointers: new Map(),
    pinchDist: 0,
    basis: null,
    lastT: 0,
    color: { base: [0.48, 0.87, 0.71], accent: [1.0, 0.82, 0.56] },
  };

  function cross(a, b) {
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  }
  function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
  function norm3(a) {
    const l = Math.hypot(a[0], a[1], a[2]) || 1;
    return [a[0] / l, a[1] / l, a[2] / l];
  }

  function compileShader(gl, type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS) && !gl.isContextLost()) {
      const log = gl.getShaderInfoLog(sh);
      gl.deleteShader(sh);
      throw new Error(log || "shader compile failed");
    }
    return sh;
  }

  function createProgram(gl, vsSrc, fsSrc) {
    const prog = gl.createProgram();
    const vs = compileShader(gl, gl.VERTEX_SHADER, vsSrc);
    const fs = compileShader(gl, gl.FRAGMENT_SHADER, fsSrc);
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS) && !gl.isContextLost()) {
      const log = gl.getProgramInfoLog(prog);
      gl.deleteProgram(prog);
      throw new Error(log || "program link failed");
    }
    return prog;
  }

  function perspective(fovy, aspect, near, far) {
    const f = 1 / Math.tan(fovy / 2);
    const nf = 1 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, 2 * far * near * nf, 0,
    ]);
  }

  function lookAt(eye, target, up) {
    const z = norm3([eye[0] - target[0], eye[1] - target[1], eye[2] - target[2]]);
    let x = cross(up, z);
    const xl = Math.hypot(x[0], x[1], x[2]);
    x = xl < 1e-6 ? [1, 0, 0] : [x[0] / xl, x[1] / xl, x[2] / xl];
    const y = cross(z, x);
    return {
      mat: new Float32Array([
        x[0], y[0], z[0], 0,
        x[1], y[1], z[1], 0,
        x[2], y[2], z[2], 0,
        -dot(x, eye), -dot(y, eye), -dot(z, eye), 1,
      ]),
      right: x,
      up: y,
    };
  }

  function mat4Mul(a, b) {
    const out = new Float32Array(16);
    for (let c = 0; c < 4; c++) {
      for (let r = 0; r < 4; r++) {
        out[c * 4 + r] =
          a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
      }
    }
    return out;
  }

  function fitDistance(radius, aspect) {
    const hFov = 2 * Math.atan(Math.tan(FOV / 2) * aspect);
    const f = Math.min(FOV, hFov);
    return (radius / Math.sin(f / 2)) * 1.14 + radius * 0.08;
  }

  function initViewer() {
    viewer.canvas = $("gl");
    viewer.gizmo = $("gizmo");
    try {
      viewer.gctx = viewer.gizmo.getContext("2d");
    } catch (err) {
      viewer.gctx = null;
    }
    let gl = null;
    try {
      const opts = { antialias: true, alpha: true, premultipliedAlpha: true };
      gl = viewer.canvas.getContext("webgl", opts) || viewer.canvas.getContext("experimental-webgl", opts);
    } catch (err) {
      gl = null;
    }
    if (!gl) {
      webglUnavailable("当前浏览器 / 显卡无法创建 WebGL 上下文。生成、体检与导出仍然可用。");
      return;
    }
    viewer.gl = gl;
    try {
      viewer.progMesh = createProgram(gl, MESH_VS, MESH_FS);
      viewer.progLine = createProgram(gl, LINE_VS, LINE_FS);
    } catch (err) {
      webglUnavailable("WebGL 着色器初始化失败。生成、体检与导出仍然可用。");
      return;
    }
    viewer.ok = true;
    viewer.autoRotate = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    syncViewerButtons();
    bindViewerEvents();
    resizeCanvas();
    if (typeof ResizeObserver !== "undefined") {
      new ResizeObserver(resizeCanvas).observe(viewer.canvas);
    }
    window.addEventListener("resize", resizeCanvas);
    window.addEventListener("orientationchange", resizeCanvas);
    viewer.canvas.addEventListener("webglcontextlost", (event) => {
      event.preventDefault();
      viewer.ok = false;
      toast("WebGL 上下文丢失，请刷新页面恢复预览。", "error");
    });
    window.requestAnimationFrame(frame);
  }

  function webglUnavailable(message) {
    viewer.ok = false;
    $("empty-title").textContent = "WebGL 预览不可用";
    $("empty-sub").textContent = message;
    $("vp-empty").hidden = false;
    $("vp-badge").classList.add("is-idle");
    $("gizmo").style.display = "none";
    $("btn-autorotate").disabled = true;
    $("btn-wireframe").disabled = true;
    $("btn-reset-view").disabled = true;
  }

  function resizeCanvas() {
    if (!viewer.canvas) return;
    const rect = viewer.canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, Math.round(rect.width * dpr));
    const h = Math.max(1, Math.round(rect.height * dpr));
    if (viewer.canvas.width !== w || viewer.canvas.height !== h) {
      viewer.canvas.width = w;
      viewer.canvas.height = h;
    }
  }

  function syncViewerButtons() {
    const auto = $("btn-autorotate");
    auto.classList.toggle("is-active", viewer.autoRotate);
    auto.setAttribute("aria-pressed", viewer.autoRotate ? "true" : "false");
    const wire = $("btn-wireframe");
    wire.classList.toggle("is-active", viewer.wireframe);
    wire.setAttribute("aria-pressed", viewer.wireframe ? "true" : "false");
  }

  function resetCamera() {
    viewer.az = -0.64;
    viewer.el = 0.3;
    viewer.zoom = 1;
    viewer.pan = [0, 0, 0];
  }

  function pointerDistance() {
    const pts = Array.from(viewer.pointers.values());
    if (pts.length < 2) return 0;
    return Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
  }

  function panCamera(dx, dy) {
    const info = viewer.meshInfo;
    if (!info || !viewer.basis) return;
    const canvas = viewer.canvas;
    const aspect = Math.max(canvas.width, 1) / Math.max(canvas.height, 1);
    const dist = fitDistance(info.radius, aspect) * viewer.zoom;
    const scale = (2 * dist * Math.tan(FOV / 2)) / Math.max(canvas.clientHeight, 1);
    const { right, up } = viewer.basis;
    for (let i = 0; i < 3; i++) viewer.pan[i] += -right[i] * dx * scale + up[i] * dy * scale;
  }

  function bindViewerEvents() {
    const cv = viewer.canvas;
    cv.addEventListener("pointerdown", (event) => {
      if (!viewer.hasMesh) return;
      event.preventDefault();
      try { cv.setPointerCapture(event.pointerId); } catch (err) { /* ignore */ }
      cv.focus({ preventScroll: true });
      viewer.pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (viewer.pointers.size === 1) {
        viewer.dragMode = event.button === 1 || event.button === 2 || event.shiftKey ? "pan" : "rotate";
        viewer.dragging = true;
        cv.classList.add("is-dragging");
      } else if (viewer.pointers.size === 2) {
        viewer.dragMode = "pinch";
        viewer.pinchDist = pointerDistance();
      }
    });
    cv.addEventListener("pointermove", (event) => {
      const prev = viewer.pointers.get(event.pointerId);
      if (!prev) return;
      const cur = { x: event.clientX, y: event.clientY };
      if (viewer.dragMode === "pinch" && viewer.pointers.size >= 2) {
        viewer.pointers.set(event.pointerId, cur);
        const dist = pointerDistance();
        if (viewer.pinchDist > 0 && dist > 0) viewer.zoom = clamp(viewer.zoom * (viewer.pinchDist / dist), 0.5, 2.9);
        viewer.pinchDist = dist;
        return;
      }
      const dx = cur.x - prev.x;
      const dy = cur.y - prev.y;
      viewer.pointers.set(event.pointerId, cur);
      if (viewer.dragMode === "pan") {
        panCamera(dx, dy);
      } else {
        viewer.az -= dx * 0.0075;
        viewer.el = clamp(viewer.el + dy * 0.006, -0.25, 1.45);
      }
    });
    const endPointer = (event) => {
      viewer.pointers.delete(event.pointerId);
      if (viewer.pointers.size === 0) {
        viewer.dragging = false;
        cv.classList.remove("is-dragging");
      } else if (viewer.pointers.size === 1) {
        viewer.dragMode = "rotate";
      }
    };
    cv.addEventListener("pointerup", endPointer);
    cv.addEventListener("pointercancel", endPointer);
    cv.addEventListener("contextmenu", (event) => event.preventDefault());
    cv.addEventListener("wheel", (event) => {
      if (!viewer.hasMesh) return;
      event.preventDefault();
      const delta = event.deltaMode === 1 ? event.deltaY * 32 : event.deltaY;
      viewer.zoom = clamp(viewer.zoom * Math.exp(delta * 0.0012), 0.5, 2.9);
    }, { passive: false });
    cv.addEventListener("keydown", (event) => {
      if (!viewer.hasMesh) return;
      let handled = true;
      switch (event.key) {
        case "ArrowLeft": viewer.az -= 0.12; break;
        case "ArrowRight": viewer.az += 0.12; break;
        case "ArrowUp": viewer.el = clamp(viewer.el + 0.08, -0.25, 1.45); break;
        case "ArrowDown": viewer.el = clamp(viewer.el - 0.08, -0.25, 1.45); break;
        case "+": case "=": viewer.zoom = clamp(viewer.zoom * 0.9, 0.5, 2.9); break;
        case "-": case "_": viewer.zoom = clamp(viewer.zoom * 1.1, 0.5, 2.9); break;
        case "r": case "R": resetCamera(); break;
        default: handled = false;
      }
      if (handled) event.preventDefault();
    });
  }

  function buildGridBuffer(gl, hx, hz, floorY, radius) {
    const verts = [];
    const push = (ax, az, bx, bz, alpha) => {
      verts.push(ax, floorY, az, alpha, bx, floorY, bz, alpha);
    };
    const hs = Math.max(hx, hz, radius * 0.35, 1);
    const ringR = hs * 1.5 + radius * 0.12;
    const extent = ringR * 1.75;
    const halves = 14;
    const steps = 14;
    const span = extent * 2;
    for (let i = -halves; i <= halves; i++) {
      const t = i / halves;
      const major = i % 4 === 0;
      for (let k = 0; k < steps; k++) {
        const u0 = -extent + (span * k) / steps;
        const u1 = -extent + (span * (k + 1)) / steps;
        const r0x = Math.hypot(u0, t * extent) / extent;
        const r1x = Math.hypot(u1, t * extent) / extent;
        const ax = ((major ? 0.34 : 0.15) * ((Math.pow(Math.max(0, 1 - r0x * 0.9), 1.5) + Math.pow(Math.max(0, 1 - r1x * 0.9), 1.5)) / 2));
        if (ax > 0.004) push(u0, t * extent, u1, t * extent, ax);
        const r0z = Math.hypot(t * extent, u0) / extent;
        const r1z = Math.hypot(t * extent, u1) / extent;
        const az = ((major ? 0.34 : 0.15) * ((Math.pow(Math.max(0, 1 - r0z * 0.9), 1.5) + Math.pow(Math.max(0, 1 - r1z * 0.9), 1.5)) / 2));
        if (az > 0.004) push(t * extent, u0, t * extent, u1, az);
      }
    }
    const seg = 128;
    for (let i = 0; i < seg; i++) {
      const a0 = (i / seg) * TAU;
      const a1 = ((i + 1) / seg) * TAU;
      push(Math.cos(a0) * ringR, Math.sin(a0) * ringR, Math.cos(a1) * ringR, Math.sin(a1) * ringR, 0.45);
    }
    for (let i = 0; i < 72; i++) {
      const a = (i / 72) * TAU;
      const long = i % 6 === 0;
      const r1 = ringR * (long ? 1.075 : 1.03);
      push(Math.cos(a) * ringR, Math.sin(a) * ringR, Math.cos(a) * r1, Math.sin(a) * r1, long ? 0.6 : 0.38);
    }
    const crossLen = Math.max(1.2, radius * 0.03);
    push(-crossLen, 0, crossLen, 0, 0.5);
    push(0, -crossLen, 0, crossLen, 0.5);
    const arr = new Float32Array(verts);
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW);
    return { buffer, count: arr.length / 4 };
  }

  function buildWireBuffer(gl, mesh) {
    const verts = mesh.vertices;
    const tris = mesh.triangles;
    const arr = new Float32Array(tris.length * 6 * 4);
    let p = 0;
    const alpha = 0.62;
    for (let t = 0; t < tris.length; t++) {
      const a = tris[t][0], b = tris[t][1], c = tris[t][2];
      const pairs = [[a, b], [b, c], [c, a]];
      for (let e = 0; e < 3; e++) {
        const va = verts[pairs[e][0]];
        const vb = verts[pairs[e][1]];
        arr[p++] = va[0]; arr[p++] = va[2]; arr[p++] = -va[1]; arr[p++] = alpha;
        arr[p++] = vb[0]; arr[p++] = vb[2]; arr[p++] = -vb[1]; arr[p++] = alpha;
      }
    }
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, arr, gl.STATIC_DRAW);
    return { buffer, count: tris.length * 6 };
  }

  function setModel(mesh, kind) {
    if (kind === "relief") {
      viewer.color.base = [0.86, 0.72, 0.5];
      viewer.color.accent = [0.58, 0.82, 1.0];
    } else {
      viewer.color.base = [0.48, 0.87, 0.71];
      viewer.color.accent = [1.0, 0.82, 0.56];
    }
    if (!viewer.ok) {
      // Without WebGL the numeric inspector still works; just leave the
      // explanatory empty state visible.
      return;
    }
    const gl = viewer.gl;
    const src = mesh.vertices;
    const normals = mesh.normals;
    const tris = mesh.triangles;
    const n = src.length;
    if (!n || !tris.length) return;

    const positions = new Float32Array(n * 3);
    const norms = new Float32Array(n * 3);
    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    for (let i = 0; i < n; i++) {
      const v = src[i];
      const x = v[0], y = v[2], z = -v[1];
      positions[i * 3] = x; positions[i * 3 + 1] = y; positions[i * 3 + 2] = z;
      if (x < minX) minX = x; if (x > maxX) maxX = x;
      if (y < minY) minY = y; if (y > maxY) maxY = y;
      if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
      const nn = normals[i] || [0, 1, 0];
      const nx = nn[0], ny = nn[2], nz = -nn[1];
      const len = Math.hypot(nx, ny, nz) || 1;
      norms[i * 3] = nx / len; norms[i * 3 + 1] = ny / len; norms[i * 3 + 2] = nz / len;
    }

    let indexArray, indexType;
    const indexCount = tris.length * 3;
    if (n <= 65535) {
      indexArray = new Uint16Array(indexCount);
      indexType = gl.UNSIGNED_SHORT;
    } else if (gl.getExtension("OES_element_index_uint")) {
      indexArray = new Uint32Array(indexCount);
      indexType = gl.UNSIGNED_INT;
    } else {
      toast("网格顶点超过 65535，当前 WebGL 环境不支持 32 位索引，无法预览。", "error");
      return;
    }
    let k = 0;
    for (let t = 0; t < tris.length; t++) {
      indexArray[k++] = tris[t][0]; indexArray[k++] = tris[t][1]; indexArray[k++] = tris[t][2];
    }

    if (viewer.fill) {
      gl.deleteBuffer(viewer.fill.pos);
      gl.deleteBuffer(viewer.fill.normal);
      gl.deleteBuffer(viewer.fill.idx);
    }
    if (viewer.wire) { gl.deleteBuffer(viewer.wire.buffer); viewer.wire = null; }
    if (viewer.grid) { gl.deleteBuffer(viewer.grid.buffer); viewer.grid = null; }

    const posBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
    gl.bufferData(gl.ARRAY_BUFFER, positions, gl.STATIC_DRAW);
    const normalBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, normalBuf);
    gl.bufferData(gl.ARRAY_BUFFER, norms, gl.STATIC_DRAW);
    const idxBuf = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, idxBuf);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indexArray, gl.STATIC_DRAW);

    viewer.fill = { pos: posBuf, normal: normalBuf, idx: idxBuf, count: indexCount, indexType };
    viewer.meshRef = mesh;
    viewer.meshInfo = {
      center: [(minX + maxX) / 2, (minY + maxY) / 2, (minZ + maxZ) / 2],
      radius: 0.5 * Math.hypot(maxX - minX, maxY - minY, maxZ - minZ),
      hx: (maxX - minX) / 2,
      hz: (maxZ - minZ) / 2,
      minY,
    };
    const radius = Math.max(viewer.meshInfo.radius, 1);
    viewer.grid = buildGridBuffer(gl, viewer.meshInfo.hx, viewer.meshInfo.hz, minY - Math.max(0.4, radius * 0.004), radius);
    viewer.hasMesh = true;
    resetCamera();
    $("vp-empty").hidden = true;
  }

  function drawLines(viewProj, obj, color) {
    const gl = viewer.gl;
    const prog = viewer.progLine;
    gl.useProgram(prog);
    gl.uniformMatrix4fv(gl.getUniformLocation(prog, "uViewProj"), false, viewProj);
    gl.uniform4fv(gl.getUniformLocation(prog, "uColor"), new Float32Array(color));
    gl.bindBuffer(gl.ARRAY_BUFFER, obj.buffer);
    const aPos = gl.getAttribLocation(prog, "aPosition");
    const aAlpha = gl.getAttribLocation(prog, "aAlpha");
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 16, 0);
    if (aAlpha >= 0) {
      gl.enableVertexAttribArray(aAlpha);
      gl.vertexAttribPointer(aAlpha, 1, gl.FLOAT, false, 16, 12);
    }
    gl.depthMask(false);
    gl.drawArrays(gl.LINES, 0, obj.count);
    gl.depthMask(true);
    gl.disableVertexAttribArray(aPos);
    if (aAlpha >= 0) gl.disableVertexAttribArray(aAlpha);
  }

  function drawGizmo() {
    const ctx = viewer.gctx;
    if (!ctx) return;
    const c = viewer.gizmo;
    const W = c.width, H = c.height;
    ctx.clearRect(0, 0, W, H);
    const basis = viewer.basis;
    if (!basis) return;
    const cx = W / 2, cy = H / 2, len = 38;
    const axes = [
      { v: [1, 0, 0], color: "#ff927e", label: "X" },
      { v: [0, 1, 0], color: "#8bf3cc", label: "Y" },
      { v: [0, 0, 1], color: "#7fb8ff", label: "Z" },
    ];
    const fwd = norm3([basis.target[0] - basis.eye[0], basis.target[1] - basis.eye[1], basis.target[2] - basis.eye[2]]);
    axes.sort((a, b) => dot(a.v, fwd) - dot(b.v, fwd));
    ctx.lineCap = "round";
    for (const axis of axes) {
      const sx = dot(axis.v, basis.right);
      const sy = dot(axis.v, basis.up);
      const ex = cx + sx * len, ey = cy - sy * len;
      ctx.strokeStyle = axis.color;
      ctx.globalAlpha = 0.55 + 0.45 * Math.max(0, dot(axis.v, fwd) + 1) / 2;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(ex, ey);
      ctx.stroke();
      ctx.globalAlpha = 1;
      ctx.fillStyle = axis.color;
      ctx.font = "600 15px Consolas, monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(axis.label, clamp(cx + sx * (len + 12), 9, W - 9), clamp(cy - sy * (len + 12), 9, H - 9));
    }
    ctx.fillStyle = "rgba(233,243,238,.9)";
    ctx.beginPath();
    ctx.arc(cx, cy, 2.2, 0, TAU);
    ctx.fill();
  }

  function draw() {
    const gl = viewer.gl;
    if (!gl || !viewer.ok) { drawGizmo(); return; }
    const canvas = viewer.canvas;
    const w = canvas.width, h = canvas.height;
    if (!w || !h) return;
    const aspect = w / h;
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

    const info = viewer.meshInfo;
    if (!info || !viewer.hasMesh) {
      viewer.basis = null;
      gl.disable(gl.BLEND);
      drawGizmo();
      return;
    }
    const radius = Math.max(info.radius, 1);
    const dist = fitDistance(radius, aspect) * viewer.zoom;
    const ce = Math.cos(viewer.el), se = Math.sin(viewer.el);
    const ca = Math.cos(viewer.az), sa = Math.sin(viewer.az);
    const dir = [ce * sa, se, ce * ca];
    const target = [info.center[0] + viewer.pan[0], info.center[1] + viewer.pan[1], info.center[2] + viewer.pan[2]];
    const eye = [target[0] + dir[0] * dist, target[1] + dir[1] * dist, target[2] + dir[2] * dist];
    const cam = lookAt(eye, target, [0, 1, 0]);
    const proj = perspective(FOV, aspect, Math.max(dist * 0.02, 0.2), dist + radius * 10 + 200);
    const viewProj = mat4Mul(proj, cam.mat);
    viewer.basis = { eye, target, right: cam.right, up: cam.up };

    if (viewer.grid) drawLines(viewProj, viewer.grid, [0.5, 0.92, 0.8, 0.82]);

    if (viewer.fill) {
      const prog = viewer.progMesh;
      gl.useProgram(prog);
      gl.uniformMatrix4fv(gl.getUniformLocation(prog, "uViewProj"), false, viewProj);
      gl.uniform3fv(gl.getUniformLocation(prog, "uEye"), new Float32Array(eye));
      gl.uniform3fv(gl.getUniformLocation(prog, "uBase"), new Float32Array(viewer.color.base));
      gl.uniform3fv(gl.getUniformLocation(prog, "uAccent"), new Float32Array(viewer.color.accent));
      const aPos = gl.getAttribLocation(prog, "aPosition");
      const aNor = gl.getAttribLocation(prog, "aNormal");
      gl.bindBuffer(gl.ARRAY_BUFFER, viewer.fill.pos);
      gl.enableVertexAttribArray(aPos);
      gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 12, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, viewer.fill.normal);
      gl.enableVertexAttribArray(aNor);
      gl.vertexAttribPointer(aNor, 3, gl.FLOAT, false, 12, 0);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, viewer.fill.idx);
      gl.enable(gl.CULL_FACE);
      gl.cullFace(gl.BACK);
      gl.enable(gl.POLYGON_OFFSET_FILL);
      gl.polygonOffset(1.0, 1.0);
      gl.drawElements(gl.TRIANGLES, viewer.fill.count, viewer.fill.indexType, 0);
      gl.disable(gl.POLYGON_OFFSET_FILL);
      gl.disable(gl.CULL_FACE);
      gl.disableVertexAttribArray(aPos);
      gl.disableVertexAttribArray(aNor);
    }

    if (viewer.wireframe) {
      if (!viewer.wire && viewer.meshRef) viewer.wire = buildWireBuffer(gl, viewer.meshRef);
      if (viewer.wire) drawLines(viewProj, viewer.wire, [0.015, 0.07, 0.06, 0.62]);
    }

    gl.disable(gl.BLEND);
    drawGizmo();
  }

  function frame(now) {
    const dt = viewer.lastT ? Math.min(0.05, Math.max(0, (now - viewer.lastT) / 1000)) : 0;
    viewer.lastT = now;
    if (viewer.ok && viewer.hasMesh && viewer.autoRotate && !viewer.dragging) viewer.az += 0.22 * dt;
    draw();
    window.requestAnimationFrame(frame);
  }

  // ------------------------------------------------------------ tab / init

  function setTab(name) {
    const isText = name === "text";
    $("tab-btn-text").classList.toggle("is-active", isText);
    $("tab-btn-text").setAttribute("aria-selected", isText ? "true" : "false");
    $("tab-btn-text").tabIndex = isText ? 0 : -1;
    $("tab-btn-image").classList.toggle("is-active", !isText);
    $("tab-btn-image").setAttribute("aria-selected", isText ? "false" : "true");
    $("tab-btn-image").tabIndex = isText ? -1 : 0;
    $("tab-text").hidden = !isText;
    $("tab-image").hidden = isText;
    if (!isText && !state.image && state.catalog && !state.busy) loadDemoImage(false);
  }

  function bindStaticEvents() {
    $("tab-btn-text").addEventListener("click", () => setTab("text"));
    $("tab-btn-image").addEventListener("click", () => setTab("image"));
    document.querySelector(".tabs").addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      const next = event.key === "ArrowRight" ? "image" : "text";
      setTab(next);
      $(next === "image" ? "tab-btn-image" : "tab-btn-text").focus();
    });

    $("prompt").addEventListener("input", () => {
      updatePromptCount();
      clearExampleHighlight();
      hideError("text");
    });
    $("prompt").addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
        event.preventDefault();
        runText();
      }
    });
    $("seed").addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); runText(); }
    });
    $("btn-seed").addEventListener("click", () => {
      const seed = Math.floor(Math.random() * 2147483648);
      $("seed").value = String(seed);
    });
    $("btn-reset-params").addEventListener("click", resetParams);
    $("btn-generate-text").addEventListener("click", runText);
    $("btn-generate-image").addEventListener("click", runRelief);

    // image upload
    const zone = $("dropzone");
    const fileInput = $("file-input");
    zone.addEventListener("click", () => fileInput.click());
    zone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); fileInput.click(); }
    });
    fileInput.addEventListener("change", () => {
      if (fileInput.files && fileInput.files[0]) handleImageFile(fileInput.files[0]);
      fileInput.value = "";
    });
    ["dragenter", "dragover"].forEach((type) => {
      zone.addEventListener(type, (event) => { event.preventDefault(); zone.classList.add("is-drag"); });
    });
    zone.addEventListener("dragleave", (event) => {
      if (event.relatedTarget && zone.contains(event.relatedTarget)) return;
      zone.classList.remove("is-drag");
    });
    zone.addEventListener("drop", (event) => {
      event.preventDefault();
      zone.classList.remove("is-drag");
      const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
      if (file) handleImageFile(file);
    });
    $("btn-demo-image").addEventListener("click", () => {
      if (state.busy) return;
      loadDemoImage(true);
    });

    // exports
    exportButtons = Array.from(document.querySelectorAll(".export-btn"));
    for (const btn of exportButtons) {
      btn.addEventListener("click", () => exportMesh(btn.dataset.format, btn));
    }

    // viewer controls
    $("btn-autorotate").addEventListener("click", () => {
      viewer.autoRotate = !viewer.autoRotate;
      syncViewerButtons();
    });
    $("btn-wireframe").addEventListener("click", () => {
      viewer.wireframe = !viewer.wireframe;
      syncViewerButtons();
    });
    $("btn-reset-view").addEventListener("click", () => {
      resetCamera();
      if (viewer.meshRef) viewer.pan = [0, 0, 0];
    });
  }

  async function init() {
    initViewer();
    bindStaticEvents();
    updatePromptCount();
    try {
      const [catalog, health] = await Promise.all([apiGet("/api/catalog"), apiGet("/api/health")]);
      state.catalog = catalog;
      state.health = health;
      setEngine(true, health.pillow ? "本地引擎就绪 · 图片模式可用" : "本地引擎就绪 · 仅文本模式");
      populateCatalog(catalog, health);

      const firstExample = catalog.examples[0];
      const firstFamily = catalog.families[0];
      $("prompt").value = firstExample ? firstExample.prompt : "";
      $("seed").value = String(firstExample ? firstExample.seed : 0);
      updatePromptCount();
      selectFamily("auto", { applyDefaults: false });
      applyTextValues(firstFamily ? firstFamily.defaults : AUTO_DEFAULTS, true);
      markDetected(null);

      await runText();
    } catch (err) {
      setEngine(false, "本地引擎离线");
      showError("text", `无法加载 MeshMint：${err.message}`);
      $("empty-title").textContent = "无法连接本地服务";
      $("empty-sub").textContent = "请确认是在 MeshMint 启动的页面中打开，并检查终端是否有报错。";
      toast(err.message, "error");
    }
  }

  init();
})();
