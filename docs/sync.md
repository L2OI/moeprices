# 十二家原厂价格监测

仅在获准采集后运行。Python 3.11+，DeepSeek、腾讯混元和 MiniMax 仅需标准库。OpenAI 图片估算需要 Playwright，其他海外来源只用标准库。OpenAI 和国内另外五家共用一个无头 Chromium，分别开页读取可见表格。旧虚拟环境如无 pip，先执行第一行。

```powershell
.venv/Scripts/python -m ensurepip
.venv/Scripts/python -m pip install playwright==1.58.0 --proxy http://127.0.0.1:10808
$env:HTTPS_PROXY='http://127.0.0.1:10808'
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python moeprices.py sync
.venv/Scripts/python moeprices.py sync --due
.venv/Scripts/python moeprices.py sync glm kimi mimo qwen seedream minimax deepseek
```

最后三行分别表示全量、到期、指定厂商，按需选一条。`glm` 对应 `zhipu-cn`。不请求推理接口。首轮建立观察基线，以后只打印变动数量、最多五个名称和错误。退出码 1 表示至少一个来源失败，失败来源保留上次成功结果。空输出且退出码为 0 表示没有表格变化或全部未到期。

## 交给 AI 的最小输入

先读命令摘要。只对变动来源查看 `work/<来源键>/summary.json` 的键，再从 `changes.json` 按键抽取前后行。首次全量不要把全部内容发给模型。例如只展开一个条目：

```powershell
$c = Get-Content -Raw -Encoding utf8 work/zhipu-cn/changes.json | ConvertFrom-Json
$c.changes.PSObject.Properties | Select-Object -First 1 | ForEach-Object { $_.Value | ConvertTo-Json -Depth 12 -Compress }
```

`changes.json` 保留最近一次有变化的报告。无变化时以本轮 summary 为准。失败或跳过时文件仍属上次成功运行。`observations.json` 是最近成功的观察结果，比较对象是上次观察，并非已批准的价格。原始响应或浏览器渲染 HTML 以摘要存档。版式及表头变化也可能触发复核，表外公告和脚注变化需另查。

## 覆盖边界

- DeepSeek 生成 v1 候选，包含峰谷规则。MiniMax 取官方模型章节的 Markdown 表，排除三方模型。
- GLM、Kimi、MiMo、Qwen、Seedream 读取可见 HTML 表，展开跨行、跨列单元格，按模型前缀和人民币标志筛选。Qwen 要求北京区域标签，MiMo 要求人民币符号，Seedream 保留输入、输出和同格分辨率条件。
- 后六家只生成待审表格，不能用 `diff` 比较 v1，也不能复制进 `prices/`。没有匹配表格时查看原厂页面及 `collect.py`，检查是否需要切换标签或适配卡片组件。未自动遍历折叠页、分页及其他地区。表格提取成功不代表覆盖全部型号。

## 海外四家

```powershell
.venv/Scripts/python moeprices.py sync openai claude gemini grok
.venv/Scripts/python moeprices.py auto openai claude gemini grok
```

按需选一行。第一行只更新观察，第二行包含采集和美元表达式导出。来源键为命令名加 `-global`。每 24 小时建议复核一次。原厂 Markdown 由 `global_prices.py` 解析，快照和变更记录沿用国内目录结构。海外 observations 按型号存储结构化价格或待核对原行。只取标准档，未覆盖全部服务、工具和地区附加费。

腾讯混元可用 `sync hunyuan` 或 `sync tencent`。获取广州当前激活的在线推理表，按调用参数拆分型号，排除代售。HY4 的限时优惠在 promotions 单列。`sync` 负责采集，`auto` 有任何待核对项时返回 1 并保留候选报告。
