"""NewAPI export projections. Never mutate source observations."""

import re
from copy import deepcopy
from decimal import Decimal


class Skip(ValueError):
    pass


def cache_policy(raw):
    text = "".join(re.sub("<[^>]*>", " ", raw.decode()).replace("\\n", "").split())

    def models(s):
        return set(re.findall(r"qwen[a-z0-9.-]+", s))

    lists = text.split("支持的模型华北2（北京）")[1:3]
    if len(lists) != 2 or not all("美国（弗吉尼亚）" in part for part in lists):
        raise ValueError("北京缓存清单变更")
    explicit, implicit = [models(part.split("美国（弗吉尼亚）")[0]) for part in lists]
    hit = re.search(r"命中缓存：按标准输入单价的([\d.]+)%", text)
    creation = re.search(r"创建缓存：新创建的缓存内容按标准输入单价的([\d.]+)%", text)
    standard = re.search(
        r"阿里云百炼部署的模型（([^）]+)除外）：cached_token单价为input_token单价的([\d.]+)%",
        text,
    )
    exceptions = re.search("例外：以下模型的显式缓存单价(.*?)kimi-k3", text)
    if not all([hit, creation, standard, exceptions]):
        raise ValueError("缓存折扣或例外表变更")
    return {
        "implicit": (implicit - models(standard[1]), Decimal(standard[2]) / 100, None),
        "explicit": (
            explicit - models(exceptions[1]),
            Decimal(hit[1]) / 100,
            Decimal(creation[1]) / 100,
        ),
    }


def tariff(name, base):
    return dict(
        model_name=name,
        currency="CNY",
        unit="million_tokens",
        base=base,
        rules=[],
        requires=[],
    )


def qwen(name, records, args, policy, notes, price):
    if not re.fullmatch(r"qwen[\w.-]+", name) or re.search(
        "research|omni|image|embedding|rerank|mt-uni", name
    ):
        raise Skip("非标准对话范围")
    tiers = {}
    for rec in records:
        cells = rec["cells"]
        heads = rec["headers"]
        if any(len(h) != len(cells) for h in heads):
            raise ValueError("表头未对齐")
        titles = ["".join(dict.fromkeys(col)).replace(" ", "") for col in zip(*heads)]
        if "百万" not in "".join(titles):
            raise Skip("非每百万 Token 表")
        rates = {}
        endpoints = (0, None)
        mode = None
        for h, c in zip(titles, cells):
            t = re.sub(r"\s+", "", c)
            if "模型" in h or "免费额度" in h:
                continue
            if "单次请求" in h or "输入长度" in h:
                if t == "无阶梯计价":
                    continue
                m = re.fullmatch(r"(\d+)([KM]?)<Tokens?≤(\d+)([KM]?)", t, re.I)
                if not m:
                    raise ValueError("未知输入区间 " + t)
                endpoints = tuple(
                    int(m[i]) * {"": 1, "K": 1000, "M": 1000000}[m[i + 1].upper()]
                    for i in (1, 3)
                )
                continue
            if h == "模式":
                if t in ("思考模式", "非思考模式"):
                    mode = t == "思考模式"
                elif t not in (
                    "非思考和思考模式",
                    "思考和非思考模式",
                    "仅非思考模式",
                    "仅思考模式",
                ):
                    raise ValueError("未知模式 " + t)
                continue
            if h.endswith("音频"):
                field = "audio_output" if "输出" in h else "audio_input"
            elif h.endswith("图片") and "输入" in h:
                field = "image_input"
            elif "输出单价" in h or h.startswith("输出("):
                field = "output" if "非思考" in h or "思考模式" not in h else "thinking"
            elif "输入单价" in h or h.startswith("输入("):
                field = "input"
            else:
                raise ValueError("未知计价列 " + h[:22])
            promo = re.fullmatch(r"原价([\d.]+元)（限时[^）]+）", t)
            if promo:
                t = promo[1]
                notes.add("按目录原价，不计限时折扣")
            if field in rates:
                raise ValueError("重复定价列")
            rates[field] = price(t)
        if "audio_input" in rates and "input" not in rates:
            rates["input"] = rates["audio_input"]
            notes.add("输入渠道需上报音频和图像 Token")
        if not {"input", "output"} <= rates.keys():
            raise ValueError("缺输入或输出")
        pair = tiers.setdefault(endpoints, {})
        for on in [mode] if mode is not None else [False, True]:
            v = {
                **{k: v for k, v in rates.items() if k != "thinking"},
                "output": rates.get("thinking", rates["output"])
                if on
                else rates["output"],
            }
            if on in pair and pair[on] != v:
                raise ValueError("同一档位多组价格")
            pair[on] = v

    def branch(on):
        row = None
        prev = 0
        for (lo, hi), pair in sorted(tiers.items(), key=lambda x: x[0][0]):
            if lo != prev or hi is not None and hi <= lo or on not in pair:
                raise ValueError("阶梯或模式不连续")
            prev = hi
            rates = pair[on].copy()
            if args.qwen_cache in policy and name in policy[args.qwen_cache][0]:
                _, read, write = policy[args.qwen_cache]
                rates["cache_read"] = str(Decimal(rates["input"]) * read)
                if write:
                    rates["cache_write"] = str(Decimal(rates["input"]) * write)
            elif (
                args.qwen_cache == "off"
                or "缓存" in str(records)
                or any(name in p[0] for p in policy.values())
            ):
                notes.add("未匹配所选缓存费率，命中量并入普通输入")
            if row is None:
                row = tariff(name, rates)
            else:
                row["rules"].append(
                    dict(
                        when={"context": {"gt": lo, **({"lte": hi} if hi else {})}},
                        replace=rates,
                    )
                )
        if row["rules"]:
            row["rules"][-1]["when"]["context"].pop("lte", None)
        return row

    if args.thinking != "request":
        return branch(args.thinking == "on")
    row = branch(False)
    alt = branch(True)
    if row != alt:
        row["variant"] = ("enable_thinking", True, alt)
        notes.add("按 enable_thinking 布尔值分档，缺省非思考")
    return row


