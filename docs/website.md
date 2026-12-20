# 网站与 NewAPI 价格源

`catalog/<来源键>.json` 是网站的发布输入。每家一份，保留基础价、条件、来源快照摘要和兼容假设。它与 `prices/` 的原厂事实、`work/calculator/` 的自定售价分开。首版由已有本地兼容观察生成，不等于逐条人工批准或实时账单。

## 给 Grokbot 的更新任务

> 读取 AGENTS.md 和 docs/website.md。只更新本轮指定或到期的原厂。先对照 Git 中的 catalog 文件和官方原文，运行 sync，再对成功来源执行 website.py stage。检查 git diff，说明增删型号、币种、输入输出、缓存、规则和假设变化。只提交通过核对的 catalog 文件，异常时保留旧版并报告。运行 website.py build。没有新的价格或规则时不必只为抓取时间提交。没有明确授权不得自行合并、上线或修改 NewAPI。

```powershell
$py = '.venv/Scripts/python.exe'
& $py moeprices.py sync qwen
if ($LASTEXITCODE -ne 0) { throw '采集失败，停止更新' }
& $py website.py stage qwen
if ($LASTEXITCODE -ne 0) { throw '检查遗漏或复核项' }
git diff -- catalog/qwen-cn.json
& $py website.py build
```

`stage` 只读本地 observations，不能证明本轮采集成功。先确认时间及原文。无参数表示全部来源，需要完整快照。旧记录消失会阻止写入，核实下架后单独审核变更。`skipped` 未进入目录，须查看 auto 报告和原文。GitHub 上的 Bot 若只能修改文件，可按已有同厂 JSON 格式提交单家差异，由 CI 执行构建。不要提交登录凭据、work、dist 或私有配置。无本机代理的独立运行器需按其网络设置 MOEPRICES_PROXY。

## 发布与回滚

生产站点为 `https://prices.spacexapi.com`。服务器 `moeprices.timer` 每 5 分钟检查 `L2OI/moeprices` 的 main 分支。仅从该提交读取 catalog 下已登记厂商的 JSON 文件。构建使用服务器本地程序，全部校验成功才切换 current。更新网站模板、程序、来源注册表时需要单独部署服务器文件。无需 GitHub Pages，仓库中不要写 README。

只给 Bot 价格目录维护权限，建议通过 PR 合入。Bot 自身的采集及调度与站点同步分开。在干净检出中执行 `python website.py build`，再用 `python -m http.server 8765 --bind 127.0.0.1 --directory dist/site` 本地预览。回滚数据时在 Git 中 revert 对应提交。页面打开时每五分钟检查版本。

## 订阅契约

在目标 NewAPI 上游价格同步中，BaseURL 填网站根地址（项目页保留 `/moeprices`），Endpoint 分别填 `/api/cny.json` 和 `/api/usd.json` 或两个完整 URL。当前实例 `controller/ratio_sync.go` 识别 `success: true` 及 `data.billing_expr`、`data.billing_mode` 映射。两份响应和 `catalog.json` 共用 `version`，部署后核对版本、数量和已知型号。目录提供来源和假设，订阅端只读表达式，不能指望网关按顶层 currency 自动换汇。不要将两个源当作同币种合并。此接口不替代价格冲突模块的专用第三方目录，也不自动批准或写入线上金额。
