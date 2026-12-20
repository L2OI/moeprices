const $ = (id) => document.getElementById(id),
  names = {
    deepseek: "DeepSeek",
    tencent: "腾讯混元",
    zhipu: "智谱 GLM",
    kimi: "Kimi",
    mimo: "MiMo",
    minimax: "MiniMax",
    qwen: "Qwen",
    seedream: "Seedream",
    openai: "OpenAI",
    claude: "Claude",
    gemini: "Gemini",
    grok: "Grok",
  },
  units = { million_tokens: "百万 Token", request: "次", image: "张" },
  labels = {
    input: "输入",
    output: "输出",
    cache_read: "缓存读取",
    cache_write: "缓存写入",
    cache_write_5m: "5 分钟缓存写入",
    cache_write_1h: "1 小时缓存写入",
    image: "输出图片",
    image_output: "图片输出",
    audio_input: "音频输入",
    audio_output: "音频输出",
    request: "每次",
  };
let currency = "",
  models = [],
  revision = "";
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function price(m, v) {
  return v == null ? "—" : (m.currency === "CNY" ? "¥" : "$") + v;
}
function copy(value) {
  const b = el("button", "复制");
  b.onclick = async () => {
    try {
      await navigator.clipboard.writeText(value);
      b.textContent = "已复制";
    } catch {
      window.prompt("复制下方内容", value);
    }
  };
  return b;
}
function panel(title) {
  $("title").textContent = title;
  $("content").replaceChildren();
  $("panel").showModal();
  $("panel").scrollTop = 0;
  return $("content");
}
$("panel").querySelector(".close").onclick = () => $("panel").close();
$("subscribe").onclick = () => {
  const box = panel("接入 NewAPI");
  box.append(
    el(
      "p",
      "在上游价格同步中填写下方完整 endpoint。按原币选择，表达式不会自动换汇。导入前核对模型名称、计费条件和当前版本。",
      "muted",
    ),
  );
  for (const code of ["CNY", "USD"]) {
    const url = new URL("api/" + code.toLowerCase() + ".json", location.href).href;
    const row = el("div", undefined, "flex links"),
      a = el("a", url);
    a.href = url;
    row.append(el("b", code), a, copy(url));
    box.append(row);
  }
  box.append(el("p", "网站随仓库发布更新。NewAPI 何时拉取、是否应用差异，由实例设置决定。"));
};
function details(m) {
  const box = panel(m.id);
  box.append(el("p", `${m.vendor} · ${m.region} · ${m.currency} / ${units[m.unit]}`, "muted"));
  for (const [k, v] of Object.entries(m.base)) {
    const line = el("div", undefined, "detail");
    line.append(el("span", labels[k] || k), el("b", price(m, v)));
    box.append(line);
  }
  for (const note of [...m.notes, m.promotion, ...Object.values(m.excluded_services || {})].filter(
    Boolean,
  ))
    box.append(el("p", "• " + note));
  if (m.rules.length || m.variant) {
    box.append(
      el("h3", "价格条件"),
      el("pre", JSON.stringify({ rules: m.rules, variant: m.variant }, null, 2)),
    );
  }
  const h = el("div", undefined, "flex");
  h.append(el("h3", "NewAPI 表达式"), copy(m.expression));
  box.append(h, el("pre", m.expression));
  const a = el("a", "查看原厂文档 ↗");
  a.href = m.evidence.url;
  a.target = "_blank";
  a.rel = "noopener";
  box.append(
    a,
    el(
      "p",
      `采集于 ${new Date(m.evidence.observed_at).toLocaleString("zh-CN")} · ${revision}`,
      "muted",
    ),
  );
}
function draw() {
  const q = $("query").value.trim().toLowerCase();
  const rows = models.filter(
    (m) =>
      (!currency || currency === m.currency) &&
      (!$("provider").value || $("provider").value === m.vendor) &&
      (!$("unit").value || $("unit").value === m.unit) &&
      (m.id + " " + m.vendor).toLowerCase().includes(q),
  );
  $("count").textContent = `${rows.length} 个模型`;
  $("rows").replaceChildren();
  for (const m of rows) {
    const b = el("button", undefined, "row"),
      name = el("span", m.id, "model");
    name.append(
      el(
        "small",
        m.vendor +
          " · " +
          units[m.unit] +
          (m.rules.length || m.variant ? " · 分档" : "") +
          (m.notes.length ? " · 有说明" : ""),
      ),
    );
    b.append(name, el("span", m.vendor, "vendor"));
    for (const v of [
      m.base.input,
      m.base.output ?? m.base.image ?? m.base.request,
      m.base.cache_read,
    ])
      b.append(el("span", price(m, v), "num"));
    b.append(el("i", "↗"));
    b.onclick = () => details(m);
    $("rows").append(b);
  }
  if (!rows.length) $("rows").append(el("div", "没有符合条件的模型，请调整筛选条件。", "blank"));
}
for (const id of ["query", "provider", "unit"]) $(id).oninput = draw;
for (const b of $("money").children)
  b.onclick = () => {
    currency = b.dataset.value;
    for (const t of $("money").children) t.classList.toggle("active", t === b);
    draw();
  };
async function load() {
  const r = await fetch("catalog.json", { cache: "no-cache" });
  if (!r.ok) throw Error(r.status);
  const d = await r.json();
  if (revision === d.version) return;
  revision = d.version;
  models = [];
  const old = $("provider").value;
  $("provider").length = 1;
  for (const p of d.providers) {
    const vendor = names[p.source.split("-")[0]] || p.source;
    $("provider").add(new Option(vendor, vendor));
    for (const [id, row] of Object.entries(p.models))
      models.push({
        ...row,
        id,
        vendor,
        currency: p.currency,
        region: p.region,
        evidence: p.evidence,
      });
  }
  $("provider").value = old;
  $("stats").replaceChildren();
  for (const [n, label] of [
    [d.providers.length, "厂商"],
    [models.length, "模型"],
  ]) {
    const s = el("div");
    s.append(el("b", n), el("small", label));
    $("stats").append(s);
  }
  $("version").textContent = "版本 " + revision;
  draw();
}
function refresh() {
  load().catch(() => {
    $("count").textContent = revision ? "更新失败，当前显示上次目录" : "目录加载失败，请刷新重试";
  });
}
refresh();
setInterval(() => {
  if (!document.hidden && !$("panel").open) refresh();
}, 300000);
