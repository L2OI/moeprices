(() => {
  const $ = (id) => document.getElementById(id);
  const { vendorSvg, uiSvg } = window.MP_ICONS;

  const VENDORS = {
    deepseek: { name: "DeepSeek", order: 1 },
    qwen: { name: "Qwen 通义千问", short: "Qwen", order: 2 },
    zhipu: { name: "智谱 GLM", short: "智谱 GLM", order: 3 },
    kimi: { name: "Kimi 月之暗面", short: "Kimi", order: 4 },
    minimax: { name: "MiniMax", short: "MiniMax", order: 5 },
    tencent: { name: "腾讯混元", short: "腾讯混元", order: 6 },
    seedream: { name: "Seedream 豆包", short: "Seedream", order: 7 },
    mimo: { name: "小米 MiMo", short: "MiMo", order: 8 },
    openai: { name: "OpenAI", short: "OpenAI", order: 9 },
    claude: { name: "Anthropic Claude", short: "Claude", order: 10 },
    gemini: { name: "Google Gemini", short: "Gemini", order: 11 },
    grok: { name: "xAI Grok", short: "Grok", order: 12 },
  };

  const UNITS = {
    million_tokens: "百万 Token",
    image: "按张",
    request: "按次",
  };

  const DIM_LABELS = {
    input: "未缓存输入",
    output: "输出",
    cache_read: "缓存命中 (读)",
    cache_write: "缓存写入",
    cache_write_5m: "5 分钟缓存写入",
    cache_write_30m: "30 分钟缓存写入",
    cache_write_12h: "12 小时缓存写入",
    cache_write_1h: "1 小时缓存写入",
    image: "输出图片 (每张)",
    image_input: "图片输入",
    image_output: "图片输出",
    image_cache_read: "图片缓存读取",
    audio_input: "音频输入",
    audio_output: "音频输出",
    request: "单次请求",
  };

  const WEEKDAY_NAMES = {
    1: "周一",
    2: "周二",
    3: "周三",
    4: "周四",
    5: "周五",
    6: "周六",
    7: "周日",
  };

  const state = {
    revision: "",
    providers: [],
    models: [],
    filtered: [],
    currency: "",
    scale: "M", // 'M' (/ 1M) or 'K' (/ 1K)
    vendorKey: "",
    unit: "",
    traits: new Set(), // 'tiered' | 'variant' | 'cached'
    query: "",
    sort: "default",
    page: 1,
    pageSize: 50,
    selectedUid: "",
    detailTab: "pricing",
    // Estimator interactive state
    estInputK: 100,
    estOutputK: 20,
    estCachePct: 40,
    estCount: 4,
    estUseVariant: false,
    estUsePeak: false,
  };

  /* ================================================================
     UTILITIES & FORMATTING
     ================================================================ */
  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function symOf(currency) {
    return currency === "CNY" ? "¥" : "$";
  }

  function scaleDecimalString(decStr, scale, unit) {
    if (decStr == null) return null;
    if (unit !== "million_tokens" || scale === "M") return String(decStr);
    const num = Number(decStr);
    if (!Number.isFinite(num)) return String(decStr);
    if (num === 0) return "0";
    const scaled = num / 1000;
    return scaled
      .toFixed(8)
      .replace(/(\.\d*?[1-9])0+$/, "$1")
      .replace(/\.0+$/, "");
  }

  function formatRate(m, rawVal, forceNativeUnit = false) {
    if (rawVal == null) return "—";
    const s = forceNativeUnit
      ? String(rawVal)
      : scaleDecimalString(rawVal, state.scale, m.unit);
    return symOf(m.currency) + s;
  }

  function formatMoneyFloat(currency, val) {
    if (!Number.isFinite(val)) return "—";
    const sym = symOf(currency);
    if (val === 0) return `${sym}0.0000`;
    if (val < 0.001) return `${sym}${val.toFixed(6)}`;
    if (val < 0.1) return `${sym}${val.toFixed(4)}`;
    return `${sym}${val.toFixed(3)}`;
  }

  function formatTokenBound(n) {
    if (typeof n !== "number" || !Number.isFinite(n)) return String(n);
    if (n >= 1_000_000 && n % 100_000 === 0) {
      const m = n / 1_000_000;
      return `${Number.isInteger(m) ? m : m.toFixed(1)}M`;
    }
    if (n >= 1000 && n % 1000 === 0) {
      return `${n / 1000}K`;
    }
    if (n === 32768) return "32K (32,768)";
    if (n === 65536) return "64K (65,536)";
    if (n === 131072) return "128K (131,072)";
    return n.toLocaleString("en-US");
  }

  function describeWhen(when) {
    if (!when || typeof when !== "object") return "特定条件";
    if (when.context) {
      const c = when.context;
      const parts = [];
      if (c.gt != null) parts.push(`> ${formatTokenBound(c.gt)}`);
      if (c.gte != null) parts.push(`≥ ${formatTokenBound(c.gte)}`);
      if (c.lt != null) parts.push(`< ${formatTokenBound(c.lt)}`);
      if (c.lte != null) parts.push(`≤ ${formatTokenBound(c.lte)}`);
      return `上下文长度 ${parts.join(" 且 ")}`;
    }
    if (when.timezone && Array.isArray(when.weekdays) && Array.isArray(when.windows)) {
      const days = [...when.weekdays].sort((a, b) => a - b);
      const dayLabel =
        days.join(",") === "1,2,3,4,5"
          ? "工作日 (周一至周五)"
          : days.map((d) => WEEKDAY_NAMES[d] || d).join("、");
      const wins = when.windows.map(([a, b]) => `${a}–${b}`).join(", ");
      const tzLabel = when.timezone === "Asia/Shanghai" ? "北京时间" : when.timezone;
      return `${tzLabel} ${dayLabel} ${wins}`;
    }
    if (when.resolution) {
      return `输出分辨率 = ${when.resolution}`;
    }
    if (when.service_tier) {
      return `服务档位 = ${when.service_tier}`;
    }
    return JSON.stringify(when);
  }

  function describeVariant(variant) {
    if (!Array.isArray(variant) || variant.length < 3) return null;
    const [key, value, other] = variant;
    let title = `参数 ${key} = ${JSON.stringify(value)}`;
    let shortTag = "参数变体";
    if (key === "enable_thinking" && value === true) {
      title = "开启思考模式 · param(\"enable_thinking\") == true";
      shortTag = "思考变体";
    } else if (key === "prompt_cache_options.ttl" && value === "12h") {
      title = "12 小时延长缓存 · prompt_cache_options.ttl == \"12h\"";
      shortTag = "12h 缓存";
    }
    return { key, value, other, title, shortTag };
  }

  function highlightExpr(expr) {
    if (!expr) return "";
    const escaped = escapeHtml(expr);
    return escaped
      .replace(/(&quot;[^&]*?&quot;)/g, '<span class="tk-str">$1</span>')
      .replace(
        /\b(tier|fixed|param|weekday|hour|minute)\b/g,
        '<span class="tk-fn">$1</span>',
      )
      .replace(
        /\b(p|c|cr|cc12h|cc1h|cc|img_o|img_cr|img|ai|ao|len|image_count)\b/g,
        '<span class="tk-kw">$1</span>',
      )
      .replace(/\b(\d+(?:\.\d+)?)\b/g, '<span class="tk-num">$1</span>');
  }

  /* ================================================================
     TOAST & CLIPBOARD
     ================================================================ */
  let toastTimer = 0;
  function showToast(msg) {
    const t = $("toast");
    t.innerHTML = `${uiSvg("check", 15)}<span>${escapeHtml(msg)}</span>`;
    t.dataset.open = "true";
    clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      t.dataset.open = "false";
    }, 2000);
  }

  async function copyText(value, label = "内容") {
    try {
      await navigator.clipboard.writeText(value);
      showToast(`已复制${label}`);
      return true;
    } catch {
      window.prompt(`复制${label}`, value);
      return false;
    }
  }

  /* ================================================================
     THEME ENGINE & HEADER ICONS
     ================================================================ */
  function syncThemeButton() {
    const isDark = document.documentElement.classList.contains("dark");
    const btn = $("theme-toggle");
    btn.innerHTML = uiSvg(isDark ? "sun" : "moon", 15);
    btn.title = isDark ? "切换为浅色模式" : "切换为深色模式";
  }

  $("theme-toggle").addEventListener("click", () => {
    const nextDark = !document.documentElement.classList.contains("dark");
    document.documentElement.classList.toggle("dark", nextDark);
    try {
      localStorage.setItem("moeprices-theme", nextDark ? "dark" : "light");
    } catch {}
    syncThemeButton();
  });

  function hydrateStaticIcons() {
    syncThemeButton();
    $("github-link").innerHTML = uiSvg("github", 15);
    $("search-ico").innerHTML = uiSvg("search", 14);
    $("insp-empty-ico").innerHTML = uiSvg("box", 18);
    $("sub-modal-ico").innerHTML = uiSvg("database", 16);
    for (const node of document.querySelectorAll("[data-ui-ico]")) {
      node.innerHTML = uiSvg(node.dataset.uiIco, 13);
    }
  }

  /* ================================================================
     SPACEX HORIZON ORBITAL TRANSIT & PROXIMITY CURSOR LIGHTING
     ================================================================ */
  function initHorizonAtmosphere() {
    const reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;

    const dayRim = $("hz-day-rim");
    const dayRimPath = $("hz-day-rim-path");
    const nightSky = $("hz-night-sky");
    const nightCorona = $("hz-night-corona");
    const nightRim = $("hz-night-rim");
    const nightSkyRect = $("hz-night-sky-rect");
    const nightCoronaPath = $("hz-night-corona-path");
    const nightRimPath = $("hz-night-rim-path");

    const CYCLE_MS = 38000;
    const EPOCH = Date.now() - CYCLE_MS * 0.28;

    function setCenter(el, x, y) {
      if (!el) return;
      el.setAttribute("cx", x);
      el.setAttribute("cy", y);
    }

    function applyOrbitFrame(phase) {
      const t = -0.08 + phase * 1.16;
      const omt = 1 - t;
      const bx = omt * omt * -40 + 2 * omt * t * 700 + t * t * 1440;
      const by = omt * omt * 176 + 2 * omt * t * 28 + t * t * 176;
      const xStr = bx.toFixed(1);
      const yStr = by.toFixed(1);
      const skyY = (by - 16).toFixed(1);

      setCenter(dayRim, xStr, yStr);
      setCenter(nightSky, xStr, skyY);
      setCenter(nightCorona, xStr, yStr);
      setCenter(nightRim, xStr, yStr);

      const limbFade = Math.pow(Math.max(0, Math.sin(Math.PI * phase)), 0.85);
      const op = (0.94 * limbFade).toFixed(3);
      if (dayRimPath) dayRimPath.style.opacity = op;
      if (nightSkyRect) nightSkyRect.style.opacity = op;
      if (nightCoronaPath) nightCoronaPath.style.opacity = op;
      if (nightRimPath) nightRimPath.style.opacity = op;
    }

    if (reducedMotion) {
      applyOrbitFrame(0.5);
    } else {
      const tick = () => {
        if (!document.hidden) {
          const phase = ((Date.now() - EPOCH) % CYCLE_MS) / CYCLE_MS;
          applyOrbitFrame(phase);
        }
        window.requestAnimationFrame(tick);
      };
      window.requestAnimationFrame(tick);
    }

    // Zero-cascade proximity cursor lighting
    const isFinePointer = window.matchMedia(
      "(hover: hover) and (pointer: fine)",
    ).matches;
    if (!isFinePointer || reducedMotion) return;

    const shell = $("shell");
    const dotsEl = $("hz-dots");
    if (!shell || !dotsEl) return;
    const SELECTOR = ".arch-l1-card, .arch-kpi-grid, .arch-kpi-cell";
    const MARGIN = 360;

    let pendingX = -9999;
    let pendingY = -9999;
    let active = false;
    let rafId = 0;
    let dirty = true;
    let cached = [];
    const lit = new Set();

    const mo = new MutationObserver(() => {
      dirty = true;
    });
    mo.observe(shell, { childList: true, subtree: true });

    function clearEl(el) {
      el.style.setProperty("--fx-active", "0");
      el.style.setProperty("--px", "-999px");
      el.style.setProperty("--py", "-999px");
      if (el.dataset.fxHover === "true") el.dataset.fxHover = "false";
    }

    function flush() {
      rafId = 0;
      if (!active) {
        dotsEl.style.setProperty("--dots-active", "0");
        for (const el of lit) clearEl(el);
        lit.clear();
        return;
      }

      const dr = dotsEl.getBoundingClientRect();
      dotsEl.style.setProperty("--stage-x", `${(pendingX - dr.left).toFixed(1)}px`);
      dotsEl.style.setProperty("--stage-y", `${(pendingY - dr.top).toFixed(1)}px`);
      dotsEl.style.setProperty("--dots-active", "1");

      if (dirty) {
        cached = [...shell.querySelectorAll(SELECTOR)];
        dirty = false;
      }

      const nextLit = new Set();
      for (const el of cached) {
        if (!el.isConnected) continue;
        const r = el.getBoundingClientRect();
        if (r.width <= 0 || r.height <= 0) continue;
        if (
          pendingX < r.left - MARGIN ||
          pendingX > r.right + MARGIN ||
          pendingY < r.top - MARGIN ||
          pendingY > r.bottom + MARGIN
        ) {
          continue;
        }
        const px = pendingX - r.left;
        const py = pendingY - r.top;
        el.style.setProperty("--px", `${px.toFixed(1)}px`);
        el.style.setProperty("--py", `${py.toFixed(1)}px`);
        el.style.setProperty("--fx-active", "1");
        el.dataset.fxHover =
          px >= 0 && px <= r.width && py >= 0 && py <= r.height ? "true" : "false";
        nextLit.add(el);
      }

      for (const prev of lit) {
        if (!nextLit.has(prev)) clearEl(prev);
      }
      lit.clear();
      for (const el of nextLit) lit.add(el);
    }

    function schedule() {
      if (!rafId) rafId = window.requestAnimationFrame(flush);
    }

    shell.addEventListener(
      "pointermove",
      (e) => {
        if (e.pointerType !== "mouse" && e.pointerType !== "pen") return;
        pendingX = e.clientX;
        pendingY = e.clientY;
        active = true;
        schedule();
      },
      { passive: true },
    );

    shell.addEventListener(
      "pointerleave",
      () => {
        active = false;
        schedule();
      },
      { passive: true },
    );

    window.addEventListener(
      "scroll",
      () => {
        if (active) schedule();
      },
      { capture: true, passive: true },
    );
  }

  /* ================================================================
     COST ESTIMATOR EVALUATION
     ================================================================ */
  function matchContextBounds(bounds, totalTokens) {
    if (!bounds) return false;
    if (bounds.gt != null && !(totalTokens > bounds.gt)) return false;
    if (bounds.gte != null && !(totalTokens >= bounds.gte)) return false;
    if (bounds.lt != null && !(totalTokens < bounds.lt)) return false;
    if (bounds.lte != null && !(totalTokens <= bounds.lte)) return false;
    return true;
  }

  function imageOptions(m){
    const ref=m.image_pricing;
    if(!ref)return [];
    return (ref.size?['low','medium','high','xhigh','max']:['0.5K','1K','2K','4K','8K']).filter(k=>ref.prices[k]!=null);
  }
  function imageTable(m){
    const ref=m.image_pricing;
    if(!ref)return '';
    return `<section class="arch-l1-card detail-kv-card" style="padding:12px;margin-bottom:12px"><div class="insp-sec-title">${ref.size?'官方估算 · '+escapeHtml(ref.size):'官方等效价'} · USD / 张</div>${imageOptions(m).map(k=>`<div class="detail-kv-row"><span>${k}</span><b class="arch-mono">$${escapeHtml(ref.prices[k])}</b></div>`).join('')}<small>仅图片输出，不含输入、文本输出与预览图。订阅按原生 Token 计费。</small></section>`;
  }
  function evaluateTariff(m) {
    if(m.image_pricing){const prices=m.image_pricing.prices;const k=Object.hasOwn(prices,state.imageSpec)?state.imageSpec:(m.image_pricing.size?'medium':'1K');return {mode:'count',unitLabel:'生成张数',matchedLabel:k+' / 仅输出',hasCache:false,total:Number(prices[k])*state.estCount,saved:0}}
    const vInfo = m.variantInfo;
    const useVar = Boolean(vInfo && state.estUseVariant);
    const activeSpec = useVar ? vInfo.other : m;
    const unit = activeSpec.unit || m.unit;

    if (unit === "image" || unit === "request") {
      const key = unit;
      const unitPrice = Number(activeSpec.base[key] ?? 0);
      const total = unitPrice * state.estCount;
      return {
        mode: "count",
        unitLabel: unit === "image" ? "生成张数" : "调用次数",
        matchedLabel: "固定单价计费",
        hasCache: false,
        total,
        saved: 0,
      };
    }

    const totalInput = state.estInputK * 1000;
    const outputTokens = state.estOutputK * 1000;

    let effectiveRates = { ...activeSpec.base };
    let matchedRuleLabel = useVar ? vInfo.shortTag : "标准基准档";

    for (const r of activeSpec.rules || []) {
      const w = r.when || {};
      if (w.context && matchContextBounds(w.context, totalInput)) {
        effectiveRates = { ...effectiveRates, ...r.replace };
        matchedRuleLabel = describeWhen(w);
        break;
      }
      if (w.timezone && state.estUsePeak) {
        effectiveRates = { ...effectiveRates, ...r.replace };
        matchedRuleLabel = "工作日高峰时段";
        break;
      }
    }

    const inRate = Number(effectiveRates.input ?? 0);
    const outRate = Number(effectiveRates.output ?? 0);
    const hasCache = effectiveRates.cache_read != null;
    const cacheRate = hasCache ? Number(effectiveRates.cache_read) : inRate;

    const cachedTokens = hasCache
      ? Math.round((totalInput * state.estCachePct) / 100)
      : 0;
    const uncachedTokens = totalInput - cachedTokens;

    const actual =
      (uncachedTokens * inRate + cachedTokens * cacheRate + outputTokens * outRate) /
      1_000_000;
    const withoutCache = (totalInput * inRate + outputTokens * outRate) / 1_000_000;
    const saved = Math.max(0, withoutCache - actual);

    return {
      mode: "token",
      matchedLabel: matchedRuleLabel,
      hasCache,
      total: actual,
      saved,
    };
  }

  /* ================================================================
     FILTERING, SORTING & VENDOR PILLS
     ================================================================ */
  function hasActiveFilters() {
    return Boolean(
      state.currency ||
        state.vendorKey ||
        state.unit ||
        state.traits.size > 0 ||
        state.query.trim(),
    );
  }

  function matchesWithoutVendor(m) {
    if (state.currency && m.currency !== state.currency) return false;
    if (state.unit && m.unit !== state.unit) return false;
    if(state.traits.has("generation") && !(m.unit==="image"||m.image_pricing))return false;
    if (state.traits.has("tiered") && !m.hasRules) return false;
    if (state.traits.has("variant") && !m.variantInfo) return false;
    if (state.traits.has("cached") && !m.hasCache) return false;
    if (state.query) {
      const q = state.query.toLowerCase();
      if (!m.searchBlob.includes(q)) return false;
    }
    return true;
  }

  function renderVendorPills() {
    const counts = new Map();
    let totalMatching = 0;
    for (const m of state.models) {
      if (!matchesWithoutVendor(m)) continue;
      totalMatching += 1;
      counts.set(m.vendorKey, (counts.get(m.vendorKey) || 0) + 1);
    }

    const box = $("vendor-pills");
    box.replaceChildren();

    const allBtn = document.createElement("button");
    allBtn.type = "button";
    allBtn.className = "arch-ctrl-btn";
    allBtn.dataset.on = String(state.vendorKey === "");
    allBtn.innerHTML = `<span>全部原厂</span><span class="arch-mono vendor-pill-count">${totalMatching}</span>`;
    allBtn.onclick = () => {
      state.vendorKey = "";
      state.page = 1;
      applyAndRender();
    };
    box.append(allBtn);

    const presentVendors = [];
    for (const p of state.providers) {
      if (!presentVendors.some((v) => v.vendorKey === p.vendorKey)) {
        presentVendors.push(p);
      }
    }
    presentVendors.sort((a, b) => a.order - b.order);

    let visibleVendorCount = 0;
    for (const v of presentVendors) {
      const cnt = counts.get(v.vendorKey) || 0;
      if (cnt > 0) visibleVendorCount += 1;
      const isOn = state.vendorKey === v.vendorKey;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "arch-ctrl-btn";
      btn.dataset.on = String(isOn);
      btn.disabled = cnt === 0 && !isOn;
      btn.innerHTML = `${vendorSvg(v.vendorKey, 13)}<span>${escapeHtml(v.shortName)}</span><span class="arch-mono vendor-pill-count">${cnt}</span>`;
      btn.onclick = () => {
        state.vendorKey = isOn ? "" : v.vendorKey;
        state.page = 1;
        applyAndRender();
      };
      box.append(btn);
    }

    $("vendor-summary-badge").textContent = `${visibleVendorCount} 家可用`;
    $("reset-filters").hidden = !hasActiveFilters();
  }

  function sortModels(list) {
    if (state.sort === "default") return list;
    const copy = [...list];
    const numOrInf = (v, asc) =>
      v == null || !Number.isFinite(v)
        ? asc
          ? Number.POSITIVE_INFINITY
          : Number.NEGATIVE_INFINITY
        : v;

    copy.sort((a, b) => {
      if (state.sort === "name-asc") return a.id.localeCompare(b.id);
      if (state.sort === "input-asc")
        return numOrInf(a.sortIn, true) - numOrInf(b.sortIn, true);
      if (state.sort === "input-desc")
        return numOrInf(b.sortIn, false) - numOrInf(a.sortIn, false);
      if (state.sort === "output-asc")
        return numOrInf(a.sortOut, true) - numOrInf(b.sortOut, true);
      if (state.sort === "output-desc")
        return numOrInf(b.sortOut, false) - numOrInf(a.sortOut, false);
      return 0;
    });
    return copy;
  }

  function updateColumnLabels() {
    const suf = state.scale === "K" ? "/ 1K" : "/ 1M";
    const arrow = (prefix) => {
      if (state.sort === `${prefix}-asc`) return " ↑";
      if (state.sort === `${prefix}-desc`) return " ↓";
      return "";
    };
    $("col-in-label").textContent = `输入 ${suf}${arrow("input")}`;
    $("col-out-label").textContent = `输出 ${suf}${arrow("output")}`;
    $("col-cache-label").textContent = `缓存读 ${suf}`;

    for (const btn of document.querySelectorAll("[data-col-sort]")) {
      const col = btn.dataset.colSort;
      btn.dataset.sorted = String(state.sort.startsWith(col + "-"));
    }
  }

  /* ================================================================
     RENDER LEFT CATALOG ROWS & PAGINATION
     ================================================================ */
  function applyAndRender() {
    renderVendorPills();
    updateColumnLabels();

    const matched = state.models.filter(
      (m) =>
        matchesWithoutVendor(m) &&
        (!state.vendorKey || m.vendorKey === state.vendorKey),
    );
    state.filtered = sortModels(matched);

    // Update scope header
    const scopeParts = [];
    if (state.vendorKey) {
      scopeParts.push(VENDORS[state.vendorKey]?.name || state.vendorKey);
    } else if (state.currency === "CNY") {
      scopeParts.push("国内原厂 (CNY)");
    } else if (state.currency === "USD") {
      scopeParts.push("海外原厂 (USD)");
    } else {
      scopeParts.push("全部原厂目录");
    }
    $("scope-title").textContent = scopeParts.join(" · ");
    $("count").textContent = `共 ${state.filtered.length} 个模型`;

    // Ensure a valid selected model
    let selected = state.filtered.find((m) => m.uid === state.selectedUid);
    if (!selected && state.filtered.length > 0) {
      selected = state.filtered[0];
      state.selectedUid = selected.uid;
      state.estUseVariant = false;
      state.estUsePeak = false;
    }

    // Pagination slice
    const total = state.filtered.length;
    const effectiveSize = state.pageSize > 0 ? state.pageSize : Math.max(1, total);
    const totalPages = Math.max(1, Math.ceil(total / effectiveSize));
    if (state.page > totalPages) state.page = totalPages;
    if (state.page < 1) state.page = 1;

    const startIdx = (state.page - 1) * effectiveSize;
    const slice =
      state.pageSize > 0
        ? state.filtered.slice(startIdx, startIdx + effectiveSize)
        : state.filtered;

    const rowsEl = $("rows");
    rowsEl.replaceChildren();

    if (slice.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.innerHTML = `
        <span class="arch-provider-ico">${uiSvg("box", 18)}</span>
        <h3>当前筛选组合下没有匹配的模型</h3>
        <p>尝试清空搜索关键字、切换原币种标签或重置原厂筛选条件。</p>
      `;
      if (hasActiveFilters()) {
        const resetBtn = document.createElement("button");
        resetBtn.type = "button";
        resetBtn.className = "arch-ctrl-btn";
        resetBtn.textContent = "清除全部筛选";
        resetBtn.onclick = resetAllFilters;
        empty.append(resetBtn);
      }
      rowsEl.append(empty);
    } else {
      const frag = document.createDocumentFragment();
      for (const m of slice) {
        frag.append(buildCatalogRow(m, selected?.uid === m.uid));
      }
      rowsEl.append(frag);
    }

    // Pagination footer (always visible -> 0px height shift)
    if (total > 0) {
      const endNum = Math.min(startIdx + slice.length, total);
      $("page-range").textContent = `${startIdx + 1}–${endNum} / ${total}`;
      $("page-num").textContent = `${state.page} / ${totalPages}`;
      $("page-prev").disabled = state.page <= 1;
      $("page-next").disabled = state.page >= totalPages;
    } else {
      $("page-range").textContent = "0–0 / 0";
      $("page-num").textContent = "0 / 0";
      $("page-prev").disabled = true;
      $("page-next").disabled = true;
    }

    renderInspector(selected || null);
  }

  function buildCatalogRow(m, isSelected) {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "arch-row catalog-cols";
    row.dataset.selected = String(isSelected);

    const badges = [];
    if (m.hasTimeRule) {
      badges.push('<span class="arch-badge" data-tone="warn">峰谷分时</span>');
    } else if (m.hasRules) {
      badges.push(
        `<span class="arch-badge" data-tone="info">${m.rules.length + 1} 档阶梯</span>`,
      );
    }
    if (m.variantInfo) {
      badges.push(
        `<span class="arch-badge" data-tone="info">${escapeHtml(m.variantInfo.shortTag)}</span>`,
      );
    }
    if (m.promotion) {
      badges.push('<span class="arch-badge" data-tone="warn">限时活动</span>');
    }

    const extraDimCount = m.extraDims.length;
    const subItems = [
      `<span>${escapeHtml(UNITS[m.unit] || m.unit)}</span>`,
      `<span>·</span>`,
      `<span class="arch-mono">${escapeHtml(m.currency)}</span>`,
    ];
    if(m.image_pricing){const prices=Object.values(m.image_pricing.prices).map(Number);subItems.splice(0,subItems.length,`<span>图片生成 · $${Math.min(...prices)}/张起</span>`)}
    if (extraDimCount > 0 && !m.image_pricing) {
      subItems.push(`<span>· +${extraDimCount} 项维度</span>`);
    }
    if (m.notes.length > 0) {
      subItems.push(`<span>· 含假设说明</span>`);
    }

    const isToken = m.unit === "million_tokens";
    const inText = isToken ? formatRate(m, m.base.input) : "—";
    const outRaw = m.base.image_output ?? m.base.output ?? m.base.image ?? m.base.request;
    const outText = formatRate(m, outRaw);
    const outSub =
      m.image_pricing ? "图片 Token" : m.unit === "image" ? "/ 张" : m.unit === "request" ? "/ 次" : "";

    const cacheText = m.base.cache_read != null ? formatRate(m, m.base.cache_read) : "—";
    let cacheDiscount = "";
    if (m.cacheSavingsPct != null && m.cacheSavingsPct > 0) {
      cacheDiscount = `<span class="num-sub">省 ${m.cacheSavingsPct}%</span>`;
    }

    row.innerHTML = `
      <span class="edge-bar"></span>
      <div class="row-model-cell">
        <span class="arch-provider-ico row-model-ico">${vendorSvg(m.vendorKey, 15)}</span>
        <div class="row-model-body">
          <div class="row-model-title">
            <span class="row-model-id arch-mono" title="${escapeHtml(m.id)}">${escapeHtml(m.id)}</span>
            ${badges.join("")}
          </div>
          <div class="row-sub">${subItems.join(" ")}</div>
        </div>
      </div>

      <div class="row-vendor-cell col-vendor">
        <span class="row-vendor-name">${escapeHtml(m.shortVendor)}</span>
        <span class="row-vendor-region arch-mono">${escapeHtml(m.region)}</span>
      </div>

      <div class="num-cell arch-mono ${isToken && m.base.input != null ? "" : "muted-val"}">
        ${escapeHtml(inText)}
      </div>

      <div class="num-cell arch-mono ${outRaw != null ? "" : "muted-val"}">
        ${escapeHtml(outText)}
        ${outSub ? `<span class="num-sub">${outSub}</span>` : ""}
      </div>

      <div class="num-cell arch-mono ${m.base.cache_read != null ? "cache-val" : "muted-val"}">
        ${escapeHtml(cacheText)}
        ${cacheDiscount}
      </div>
    `;

    row.addEventListener("click", () => {
      const changed = state.selectedUid !== m.uid;
      state.selectedUid = m.uid;
      if (changed) {
        state.estUseVariant = false;
        state.estUsePeak = false;
      }
      for (const sibling of $("rows").children) {
        if (sibling.classList.contains("arch-row")) {
          sibling.dataset.selected = String(sibling === row);
        }
      }
      renderInspector(m);
      if (window.matchMedia("(max-width: 1060px)").matches) {
        openDetailModal(m, "pricing");
      }
    });

    row.addEventListener("dblclick", () => {
      openDetailModal(m, "pricing");
    });

    return row;
  }

  /* ================================================================
     RENDER RIGHT L2 MODEL SPEC & EXPRESSION INSPECTOR
     ================================================================ */
  function buildTierCardsHtml(m, forceNativeUnit = false) {
    const cards = [];
    const fmt = (val) => formatRate(m, val, forceNativeUnit);
    const rateSummary = (rates) => {
      const parts = [];
      for (const [k, v] of Object.entries(rates)) {
        const shortLabel =
          k === "input"
            ? "输入"
            : k === "output"
              ? "输出"
              : k === "cache_read"
                ? "缓存读"
                : DIM_LABELS[k] || k;
        parts.push(`<span>${escapeHtml(shortLabel)} <b class="arch-mono">${escapeHtml(fmt(v))}</b></span>`);
      }
      return parts.join("");
    };

    for (const r of m.rules) {
      cards.push(`
        <div class="tier-card">
          <div class="tier-when">
            <span>${escapeHtml(describeWhen(r.when))}</span>
            <span class="arch-badge">阶梯覆盖</span>
          </div>
          <div class="tier-rates">${rateSummary(r.replace)}</div>
        </div>
      `);
    }

    if (m.variantInfo) {
      const v = m.variantInfo;
      cards.push(`
        <div class="tier-card" data-kind="variant">
          <div class="tier-when">
            <span>${escapeHtml(v.title)}</span>
            <span class="arch-badge" data-tone="info">${escapeHtml(v.shortTag)}</span>
          </div>
          <div class="tier-rates">${rateSummary(v.other.base || {})}</div>
          ${
            (v.other.rules || []).length > 0
              ? `<div class="pk-note">含 ${v.other.rules.length} 条变体专属阶梯（可在完整详情查看）</div>`
              : ""
          }
        </div>
      `);
    }

    return cards.join("");
  }

  function renderInspector(m) {
    const box = $("inspector");
    if (!m) {
      box.innerHTML = `
        <div class="empty-state">
          <span class="arch-provider-ico">${uiSvg("box", 18)}</span>
          <h3>模型规格与表达式检视器</h3>
          <p>调整筛选条件并选择任意模型，即可检视原厂阶梯条件、费用试算与 NewAPI 计费表达式。</p>
        </div>
      `;
      return;
    }

    const suf = state.scale === "K" ? "/ 1K" : "/ 1M";
    const isToken = m.unit === "million_tokens";
    const primaryOutRaw = m.base.image_output ?? m.base.output ?? m.base.image ?? m.base.request;
    const cacheVal = m.base.cache_read;

    const extraDimsHtml =
      m.extraDims.length > 0
        ? `<div class="extra-dims">
            ${m.extraDims
              .map(
                ([k, v]) => `
              <div class="arch-l0-inset extra-dim-item">
                <span title="${escapeHtml(DIM_LABELS[k] || k)}">${escapeHtml(DIM_LABELS[k] || k)}</span>
                <b class="arch-mono">${escapeHtml(formatRate(m, v))}</b>
              </div>
            `,
              )
              .join("")}
          </div>`
        : "";

    const tierHtml = buildTierCardsHtml(m);
    const tierSectionHtml = tierHtml
      ? `<div style="display:flex;flex-direction:column;gap:7px">
          <div class="insp-sec-head">
            <span class="insp-sec-title">${uiSvg("layers", 13)}<span>价格阶梯与参数变体</span></span>
            <span class="arch-mono" style="color:var(--fg-muted);font-size:11px">${m.currency} ${isToken ? suf : ""}</span>
          </div>
          <div class="tier-list">${tierHtml}</div>
        </div>`
      : "";

    const callouts = [];
    if (m.promotion) {
      callouts.push(
        `<div class="callout-item" data-tone="warn">${escapeHtml(m.promotion)}</div>`,
      );
    }
    for (const note of m.notes) {
      callouts.push(`<div class="callout-item">• ${escapeHtml(note)}</div>`);
    }
    for (const [svc, desc] of Object.entries(m.excluded_services || {})) {
      callouts.push(
        `<div class="callout-item">• 未计入项 (${escapeHtml(svc)})：${escapeHtml(desc)}</div>`,
      );
    }
    const calloutSectionHtml =
      callouts.length > 0
        ? `<div style="display:flex;flex-direction:column;gap:6px">
            <div class="insp-sec-head">
              <span class="insp-sec-title">计费说明与兼容假设</span>
            </div>
            <div class="callout-list">${callouts.join("")}</div>
          </div>`
        : "";

    const hasMidContent = Boolean(extraDimsHtml || tierSectionHtml || calloutSectionHtml);
    const observedShort = m.evidence?.observed_at
      ? new Date(m.evidence.observed_at).toLocaleString("zh-CN", { hour12: false })
      : "已核验";
    const midWindowHtml = hasMidContent
      ? `${extraDimsHtml}${tierSectionHtml}${calloutSectionHtml}`
      : `<div class="arch-l0-inset insp-baseline-box">
          <div class="insp-baseline-title">${uiSvg("layers", 13)}<span>标准单档线性计费</span></div>
          <div class="insp-baseline-desc">
            该模型无上下文分档、无峰谷分时、无附加参数变体，全时段按上方原厂基础档单价直接线性结算。
          </div>
          <div class="insp-baseline-desc arch-mono" style="font-size:11px;opacity:.75">
            观测时间 ${escapeHtml(observedShort)} · SHA ${escapeHtml((m.evidence?.sha256 || "").slice(0, 12))}
          </div>
        </div>`;

    const est = evaluateTariff(m);

    box.innerHTML = `
      <!-- Pinned Top: Model Header -->
      <div class="insp-head">
        <div class="insp-title-group">
          <span class="arch-provider-ico insp-ico">${vendorSvg(m.vendorKey, 18)}</span>
          <div class="insp-title-text">
            <h2 class="insp-model-id arch-mono" title="${escapeHtml(m.id)}">${escapeHtml(m.id)}</h2>
            <div class="insp-meta">
              <span>${escapeHtml(m.vendor)}</span>
              <span>·</span>
              <span class="arch-mono">${escapeHtml(m.region)}</span>
              <span>·</span>
              <span>${escapeHtml(m.currency)} / ${escapeHtml(UNITS[m.unit] || m.unit)}</span>
            </div>
          </div>
        </div>

        <div class="insp-head-actions">
          <button type="button" id="insp-copy-id" class="arch-ctrl-btn insp-mini-btn" title="复制模型 ID">
            ${uiSvg("copy", 12)}<span>ID</span>
          </button>
        </div>
      </div>

      <!-- 3-Column Recessed Primary Price Grid (Constant 68px) -->
      <div class="arch-l0-inset price-kpi-tri">
        <div>
          <div class="pk-label">${isToken ? `输入 ${suf}` : "计费模式"}</div>
          <div class="pk-val arch-mono ${isToken ? "" : "muted"}">
            ${isToken ? escapeHtml(formatRate(m, m.base.input)) : escapeHtml(UNITS[m.unit] || m.unit)}
          </div>
          <div class="pk-note">${isToken ? "标准基准档" : "固定单价"}</div>
        </div>

        <div>
          <div class="pk-label">${m.image_pricing ? `图片输出 ${suf}` : isToken ? `输出 ${suf}` : m.unit === "image" ? "每张图片" : "单次调用"}</div>
          <div class="pk-val arch-mono">${escapeHtml(formatRate(m, primaryOutRaw))}</div>
          <div class="pk-note">${isToken ? "生成输出" : "原厂标价"}</div>
        </div>

        <div>
          <div class="pk-label">缓存读 ${isToken ? suf : ""}</div>
          <div class="pk-val arch-mono ${cacheVal != null ? "good" : "muted"}">
            ${escapeHtml(formatRate(m, cacheVal))}
          </div>
          <div class="pk-note">
            ${
              m.cacheSavingsPct != null && m.cacheSavingsPct > 0
                ? `较输入省 ${m.cacheSavingsPct}%`
                : "未单列折扣"
            }
          </div>
        </div>
      </div>

      <!-- Flexible Scrollable Spec Window (Absorbs Variable Tiers/Notes -> 0px Outer/Bottom Shift) -->
      <div class="insp-mid-scroll">
        ${imageTable(m)}${midWindowHtml}
      </div>

      <!-- Pinned Interactive Cost Estimator (Locked Constant Height) -->
      <div class="insp-section">
        <div class="insp-sec-head">
          <span class="insp-sec-title">${uiSvg("sliders", 13)}<span>${m.image_pricing?"图片输出估算":"单次调用费用试算"}</span></span>
          <div class="est-head-right">${m.image_pricing?`<select class="arch-ctrl-btn" aria-label="图片规格" id="image-spec">${imageOptions(m).map(k=>`<option ${est.matchedLabel.startsWith(k+' /')?'selected':''}>${k}</option>`).join('')}</select>`:''}
            ${
              m.variantInfo
                ? `<button type="button" id="est-var-btn" class="arch-ctrl-btn est-toggle" data-on="${state.estUseVariant}">
                    ${uiSvg("sparkles", 10)}<span>${escapeHtml(m.variantInfo.shortTag)}</span>
                  </button>`
                : ""
            }
            ${
              m.hasTimeRule
                ? `<button type="button" id="est-peak-btn" class="arch-ctrl-btn est-toggle" data-on="${state.estUsePeak}">
                    ${uiSvg("clock", 10)}<span>高峰时段</span>
                  </button>`
                : ""
            }
            <span class="arch-badge arch-mono" id="est-rule-badge" data-tone="${est.saved > 0 ? "good" : "normal"}">
              ${escapeHtml(est.matchedLabel)}
            </span>
          </div>
        </div>

        <div class="est-controls">
          <div class="est-sliders-fixed">
            ${
              est.mode === "token"
                ? `
                  <div class="est-slider-row">
                    <div class="est-slider-head arch-mono">
                      <span>上下文总输入</span>
                      <span id="est-in-val">${state.estInputK}K Tokens</span>
                    </div>
                    <input type="range" id="est-in-range" class="arch-range" min="10" max="1000" step="10" value="${state.estInputK}" />
                  </div>

                  <div class="est-slider-row">
                    <div class="est-slider-head arch-mono">
                      <span>输出长度</span>
                      <span id="est-out-val">${state.estOutputK}K Tokens</span>
                    </div>
                    <input type="range" id="est-out-range" class="arch-range" min="2" max="250" step="2" value="${state.estOutputK}" />
                  </div>

                  <div class="est-slider-row" data-disabled="${!est.hasCache}">
                    <div class="est-slider-head arch-mono">
                      <span>缓存命中占比</span>
                      <span id="est-cache-val">${est.hasCache ? `${state.estCachePct}%` : "不支持"}</span>
                    </div>
                    <input type="range" id="est-cache-range" class="arch-range" min="0" max="90" step="5" value="${est.hasCache ? state.estCachePct : 0}" ${est.hasCache ? "" : "disabled"} />
                  </div>
                `
                : `
                  <div class="est-slider-row">
                    <div class="est-slider-head arch-mono">
                      <span>${escapeHtml(est.unitLabel)}</span>
                      <span id="est-cnt-val">${state.estCount} ${m.image_pricing || m.unit === "image" ? "张" : "次"}</span>
                    </div>
                    <input type="range" id="est-cnt-range" class="arch-range" min="1" max="50" step="1" value="${state.estCount}" />
                  </div>

                  <div class="est-slider-row" data-disabled="true">
                    <div class="est-slider-head arch-mono">
                      <span>上下文总输入</span>
                      <span>固定计费</span>
                    </div>
                    <input type="range" class="arch-range" min="0" max="100" value="0" disabled />
                  </div>

                  <div class="est-slider-row" data-disabled="true">
                    <div class="est-slider-head arch-mono">
                      <span>缓存命中占比</span>
                      <span>固定计费</span>
                    </div>
                    <input type="range" class="arch-range" min="0" max="100" value="0" disabled />
                  </div>
                `
            }
          </div>

          <div class="est-total-bar">
            <span class="est-total-label" id="est-saved-text">
              ${
                est.saved > 0
                  ? `预计总计（缓存已省 <span class="arch-mono" style="color:var(--good)">${escapeHtml(formatMoneyFloat(m.currency, est.saved))}</span>）`
                  : m.image_pricing ? "仅图片输出估价" : "预计单次总费用"
              }
            </span>
            <span class="est-total-val arch-mono" id="est-total-val">
              ${escapeHtml(m.image_pricing ? "$"+Number(est.total.toFixed(8)) : formatMoneyFloat(m.currency, est.total))}
            </span>
          </div>
        </div>
      </div>

      <!-- Pinned NewAPI Billing Expression Preview (Constant 58px Box) -->
      <div class="insp-section">
        <div class="insp-sec-head">
          <span class="insp-sec-title">${uiSvg("code", 13)}<span>NewAPI 计费表达式</span></span>
          <button type="button" id="insp-copy-expr" class="arch-ctrl-btn insp-mini-btn">
            ${uiSvg("copy", 12)}<span>复制表达式</span>
          </button>
        </div>
        <pre class="arch-l0-inset arch-mono expr-box">${highlightExpr(m.expression)}</pre>
      </div>

      <!-- Pinned Footer CTAs -->
      <div class="insp-footer">
        <button type="button" id="insp-open-detail" class="arch-cta-btn">
          <span>完整规格 / JSON</span>
        </button>
        <a
          href="${escapeHtml(m.evidence.url)}"
          target="_blank"
          rel="noopener"
          class="arch-ctrl-btn"
          title="查看官方价格原文"
        >
          <span>原厂文档</span>
          ${uiSvg("arrow-up-right", 13)}
        </a>
      </div>
    `;

    // Wire inspector events
    $("insp-copy-id").onclick = () => copyText(m.id, `模型 ID: ${m.id}`);
    $("insp-copy-expr").onclick = () => copyText(m.expression, `${m.id} 计费表达式`);
    $("insp-open-detail").onclick = () => openDetailModal(m, "pricing");

    const varBtn = $("est-var-btn");
    if (varBtn) {
      varBtn.onclick = () => {
        state.estUseVariant = !state.estUseVariant;
        renderInspector(m);
      };
    }
    const peakBtn = $("est-peak-btn");
    if (peakBtn) {
      peakBtn.onclick = () => {
        state.estUsePeak = !state.estUsePeak;
        renderInspector(m);
      };
    }

    const refreshEstDom = () => {
      const next = evaluateTariff(m);
      $("est-rule-badge").textContent = next.matchedLabel;
      $("est-rule-badge").dataset.tone = next.saved > 0 ? "good" : "normal";
      $("est-total-val").textContent = m.image_pricing ? "$"+Number(next.total.toFixed(8)) : formatMoneyFloat(m.currency, next.total);
      $("est-saved-text").innerHTML =
        next.saved > 0
          ? `预计总计（缓存已省 <span class="arch-mono" style="color:var(--good)">${escapeHtml(formatMoneyFloat(m.currency, next.saved))}</span>）`
          : m.image_pricing ? "仅图片输出估价" : "预计单次总费用";
    };

    if($("image-spec"))$("image-spec").onchange=e=>{state.imageSpec=e.target.value;refreshEstDom()};
    const inRange = $("est-in-range");
    if (inRange) {
      inRange.oninput = () => {
        state.estInputK = Number(inRange.value);
        $("est-in-val").textContent = `${state.estInputK}K Tokens`;
        refreshEstDom();
      };
    }
    const outRange = $("est-out-range");
    if (outRange) {
      outRange.oninput = () => {
        state.estOutputK = Number(outRange.value);
        $("est-out-val").textContent = `${state.estOutputK}K Tokens`;
        refreshEstDom();
      };
    }
    const cacheRange = $("est-cache-range");
    if (cacheRange) {
      cacheRange.oninput = () => {
        state.estCachePct = Number(cacheRange.value);
        $("est-cache-val").textContent = `${state.estCachePct}%`;
        refreshEstDom();
      };
    }
    const cntRange = $("est-cnt-range");
    if (cntRange) {
      cntRange.oninput = () => {
        state.estCount = Number(cntRange.value);
        $("est-cnt-val").textContent = `${state.estCount} ${m.image_pricing || m.unit === "image" ? "张" : "次"}`;
        refreshEstDom();
      };
    }
  }

  /* ================================================================
     MODAL 1: SUBSCRIBE TO NEWAPI UPSTREAM RATIO SYNC
     ================================================================ */
  function openSubscribeModal() {
    const body = $("sub-modal-body");
    const cnyCount = state.models.filter((m) => m.currency === "CNY").length;
    const usdCount = state.models.filter((m) => m.currency === "USD").length;

    const feeds = [
      {
        code: "CNY",
        title: "国内原厂订阅源 · 人民币 (CNY ¥)",
        desc: "覆盖 DeepSeek、Qwen、智谱 GLM、Kimi、MiniMax、腾讯混元、Seedream、MiMo",
        count: cnyCount,
        url: new URL("api/cny.json", location.href).href,
      },
      {
        code: "USD",
        title: "海外原厂订阅源 · 美元 (USD $)",
        desc: "覆盖 OpenAI、Anthropic Claude、Google Gemini、xAI Grok 标准在线档",
        count: usdCount,
        url: new URL("api/usd.json", location.href).href,
      },
    ];

    body.innerHTML = `
      <div class="callout-item">
        在目标 NewAPI 管理后台 <b>上游价格同步</b> 中按原币填入下方完整 Endpoint。订阅响应携带
        <code class="arch-mono">data.billing_expr</code> 与 <code class="arch-mono">data.billing_mode = "tiered_expr"</code>。表达式本身不带币种、不会自动换汇，请勿将 CNY 与 USD 混为同一币种合并。
      </div>

      ${feeds
        .map(
          (f) => `
        <div class="arch-l1-card feed-card">
          <div class="feed-card-top">
            <div class="feed-currency-title">
              <span class="arch-badge arch-mono" data-tone="info">${f.code}</span>
              <span>${escapeHtml(f.title)}</span>
            </div>
            <span class="arch-badge arch-mono">${f.count} 个模型</span>
          </div>
          <div style="font-size:12px;color:var(--fg-muted)">${escapeHtml(f.desc)}</div>
          <div class="arch-l0-inset feed-url-row">
            <code class="arch-mono">${escapeHtml(f.url)}</code>
            <button type="button" class="arch-ctrl-btn insp-mini-btn" data-copy-url="${escapeHtml(f.url)}" data-copy-label="${f.code} 订阅源地址">
              ${uiSvg("copy", 12)}<span>复制地址</span>
            </button>
            <a href="${escapeHtml(f.url)}" target="_blank" rel="noopener" class="arch-ctrl-btn insp-mini-btn">
              <span>预览</span>${uiSvg("arrow-up-right", 12)}
            </a>
          </div>
        </div>
      `,
        )
        .join("")}

      <div class="callout-item" style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
        <span>当前构建版本：<code class="arch-mono">${escapeHtml(state.revision || "—")}</code> · 导入前请核对模型调用名与计费假设。</span>
        <a href="catalog.json" download="moeprices-catalog.json" class="arch-ctrl-btn insp-mini-btn">
          ${uiSvg("download", 12)}<span>下载 catalog.json</span>
        </a>
      </div>
    `;

    for (const btn of body.querySelectorAll("[data-copy-url]")) {
      btn.onclick = () => copyText(btn.dataset.copyUrl, btn.dataset.copyLabel);
    }

    $("sub-modal").showModal();
  }

  /* ================================================================
     MODAL 2: FULL MODEL DETAIL, NEWAPI FRAGMENT & CATALOG JSON
     ================================================================ */
  let modalModel = null;

  function openDetailModal(m, tab = "pricing") {
    modalModel = m;
    state.detailTab = tab;
    $("detail-modal-ico").innerHTML = vendorSvg(m.vendorKey, 18);
    $("detail-modal-title").textContent = m.id;
    $("detail-modal-sub").textContent = `${m.vendor} · ${m.region} · ${m.currency} / ${UNITS[m.unit] || m.unit}`;
    renderDetailModalBody();
    const dlg = $("detail-modal");
    if (!dlg.open) dlg.showModal();
  }

  function renderDetailModalBody() {
    const m = modalModel;
    if (!m) return;
    for (const b of $("detail-tabs").querySelectorAll("button")) {
      b.dataset.active = String(b.dataset.tab === state.detailTab);
    }

    const body = $("detail-modal-body");
    body.scrollTop = 0;

    if (state.detailTab === "pricing") {
      const baseRows = Object.entries(m.base)
        .map(
          ([k, v]) => `
          <div class="detail-kv-row">
            <span>${escapeHtml(DIM_LABELS[k] || k)} <code class="arch-mono" style="font-size:11px;opacity:.65">(${escapeHtml(k)})</code></span>
            <b class="arch-mono">${escapeHtml(formatRate(m, v, true))} / ${escapeHtml(UNITS[m.unit] || m.unit)}</b>
          </div>
        `,
        )
        .join("");

      const observedAt = new Date(m.evidence.observed_at).toLocaleString("zh-CN", {
        hour12: false,
      });

      const tierCards = buildTierCardsHtml(m, true);
      const notes = [
        ...(m.promotion ? [`[限时活动] ${m.promotion}`] : []),
        ...m.notes,
        ...Object.entries(m.excluded_services || {}).map(
          ([k, v]) => `[未计入服务 · ${k}] ${v}`,
        ),
      ];

      body.innerHTML = `
        <div class="detail-grid-2">
          <div class="arch-l1-card detail-kv-card">
            <div class="insp-sec-title">原厂基础档单价 (原币原生单位)</div>
            ${imageTable(m)}<div>${baseRows}</div>
          </div>

          <div class="arch-l1-card detail-kv-card">
            <div class="insp-sec-title">溯源证据与快照</div>
            <div class="detail-kv-row">
              <span>来源标识</span>
              <b class="arch-mono">${escapeHtml(m.source)}</b>
            </div>
            <div class="detail-kv-row">
              <span>销售地域 / 币种</span>
              <b class="arch-mono">${escapeHtml(m.region)} · ${escapeHtml(m.currency)}</b>
            </div>
            <div class="detail-kv-row">
              <span>最近观测时间</span>
              <b class="arch-mono">${escapeHtml(observedAt)}</b>
            </div>
            <div class="detail-kv-row">
              <span>原文 SHA-256</span>
              <b class="arch-mono" title="${escapeHtml(m.evidence.sha256 || "")}">${escapeHtml((m.evidence.sha256 || "").slice(0, 16))}…</b>
            </div>
            <div style="padding-top:4px">
              <a href="${escapeHtml(m.evidence.url)}" target="_blank" rel="noopener" class="arch-ctrl-btn insp-mini-btn" style="width:100%">
                <span>打开官方定价原文</span>${uiSvg("arrow-up-right", 12)}
              </a>
            </div>
          </div>
        </div>

        ${
          tierCards
            ? `
              <div class="arch-l1-card detail-kv-card">
                <div class="insp-sec-title">${uiSvg("layers", 13)}<span>阶梯规则与参数变体明细</span></div>
                <div class="tier-list">${tierCards}</div>
              </div>
            `
            : ""
        }

        ${
          notes.length > 0
            ? `
              <div class="arch-l1-card detail-kv-card">
                <div class="insp-sec-title">兼容假设、促销与排除项</div>
                <div class="callout-list">
                  ${notes.map((n) => `<div class="callout-item">${escapeHtml(n)}</div>`).join("")}
                </div>
              </div>
            `
            : ""
        }
      `;
      return;
    }

    if (state.detailTab === "expr") {
      const fragmentJson = JSON.stringify(
        {
          "billing_setting.billing_mode": "tiered_expr",
          "billing_setting.billing_expr": m.expression,
        },
        null,
        2,
      );

      body.innerHTML = `
        <div class="arch-l1-card detail-kv-card">
          <div class="insp-sec-head">
            <span class="insp-sec-title">${uiSvg("code", 13)}<span>tiered_expr 表达式</span></span>
            <button type="button" id="mdl-copy-expr" class="arch-ctrl-btn insp-mini-btn">
              ${uiSvg("copy", 12)}<span>复制表达式</span>
            </button>
          </div>
          <pre class="arch-l0-inset arch-mono code-full">${highlightExpr(m.expression)}</pre>
        </div>

        <div class="arch-l1-card detail-kv-card">
          <div class="insp-sec-head">
            <span class="insp-sec-title">${uiSvg("file-json", 13)}<span>NewAPI 模型计费配置片段</span></span>
            <button type="button" id="mdl-copy-frag" class="arch-ctrl-btn insp-mini-btn">
              ${uiSvg("copy", 12)}<span>复制 JSON 片段</span>
            </button>
          </div>
          <pre class="arch-l0-inset arch-mono code-full">${escapeHtml(fragmentJson)}</pre>
        </div>

        <div class="callout-item">
          <b>变量口径速查：</b>
          <code class="arch-mono">p</code> 普通未缓存输入 ·
          <code class="arch-mono">c</code> 输出 ·
          <code class="arch-mono">cr</code> 缓存命中读取 ·
          <code class="arch-mono">cc</code> 缓存写入 (含 5m) ·
          <code class="arch-mono">cc1h</code> 1h 缓存写入 ·
          <code class="arch-mono">cc12h</code> 12h 缓存写入 ·
          <code class="arch-mono">len</code> 请求原始上下文总长 ·
          <code class="arch-mono">image_count</code> 输出图片张数 ·
          <code class="arch-mono">fixed(x)</code> 固定金额 (${escapeHtml(m.currency)})。
        </div>
      `;

      $("mdl-copy-expr").onclick = () =>
        copyText(m.expression, `${m.id} 计费表达式`);
      $("mdl-copy-frag").onclick = () =>
        copyText(fragmentJson, `${m.id} NewAPI 配置片段`);
      return;
    }

    // Tab 3: Raw Catalog JSON
    const rawJson = JSON.stringify(
      {
        model_name: m.id,
        source: m.source,
        region: m.region,
        currency: m.currency,
        unit: m.unit,
        base: m.base,
        rules: m.rules,
        ...(m.variant ? { variant: m.variant } : {}),
        ...(m.notes.length ? { notes: m.notes } : {}),
        ...(m.promotion ? { promotion: m.promotion } : {}),
        ...(m.excluded_services ? { excluded_services: m.excluded_services } : {}),
        expression: m.expression,
        evidence: m.evidence,
      },
      null,
      2,
    );

    body.innerHTML = `
      <div class="arch-l1-card detail-kv-card">
        <div class="insp-sec-head">
          <span class="insp-sec-title">${uiSvg("file-json", 13)}<span>结构化目录记录 (catalog.json)</span></span>
          <button type="button" id="mdl-copy-json" class="arch-ctrl-btn insp-mini-btn">
            ${uiSvg("copy", 12)}<span>复制完整 JSON</span>
          </button>
        </div>
        <pre class="arch-l0-inset arch-mono code-full">${escapeHtml(rawJson)}</pre>
      </div>
    `;
    $("mdl-copy-json").onclick = () => copyText(rawJson, `${m.id} 目录 JSON`);
  }

  /* ================================================================
     CONTROLS & KEYBOARD WIRING
     ================================================================ */
  function resetAllFilters() {
    state.currency = "";
    state.vendorKey = "";
    state.unit = "";
    state.traits.clear();
    state.query = "";
    state.page = 1;
    $("query").value = "";
    $("query-clear").hidden = true;

    for (const b of $("money").querySelectorAll("button")) {
      b.dataset.active = String(b.dataset.value === "");
    }
    for (const b of $("quick-filters").querySelectorAll("button")) {
      b.dataset.on = "false";
    }
    applyAndRender();
  }

  function bindControls() {
    // Search input
    const qInput = $("query");
    const qClear = $("query-clear");
    qInput.addEventListener("input", () => {
      state.query = qInput.value.trim();
      qClear.hidden = !qInput.value;
      state.page = 1;
      applyAndRender();
    });
    qClear.addEventListener("click", () => {
      qInput.value = "";
      qClear.hidden = true;
      state.query = "";
      state.page = 1;
      applyAndRender();
      qInput.focus();
    });

    // Global '/' shortcut to focus search
    window.addEventListener("keydown", (e) => {
      if (
        e.key === "/" &&
        document.activeElement &&
        !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
      ) {
        e.preventDefault();
        qInput.focus();
        qInput.select();
      }
    });

    // Unit scale (/ 1M vs / 1K)
    for (const btn of $("unit-scale").querySelectorAll("button")) {
      btn.addEventListener("click", () => {
        state.scale = btn.dataset.scale;
        for (const b of $("unit-scale").querySelectorAll("button")) {
          b.dataset.active = String(b === btn);
        }
        applyAndRender();
      });
    }

    // Currency segmented switch
    for (const btn of $("money").querySelectorAll("button")) {
      btn.addEventListener("click", () => {
        state.currency = btn.dataset.value;
        for (const b of $("money").querySelectorAll("button")) {
          b.dataset.active = String(b === btn);
        }
        state.page = 1;
        applyAndRender();
      });
    }

    // Quick capability / trait filters
    for (const btn of $("quick-filters").querySelectorAll("button")) {
      btn.addEventListener("click", () => {
        if (btn.dataset.unit) {
          const targetUnit = btn.dataset.unit;
          state.unit = state.unit === targetUnit ? "" : targetUnit;
          for (const sibling of $("quick-filters").querySelectorAll("[data-unit]")) {
            sibling.dataset.on = String(sibling.dataset.unit === state.unit);
          }
        } else if (btn.dataset.trait) {
          const tr = btn.dataset.trait;
          if (state.traits.has(tr)) state.traits.delete(tr);
          else state.traits.add(tr);
          btn.dataset.on = String(state.traits.has(tr));
        }
        state.page = 1;
        applyAndRender();
      });
    }

    $("reset-filters").addEventListener("click", resetAllFilters);

    // Sort select & column headers
    $("sort-select").addEventListener("change", (e) => {
      state.sort = e.target.value;
      state.page = 1;
      applyAndRender();
    });

    for (const btn of document.querySelectorAll("[data-col-sort]")) {
      btn.addEventListener("click", () => {
        const col = btn.dataset.colSort;
        if (col === "cache") return;
        const next = state.sort === `${col}-asc` ? `${col}-desc` : `${col}-asc`;
        state.sort = next;
        $("sort-select").value = next;
        state.page = 1;
        applyAndRender();
      });
    }

    // Pagination controls
    for (const btn of $("page-sizes").querySelectorAll("button")) {
      btn.addEventListener("click", () => {
        state.pageSize = Number(btn.dataset.size);
        state.page = 1;
        for (const b of $("page-sizes").querySelectorAll("button")) {
          b.dataset.active = String(b === btn);
        }
        $("catalog-scroll").scrollTop = 0;
        applyAndRender();
      });
    }

    $("page-prev").addEventListener("click", () => {
      if (state.page > 1) {
        state.page -= 1;
        $("catalog-scroll").scrollTop = 0;
        applyAndRender();
      }
    });

    $("page-next").addEventListener("click", () => {
      state.page += 1;
      $("catalog-scroll").scrollTop = 0;
      applyAndRender();
    });

    // Modals & close handlers
    $("subscribe").addEventListener("click", openSubscribeModal);

    for (const btn of document.querySelectorAll("[data-close-dialog]")) {
      btn.addEventListener("click", () => {
        $(btn.dataset.closeDialog).close();
      });
    }

    for (const id of ["sub-modal", "detail-modal"]) {
      const dlg = $(id);
      dlg.addEventListener("click", (e) => {
        if (e.target === dlg) dlg.close();
      });
    }

    for (const btn of $("detail-tabs").querySelectorAll("button")) {
      btn.addEventListener("click", () => {
        state.detailTab = btn.dataset.tab;
        renderDetailModalBody();
      });
    }
  }

  /* ================================================================
     CATALOG FETCH, KPI TELEMETRY & 5-MINUTE AUTO POLLING
     ================================================================ */
  async function loadCatalog() {
    const res = await fetch("catalog.json", { cache: "no-cache" });
    if (!res.ok) throw new Error(String(res.status));
    const data = await res.json();
    if (state.revision === data.version) return;

    state.revision = data.version;
    const nextProviders = [];
    const nextModels = [];

    let latestTs = 0;
    let cnyVendorCount = 0;
    let usdVendorCount = 0;
    let tieredCount = 0;
    let variantCount = 0;
    let imageModelCount = 0;

    for (const p of data.providers) {
      const vendorKey = p.source.split("-")[0];
      const meta = VENDORS[vendorKey] || {
        name: p.source,
        short: p.source,
        order: 99,
      };
      nextProviders.push({
        source: p.source,
        vendorKey,
        name: meta.name,
        shortName: meta.short || meta.name,
        order: meta.order,
        currency: p.currency,
        region: p.region,
      });

      if (p.currency === "CNY") cnyVendorCount += 1;
      else if (p.currency === "USD") usdVendorCount += 1;

      const ts = Date.parse(p.evidence?.observed_at || "");
      if (Number.isFinite(ts) && ts > latestTs) latestTs = ts;

      for (const [id, row] of Object.entries(p.models)) {
        const rules = row.rules || [];
        const notes = row.notes || [];
        const base = row.base || {};
        const variantInfo = row.variant ? describeVariant(row.variant) : null;
        const hasRules = rules.length > 0;
        const hasTimeRule = rules.some((r) => Boolean(r.when?.timezone));
        const hasCache =
          base.cache_read != null ||
          base.cache_write != null ||
          base.cache_write_5m != null ||
          base.cache_write_30m != null ||
          base.cache_write_12h != null ||
          base.cache_write_1h != null;

        if (hasRules) tieredCount += 1;
        if (variantInfo) variantCount += 1;
        if (row.unit === "image" || row.image_pricing) imageModelCount += 1;

        const inNum = base.input != null ? Number(base.input) : null;
        const outRaw = base.image_output ?? base.output ?? base.image ?? base.request;
        const outNum = outRaw != null ? Number(outRaw) : null;
        const cacheNum = base.cache_read != null ? Number(base.cache_read) : null;

        let cacheSavingsPct = null;
        if (
          inNum != null &&
          cacheNum != null &&
          inNum > 0 &&
          cacheNum < inNum
        ) {
          cacheSavingsPct = Math.round(((inNum - cacheNum) / inNum) * 100);
        }

        const primaryKeys = new Set(["input", "output", "cache_read", "image", "request"]);
        const extraDims = Object.entries(base).filter(([k]) => !primaryKeys.has(k));

        const searchParts = [
          id,
          meta.name,
          meta.short || "",
          p.source,
          p.region,
          p.currency,
          row.unit, row.image_pricing ? "图片生成 生图 image generation" : "",
          variantInfo ? `${variantInfo.key} ${variantInfo.value} ${variantInfo.shortTag}` : "",
          hasTimeRule ? "峰谷 分时 peak" : "",
          hasRules ? "阶梯 分档 tiered" : "",
        ];

        nextModels.push({
          ...row,
          uid: `${p.source}::${id}`,
          id,
          source: p.source,
          vendorKey,
          vendor: meta.name,
          shortVendor: meta.short || meta.name,
          order: meta.order,
          currency: p.currency,
          region: p.region,
          evidence: p.evidence,
          base,
          rules,
          notes,
          variantInfo,
          hasRules,
          hasTimeRule,
          hasCache,
          extraDims,
          cacheSavingsPct,
          sortIn: inNum,
          sortOut: outNum,
          searchBlob: searchParts.join(" ").toLowerCase(),
        });
      }
    }

    nextModels.sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
    state.providers = nextProviders;
    state.models = nextModels;

    // Update 4-Cell KPI Telemetry Bar
    $("kpi-vendors").textContent = `${data.providers.length}`;
    $("kpi-vendors-sub").textContent = `国内 CNY ${cnyVendorCount} 家 · 海外 USD ${usdVendorCount} 家`;

    $("kpi-models").textContent = `${nextModels.length}`;
    $("kpi-models-sub").textContent = `图片生成 ${imageModelCount} · 按张计费 ${nextModels.filter(m=>m.unit==="image").length}`;

    $("kpi-rules").textContent = `${tieredCount + variantCount}`;
    $("kpi-rules-sub").textContent = `阶梯/峰谷 ${tieredCount} 个 · 参数变体 ${variantCount} 个`;

    $("kpi-version").textContent = data.version.slice(0, 12);
    $("kpi-version").title = `完整版本摘要: ${data.version}`;
    $("kpi-observed").textContent = latestTs
      ? `最近观测 ${new Date(latestTs).toLocaleString("zh-CN", { hour12: false })}`
      : "官方快照已校验";

    $("version").textContent = `MoePrices · 版本 ${data.version} · 每 5 分钟自动同步`;

    applyAndRender();
  }

  function refresh() {
    loadCatalog().catch(() => {
      $("count").textContent = state.revision
        ? "目录校验失败，当前显示上次缓存版本"
        : "目录加载失败，请检查本地构建或刷新重试";
    });
  }

  /* ================================================================
     BOOT
     ================================================================ */
  hydrateStaticIcons();
  bindControls();
  refresh();
  initHorizonAtmosphere();

  setInterval(() => {
    const anyModalOpen = $("sub-modal").open || $("detail-modal").open;
    if (!document.hidden && !anyModalOpen) refresh();
  }, 300000);
})();
