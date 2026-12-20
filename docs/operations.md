# 维护手册

以下命令供后续获准执行对应步骤时使用。默认只维护文档。十二家优先使用 [sync](sync.md)。下表的候选和 diff 只适用于 v1 数据。表格来源的 fetch 转到 sync，浏览器依赖见安装说明。使用 Python 3.11+和项目虚拟环境，默认代理为 `http://127.0.0.1:10808`。

## 维护频率

按 `sources.json` 的 `interval_hours` 安排复核。DeepSeek 每 6 小时，其他来源每天。每周检查一次版本映射、脚注和来源链接。遇调价公告或活动到期，记录生效前后两份证据。检查时间与价格生效时间分开。没有自动调度。

## 按来源维护

| 阶段 | 操作与产物 |
|---|---|
| 查看计划 | 在仓库根目录设 `$py = ".venv/Scripts/python.exe"`，`& $py moeprices.py due` 只列到期来源。时间依据是 `latest.json`，人工来源的下载时间不代表审核时间。 |
| 获取原文 | `& $py moeprices.py fetch deepseek-cn`，替换末尾来源键可选其他厂商。`work/<来源键>/<sha256>` 保存原始字节，`latest.json` 记录证据。下载上限 64 MiB。`due --fetch` 会访问全部到期的自动来源，仅列出人工来源。 |
| 整理候选 | DeepSeek 自动生成 `work/deepseek-cn/candidate.json`。人工来源按[采集卡](providers.md)阅读快照，以[契约](data-contract.md)整理同路径的完整数组。若需浏览器正文，另存实际正文证据，不可用网页空壳摘要证明报价。 |
| 对比 | `& $py moeprices.py diff deepseek-cn` 支持替换来源键。先确认候选证据与本次原文相符。diff 忽略 evidence，来源变更须另外核查。候选漏行不表示下架。按[模板](review-template.md)记下差异后停下，等待审核。 |
| 批准入库 | 仅将批准的记录合入 `prices/<来源键>.json`。保留无关记录。价格变更独立提交，关联交接记录。原文按摘要另行归档，`work/` 不进 Git。 |
| 本地构建 | 获准后运行 `& $py moeprices.py build`，只读正式基准，输出 `dist/catalog.json` 和 `dist/versions/<摘要>.json`。构建不证明来源真实或规则完整。 |
| 追溯与回滚 | 用 `git show <提交号>:prices/<来源键>.json` 查旧版。批准回滚后对独立价格提交执行 `git revert <提交号>`，按需重新构建。历史账单保留当时目录版本。 |

## 交给后续开发者

新增来源先登记 `manual`。只有原文结构稳定且能完整解释计费条件时，再参照 `deepseek.parse(raw)` 编写解析器，在 `moeprices.py` 的 `fetch` 中接入并更新清单。原文不全时停止生成候选，保留已有基准。不要只改适配器名字就声称支持自动采集。
