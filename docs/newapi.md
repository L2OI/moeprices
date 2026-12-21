# 从价格事实生成 NewAPI 表达式

## 一条命令生成

在项目根目录任选一条运行。浏览器来源首次使用先按 [sync](sync.md) 安装依赖。

```powershell
.venv/Scripts/python moeprices.py auto
.venv/Scripts/python moeprices.py auto minimax glm
.venv/Scripts/python moeprices.py auto --due
.venv/Scripts/python moeprices.py auto --offline --snapshot work/snapshot.json
```

默认采集十二家。`--due` 对未到期来源复用上次观察，`--offline` 只读 `work/<来源键>/observations.json`。本轮抓取失败的来源不会用旧价替代。仅覆盖本轮涉及的币种文件，人民币 `work/newapi.json`，美元 `work/newapi-usd.json`。每份仅含选定来源，分别判断是否能生成 patch。控制台只报采集变化、异常和总数。不会写入正式价格或调用管理接口。

- `pricing` 是标准在线场景的原币表达式候选，按官网名称索引，需核实实际网关名称及币种。`evidence` 可追溯到来源快照。自动映射单价、缓存、连续整数上下文阶梯及免费输入图的固定输出图价格。末档延续到模型允许的最大长度。表外服务和活动不纳入，限免存储不写成永久零价。
- `auto` 默认使用 `--profile newapi`。`skipped` 记录未选或不能映射的项目，`assumptions` 逐型号说明近似口径，`options` 记录本轮选项。`review` 表示仍有未解决错误，返回 1 并省略该币种 patch。跳过项目不会删除网关旧配置。`--profile strict` 走原有保守路径，DeepSeek 只生成草稿。`expr` 和正式基准不受兼容选项影响。
- `--snapshot` 使用下文的 NewAPI 快照生成版本化请求体。脚本不推断别名，不校验网关用量上报。首次接入或官网结构变化后应核对候选。

## 可选导出范围

```powershell
.venv/Scripts/python moeprices.py auto --offline --only token
.venv/Scripts/python moeprices.py auto qwen --qwen-cache explicit --thinking on
.venv/Scripts/python moeprices.py auto openai --offline --openai-write 30m
.venv/Scripts/python moeprices.py auto glm --offline --glm-k 1000
.venv/Scripts/python moeprices.py auto --offline --profile strict
```

| 参数 | 选择与限制 |
|---|---|
| `--only` | 不传导出全部可映射单位。`token` 含多模态 Token，`image` 为按张，`request` 为按次。没有符合条件的模型时输出为空。 |
| `--qwen-cache` | 默认 `implicit`，可选 `explicit` 或 `off`。使用同次采集的北京缓存清单与折扣，排除官方例外型号。原文摘要见 `evidence.qwen-cn.cache`，旧观察缺此字段时先 `sync qwen`。没有所选折扣时缓存计入普通输入。显式模式要求渠道区分读写，不用于混合缓存。 |
| `--thinking` | 默认 `request` 按布尔 `enable_thinking`，缺省走非思考。若实际渠道默认思考或不传参数，按需选 `on` 或 `off`。同价自动合并。Qwen 阶梯按十进制 K/M。 |
| `--glm-k` | 默认按项目旧口径 `1024`，可选 `1000`。官网仅写 32K，不据此断言官方整数边界。专用语音、重排和非 Token 条目跳过。 |
| `--openai-write` | 默认 `split` 按用量明细拆分，要求网关支持 `cc12h`。本地适配版只有写入总量时按 30m 计。旧网关可选 `request` 按 `prompt_cache_options.ttl` 选价（缺省 30m），或固定 `30m`、`12h`，或 `off` 并入普通输入。 |

兼容模式下 DeepSeek 按北京时间工作日峰谷，不排除节假日。Gemini 同价模态合并，音频或图片差价用实际用量变量，音频缓存差价、独立视频费率及按小时存储费不在支持范围。上线前检查 `assumptions`、`promotions`、`excluded_services` 和目标渠道用量。跳过与零价含义不同。

## 特殊规则手工补充

复制 [填表样例](../examples/newapi.json) 到 `work/filled.json`，每个目标模型一行。样例是虚构价格。可直接读 `prices/<来源>.json` 或 v1 目录。原始 observations 需先由维护模型核实原厂规则，不能作为输入。`model_name` 填网关的精确名称，省略时取 `model` 首个斜杠后的版本名。别名不自动展开。

