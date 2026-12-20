# 2026-12-21 原厂采集实跑记录

本机以 10808 代理执行 `moeprices.py sync`，十二个来源均成功。Gemini 调整阶梯解析后单独刷新。`moeprices.py auto --offline` 读取上述原文生成的观察，因存在复核项返回 1。没有写入正式价格。

| 来源 | 观察记录 | 表达式 | 待复核 | 主要原因 |
|---|---:|---:|---:|---|
| deepseek-cn | 2 | 0 | 2 | 引擎外部依赖 CN-holiday-calendar |
| kimi-cn | 6 | 6 | 0 | 无 |
| mimo-cn | 4 | 3 | 1 | 非单一价格：¥0.5/小时 |
| minimax-cn | 4 | 4 | 0 | 无 |
| qwen-cn | 110 | 14 | 96 | 音频用量或工具费用待确认 |
| seedream-cn | 4 | 2 | 2 | 非单一价格：首张免费第2张起：0.02 |
| tencent-cn | 12 | 12 | 0 | 无 |
| zhipu-cn | 16 | 6 | 10 | 多档价格缺少明确整数边界或模式不唯一 |
| claude-global | 17 | 15 | 2 | 核对官方 ID 或档位 'Claude Haiku 4.5' |
| gemini-global | 40 | 5 | 35 | 多模态、阶梯或单位待核实 |
| grok-global | 12 | 9 | 3 | 按秒或其他单位，需核实用量 |
| openai-global | 24 | 13 | 11 | 未映射价格字段 cache_write_12h,cache_write_30m |

统计按解析出的观察记录计，包含尚待判断的服务和型号，不能推断官网全部型号覆盖率。DeepSeek 两条工作日草稿在待复核数内。HY4 仅输出常规目录价，优惠原文见 promotions。

用本地 NewAPI 的 billingexpr.CompileFromCache 和 RunExpr 对 89 条候选和 2 条草稿逐条编译并执行了一次，未发生引擎错误。该检查不覆盖每个条件分支、时间日历、渠道用量字段及实际扣费。没有触发线上请求。
