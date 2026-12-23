# 网站与 NewAPI 价格源

`catalog/<来源键>.json` 是网站的发布输入。每家一份，保留基础价、条件、来源快照摘要和兼容假设。它与 `prices/` 的原厂事实、`work/calculator/` 的自定售价分开。首版由已有本地兼容观察生成，不等于逐条人工批准或实时账单。

## 给 Grokbot 的更新任务

> 读取 AGENTS.md 和 docs/website.md。只更新本轮指定或到期的原厂。先对照 Git 中的 catalog 文件和官方原文，运行 sync，再对成功来源执行 website.py stage。检查 git diff，说明增删型号、币种、输入输出、缓存、规则和假设变化。异常来源保留旧版并单独报告。没有价格或规则变化时，不为抓取时间单独提交。按下方发布流程直接更新 main。

```powershell
$py = '.venv/Scripts/python.exe'
& $py moeprices.py sync qwen
if ($LASTEXITCODE -ne 0) { throw '采集失败，停止更新' }
& $py website.py stage qwen
if ($LASTEXITCODE -ne 0) { throw '检查遗漏或复核项' }
git diff -- catalog/qwen-cn.json
& $py website.py build
```

### 官方新增模型自动入库

官方来源新增已正式可用（generally available）的模型时，维护者或 Bot 应自行核对官方 API 调用名和价格，把新模型写入 `catalog/<来源键>.json`，直接提交到 `main`，无需等待用户确认。若代码中的名称映射缺少新型号，导致 `stage` 失败或新型号停在复核项（例如 Claude 新版本不在 `global_prices.CLAUDE_IDS`，报“核对官方 ID 或档位”），先在官方模型文档核实调用名，补上名称映射，重新采集解析（`observations.json` 保存的是解析结果，改映射后需重新 `sync`），再 `stage` 并核对差异。只补已核实的正式型号；Preview、限量开放、公告称尚未上线或调用名无法确认的型号仍保留复核并单独报告。映射或解析代码的修改与目录更新一并提交，并在报告中说明。

`stage` 只读本地 observations，不能证明本轮采集成功。先确认时间及原文。无参数表示全部来源，需要完整快照。旧记录消失会阻止写入，核实下架后单独审核变更。`skipped` 未进入目录，须查看 auto 报告和原文。不要提交登录凭据、work、dist 或私有配置。无本机代理的独立运行器需按其网络设置 MOEPRICES_PROXY。

## 发布与回滚

生产站点为 `https://prices.spacexapi.com`。服务器 `moeprices.timer` 每 5 分钟检查 `L2OI/moeprices` 的 main 分支。仅从该提交读取 catalog 下已登记厂商的 JSON 文件。构建使用服务器本地程序，全部校验成功才切换 current。更新网站模板、程序、来源注册表时需要单独部署服务器文件。无需 GitHub Pages，仓库中不要写 README。

日常价目表更新无需创建 PR、再次确认或手动合并。先执行 `python website.py build`，构建失败时停止推送。通过后只提交本轮核对通过的 `catalog/<来源键>.json`，直接推送到 GitHub `main`，由现有定时器同步。若本地 `main` 与公开分支历史不同，以 `origin/main` 为基础仅同步本次价目表差异。此授权不包括修改 `prices/`、部署服务器程序或更改 NewAPI 配置。

Bot 自身的采集及调度与站点同步分开。在干净检出中执行 `python website.py build`，再用 `python -m http.server 8765 --bind 127.0.0.1 --directory dist/site` 本地预览。回滚数据时在 Git 中 revert 对应提交。页面打开时每五分钟检查版本。

## 订阅契约

在目标 NewAPI 上游价格同步中，BaseURL 填网站根地址（项目页保留 `/moeprices`），Endpoint 分别填 `/api/cny.json` 和 `/api/usd.json` 或两个完整 URL。当前实例 `controller/ratio_sync.go` 识别 `success: true` 及 `data.billing_expr`、`data.billing_mode` 映射。两份响应和 `catalog.json` 共用 `version`，部署后核对版本、数量和已知型号。目录提供来源和假设，订阅端只读表达式，不能指望网关按顶层 currency 自动换汇。不要将两个源当作同币种合并。此接口不替代价格冲突模块的专用第三方目录，也不自动批准或写入线上金额。