def glm(name, records, args, notes, unpack):
    if not any("百万" in str(r) for r in records):
        raise Skip("GLM 非 Token 计费")
    if name in ("GLM-ASR-2512", "GLM-rerank-pro"):
        raise Skip("专用语音或排序接口")
    values = {}
    for rec in records:
        _, fields = unpack("zhipu", rec)
        key = rec["cells"][1].replace(" ", "")
        if key in values and fields != values[key]:
            raise ValueError("同一档位多组报价")
        values[key] = fields
    if set(values) == {"输入长度[0,32K)", "输入长度≥32K"}:
        row = tariff(name, values["输入长度[0,32K)"])
        limit = 32 * args.glm_k
        row["rules"] = [
            dict(when={"context": {"gte": limit}}, replace=values["输入长度≥32K"])
        ]
        notes.add(f"按所选 GLM 口径 32K={limit}")
        return row
    if len(values) != 1 or "输入" in next(iter(values)):
        raise ValueError("未知 GLM 阶梯")
    return tariff(name, next(iter(values.values())))


def gemini(name, record, notes):
    grid = record["raw"]
    if not isinstance(grid, list) or not grid:
        raise Skip(record["review"])
    idx = next(
        (
            i
            for i, h in enumerate(grid[0])
            if "Paid Tier" in h and "1M" in h and "USD" in h
        ),
        None,
    )
    if idx is None:
        raise Skip("无标准美元 Token 列")
    base = {}
    for row in grid[1:]:
        if len(row) <= idx:
            continue
        field = next(
            (
                k
                for label, k in [
                    ("Input price", "input"),
                    ("Output price", "output"),
                    ("Context caching price", "cache_read"),
                ]
                if row[0].startswith(label)
            ),
            None,
        )
        if not field:
            continue
        cell = row[idx]
        if "storage price" in cell:
            notes.add("存储按小时另计，未导出")
            cell = re.split(r" \$[\d.]+ / 1,000,000 tokens per hour", cell)[0]
        cell = re.split(r",? equivalent to ", cell, flags=re.I)[0]
        if re.fullmatch(r"\$[\d.]+", cell):
            base[field] = cell[1:]
            continue
        parts = re.findall(r"\$([\d.]+)(?: or \$[\d.]+/min\*?)? \(([^)]+)\)", cell)
        if (
            not parts
            or len(parts) != cell.count("$") - cell.count(" or $")
            or "through" in cell
        ):
            raise Skip("混合单位或活动阶梯")
        for value, kind in parts:
            if kind in (
                "text",
                "text and thinking",
                "text/image",
                "text / image",
                "text/image/video",
                "text / image / video",
                "text / image / video / audio",
            ):
                base[field] = value
            elif kind == "audio" and field == "cache_read":
                notes.add("不支持音频缓存差价，仅适用无音频缓存请求")
            elif kind == "audio":
                base["audio_" + field] = value
            elif kind == "images" and field == "output":
                base["image_output"] = value
            else:
                raise Skip("独立视频或其他模态")
    for k in ("input", "output"):
        if k not in base and "audio_" + k in base:
            base[k] = base["audio_" + k]
            notes.add("纯音频方向按同一 Token 单价兜底")
    if not {"input", "output"} <= base.keys():
        raise Skip("无标准输入输出对")
    return dict(tariff(name, base), currency="USD")


def openai(record, args, notes):
    def projected(mode):
        row = deepcopy(record)
        for rates in [row["base"], *(r["replace"] for r in row["rules"])]:
            if mode != "off":
                rates["cache_write"] = rates["cache_write_" + mode]
            for ttl in ("30m", "12h"):
                rates.pop("cache_write_" + ttl, None)
        return row

    mode = args.openai_write
    if mode == "split":
        notes.add("30m 用 cc，12h 用 cc12h；上游仅返回写入总量时按 30m 计")
        return deepcopy(record)
    if mode == "request":
        notes.add("仅适用单一 TTL；未指定时 30m，混合断点无法拆分")
        row = projected("30m")
        row["variant"] = ("prompt_cache_options.ttl", "12h", projected("12h"))
        return row
    notes.add("缓存写入按 " + mode + " 处理，off 并入普通输入")
    return projected(mode)