```powershell
$py = '.venv/Scripts/python'
& $py moeprices.py expr work/filled.json --currency CNY
```

读取输出 `pricing` 下目标模型的 `billing_setting.billing_expr` 值，粘贴到表达式编辑器。用 JSON 解码后的字符串，不含反斜杠转义。`billing_setting.billing_mode` 固定为 `tiered_expr`。金额为十进制字符串。`--currency` 是目标数值口径确认，不执行换汇。表达式本身不带币种，国内人民币标注只能用于已匹配该口径的配置。标准美元计费环境使用 USD 数据，不要直接套人民币数值。

| 输入 | NewAPI |
|---|---|
| `million_tokens` 的 `input/output/cache_read` | `p/c/cr`，单价按百万，显式免费保留零项 |
| `cache_write_30m`、`cache_write_12h` | OpenAI 分别使用 `cc`、`cc12h`，基础档和上下文阶梯均按实际写入量计价 |
| `cache_write` 或 `cache_write_5m`、`cache_write_1h` | `cc`、`cc1h`，仅在渠道确实上报对应维度时填写 |
| `image_input/image_output/image_cache_read`、`audio_input/audio_output` | `img/img_o/img_cr`、`ai/ao` |
| `request` 与 `image` | `fixed` 按次，按输出张数另乘 `image_count` |
| `when.context` | 用完整 `len` 判断 gt/gte/lt/lte。每档只覆盖 replace 中的字段 |
| `when.resolution` | 仅按长边 1K/2K/4K/8K 分档，不等于像素面积 |
| `when.service_tier` | 精确匹配请求参数，仅用于网关可见的服务档位 |
| `timezone` + `weekdays` + `windows` | 单组周期时段，周一至周日 1–7，结束不包含，填写有效 IANA 时区 |

有节假日依赖、30 分钟或 12 小时写缓存、Batch 组合、输入图另收费、面积阶梯等情况时保留完整规则和 `requires`，不得删字段换取输出。`review` 非空退出码为 1。不要将缺项当免费，未写出的条件脚本无法推断。

## 生成批量请求体

将已获授权的 `GET /api/option/model_pricing` 响应保存为本地 `work/snapshot.json`，仅需 data.entries，不要保存凭据。然后运行：

```powershell
$result = & $py moeprices.py expr work/filled.json --currency CNY --snapshot work/snapshot.json
if ($LASTEXITCODE -eq 0) {
  ($result | ConvertFrom-Json).patch | ConvertTo-Json -Depth 12
} else { $result }
```

只有 `patch` 对象对应 `PATCH /api/option/model_pricing` 的 JSON 请求体。保留现有 configured 和 expected_version，相同配置跳过，缺少目标或存在待复核项时不生成 patch。新建模型应先在网关确认目标。版本冲突后重新读取快照并审核差异。脚本只打印，不发送请求，不修改采购成本、分组倍率或正式价格。生成结果仍需在目标版本的表达式编辑器验证。

## GPT Image 与 Gemini 生图价格

`sync openai gemini` 采集标准档。OpenAI 使用原厂图像生成指南的交互估算器，固定 1024×1024，按系列切换画质并核对输出 Token。Gemini 从标准付费栏和脚注取各分辨率等效价。`image_pricing.prices` 是每张输出的原币参考价，不含输入、预览图或文字输出。`api/images.json` 汇集固定张价和估价，仅供查询。标准 NewAPI 订阅保留原生 Token 费率，GPT Image 需要渠道上报图片 Token 明细。

```powershell
.venv/Scripts/python moeprices.py calc openai 0.01 --currency CNY --quality medium
.venv/Scripts/python moeprices.py calc gemini 0.01 --currency CNY --resolution 1K
```

默认 medium、1K。GPT 可选 low、medium、high、xhigh、max，Gemini 可选 0.5K、1K、2K、4K、8K。无对应档的型号跳过。`auto --only image` 和 `calc` 生成所选单档固定售价，仅用于已限定相同画质或尺寸的渠道，表达式本身不限制请求规格。重复计算会覆盖同厂商、单位、币种的本地售价文件。
