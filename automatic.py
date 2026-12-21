"""Map official table observations to standard online CNY expressions."""

import re
import projection
from copy import deepcopy
from decimal import Decimal
from collect import selected, sync, PATTERNS, source_key
from global_prices import PARSERS
from moeprices import WORK, read, write
from newapi_expr import EXPR, compile_price, export


def price(text):
    match = re.fullmatch(r"[¥￥]?(\d+(?:\.\d+)?)(?:元(?:/张)?)?", text)
    if not match:
        raise ValueError("非单一价格：" + text[:48])
    return match[1]


def unpack(provider, record):
    headers = record["headers"]
    cells = record["cells"]
    if not headers or any(len(h) != len(cells) for h in headers):
        raise ValueError("多级表头未对齐")
    fields = {}
    interval = None
    titles = ["".join(dict.fromkeys(col)).replace(" ", "") for col in zip(*headers)]
    if (
        provider != "seedream"
        and not re.search(
            r"百万|100万|mtok|1mtoken", "".join(titles) + record["section"], re.I
        )
        and provider != "mimo"
        and not (provider == "kimi" and any("/ MTok" in c for c in cells))
    ):
        raise ValueError("未确认每百万 token 单位")
    for title, cell in zip(titles, cells):
        text = re.sub(r"\s+", "", cell)
        if provider == "kimi":
            text = text.removesuffix("/MTok")
        if "推理类型" in title:
            if text == "批量推理":
                return None
            if text != "实时推理":
                raise ValueError("未知推理类型")
        elif "模式" in title:
            if text not in ("非思考和思考模式", "思考和非思考模式", "仅非思考模式"):
                raise ValueError("存在模式差价")
        elif "单次请求" in title or "输入长度" in title:
            if text == "无阶梯计价":
                continue
            m = re.fullmatch(r"(\d+)([KM]?)<Tokens?≤(\d+)([KM]?)", text, re.I)
            if not m:
                raise ValueError("长度边界待核实")
            interval = (int(m[1]), m[2].upper(), int(m[3]), m[4].upper())
        elif (
            "模型" in title
            or "免费额度" in title
            or title in ("上下文", "上下文长度", "输入模态")
        ):
            continue
        elif provider == "seedream":
            if "元/张" not in title:
                raise ValueError("图片单位未确认")
            if "输入图" in title:
                if text != "免费" and Decimal(price(text)) != 0:
                    raise ValueError("输入图单独计费")
            elif "输出图" in title:
                fields["image"] = price(text)
            else:
                raise ValueError("未知图片计价列")
        elif "缓存存储" in title:
            if text not in ("限时免费", "免费"):
                raise ValueError("缓存存储另计")
        else:
            if "缓存写入" in title:
                if "5min" in title or "5分钟" in title:
                    field = "cache_write_5m"
                elif "1h" in title or "1小时" in title:
                    field = "cache_write_1h"
                else:
                    raise ValueError("缓存写入时长不明确")
            elif "未命中" in title:
                field = "input"
            elif "命中" in title or "缓存读取" in title:
                field = "cache_read"
            elif "输出" in title:
                field = "output"
            elif "输入" in title:
                field = "input"
            else:
                raise ValueError("未映射列：" + title[:40])
            if provider == "zhipu" and field == "cache_read" and text == "不支持":
                continue
            if field in fields:
                raise ValueError("重复计价列 " + field)
            fields[field] = price(text)
    needed = {"image"} if provider == "seedream" else {"input", "output"}
    if not needed <= fields.keys():
        raise ValueError("基础价格不全")
    return interval, fields


def normalize(provider, name, records):
    if provider in PARSERS or provider in ("tencent", "ming"):
        if "review" in records:
            raise ValueError(records["review"])
        return records
    if provider == "deepseek":
        return dict(records, currency="CNY")
    if provider == "qwen" and ("audio" in name or "research" in name):
        raise ValueError("音频用量或工具费用待确认")
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", name):
        raise ValueError("需确认实际调用名")
    rows = []
    for record in records:
        item = unpack(provider, record)
        if item is not None and item not in rows:
            rows.append(item)
    if not rows:
        raise ValueError("缺少在线报价")
    rules = []
    if len(rows) > 1:
        if any(not bounds or bounds[1] for bounds, _ in rows):
            raise ValueError("多档价格缺少明确整数边界或模式不唯一")
        rows.sort(key=lambda item: item[0][0])
        for i, (bounds, rates) in enumerate(rows[1:], 1):
            previous = rows[i - 1][0]
            if (
                previous[3]
                or previous[2] != bounds[0]
                or previous[0] >= previous[2]
                or rates.keys() != rows[0][1].keys()
            ):
                raise ValueError("阶梯不连续、单位不明或计价维度不一致")
            context = {"gt": bounds[0]}
            if i < len(rows) - 1:
                context["lte"] = bounds[2]
            elif not bounds[3] and bounds[2] <= bounds[0]:
                raise ValueError("末档边界无效")
            rules.append({"when": {"context": context}, "replace": rates})
    interval, base = rows[0]
    if interval and interval[0] != 0:
        raise ValueError("缺少短文本价格")
    if (
        provider == "qwen"
        and any("缓存" in cell for record in records for cell in record["cells"])
        and "cache_read" not in base
    ):
        raise ValueError("官网另列缓存折扣，尚无命中价格")
    return dict(
        model_name=name,
        currency="CNY",
        unit="image" if provider == "seedream" else "million_tokens",
        base=base,
        rules=rules,
        requires=[],
    )


def generate(args):
    providers = selected(args.providers)
    if set(providers) - {"deepseek", *PATTERNS, *PARSERS}:
        raise SystemExit("未知来源，请查看 sources.json")
    errors = {} if args.offline else sync(providers, args.due, report_errors=True)
    pending = False
    for currency in ("CNY", "USD"):
        group = [p for p in providers if ("USD" if p in PARSERS else "CNY") == currency]
        if group:
            failed = {
                source_key(p): errors[source_key(p)]
                for p in group
                if source_key(p) in errors
            }
            pending |= generate_group(args, group, currency, failed)
    if pending:
        raise SystemExit(1)


def projected_rows(args, providers, errors):
    review = [dict(model=k, reason=v) for k, v in errors.items()]
    rows = []
    evidence = {}
    drafts = {}
    promotions = {}
    excluded = {}
    sources = {}
    skipped = {}
    assumptions = {}
    compatible = args.profile == "newapi"
    for provider in providers:
        key = source_key(provider)
        if key in errors:
            continue
        path = WORK / key / "observations.json"
        if not path.exists():
            review.append(dict(model=key, reason="缺少本地 observations.json"))
            continue
        data = read(path)
        evidence[key] = data["evidence"]
        policy = {}
        if compatible and provider == "qwen" and args.qwen_cache != "off":
            if "cache" not in evidence[key]:
                review.append(dict(model=key, reason="缺缓存文档，先执行 sync qwen"))
                continue
            try:
                policy = projection.cache_policy(
                    (WORK / key / evidence[key]["cache"]["sha256"]).read_bytes()
                )
            except (ValueError, OSError) as exc:
                review.append(dict(model=key, reason=str(exc)))
                continue
        for name, records in data["rows"].items():
            try:
                notes = set()
                if (
                    compatible
                    and provider == "seedream"
                    and any(r["cells"][1] != "免费" for r in records)
                ):
                    raise projection.Skip("输入图另计或按像素分档")
                if compatible and provider == "mimo" and "/小时" in str(records):
                    raise projection.Skip("按音频时长")
                if (
                    compatible
                    and provider == "grok"
                    and "按秒" in records.get("review", "")
                ):
                    raise projection.Skip(records["review"])
                if (
                    compatible
                    and provider == "claude"
                    and name in ("Claude Opus 4.5", "Claude Haiku 4.5")
                    and "review" in records
                ):
                    raise projection.Skip("旧版本官方调用名未映射")
                if compatible and provider == "qwen":
                    row = projection.qwen(name, records, args, policy, notes, price)
                elif compatible and provider == "zhipu":
                    row = projection.glm(name, records, args, notes, unpack)
                elif compatible and provider == "gemini" and "review" in records:
                    row = projection.gemini(name, records, notes)
                elif (
                    compatible
                    and provider == "openai"
                    and "cache_write_30m" in records.get("base", {})
                ):
                    notes.add("30m 用 cc，12h 用 cc12h；上游仅返回写入总量时按 30m 计")
                    row = deepcopy(records)
                else:
                    row = normalize(provider, name, records)
                if row.get("image_pricing"):
                    reference = row["image_pricing"]
                    if provider == "openai":
                        notes.add(
                            "图片缓存优惠仅在适用接口生效，按张估算不含输入及流式预览图"
                        )
                    if args.only == "image":
                        spec = args.quality if provider == "openai" else args.resolution
                        if spec not in reference["prices"]:
                            raise projection.Skip("无此规格的官网参考价 " + spec)
                        notes.add(
                            "仅按输出张数定价，限定 "
                            + reference.get("size", "")
                            + " "
                            + spec
                            + "，非原厂整次费用"
                        )
                        row = dict(
                            model_name=name,
                            currency=row["currency"],
                            unit="image",
                            requires=[],
                            base={"image": reference["prices"][spec]},
                            rules=[],
                        )
                    elif provider == "openai":
                        notes.add("原厂仅列图片输出，无文本输出报价")
                if (
                    args.only
                    and row["unit"]
                    != {
                        "token": "million_tokens",
                        "image": "image",
                        "request": "request",
                    }[args.only]
                ):
                    raise projection.Skip("未选择该单位")
                if provider == "deepseek" and row["requires"] == [
                    "CN-holiday-calendar"
                ]:
                    draft = deepcopy(row)
                    draft["requires"] = []
                    draft["rules"][0]["when"].pop("exclude_holidays")
                    if compatible:
                        row = draft
                        notes.add("仅按北京时间工作日峰谷，忽略中国法定节假日")
                    else:
                        drafts[name] = {
                            "warning": "未排除法定节假日，仅供核对",
                            "expression": compile_price(draft)[EXPR],
                        }
                target = row.get("model_name") or row["model"].split("/", 1)[-1]
                if notes:
                    assumptions[target] = sorted(notes)
                sources[target] = key
                if "excluded_services" in row:
                    excluded[target] = row["excluded_services"]
                if "promotion" in row:
                    promotions[target] = row["promotion"]
                rows.append(row)
            except projection.Skip as exc:
                skipped[name] = str(exc)
            except ValueError as exc:
                review.append(dict(model=name, reason=str(exc)))
    return rows, dict(
        review=review,
        profile=args.profile,
        options={
            k: getattr(args, k, None)
            for k in (
                "qwen_cache",
                "thinking",
                "glm_k",
                "quality",
                "resolution",
            )
        }
        if compatible
        else {},
        only=args.only,
        skipped=skipped,
        assumptions=assumptions,
        evidence=evidence,
        drafts=drafts,
        scope="standard-online",
        promotions=promotions,
        excluded_services=excluded,
        sources=sources,
    )


def generate_group(args, providers, currency, errors):
    rows, metadata = projected_rows(args, providers, errors)
    config = read(args.snapshot) if args.snapshot else None
    if config is not None:
        config = config.get("data", config)
    report = export(rows, currency, config)
    report["review"].extend(metadata.pop("review"))
    report.update(metadata)
    if report["review"]:
        report.pop("patch", None)
    output = WORK / ("newapi.json" if currency == "CNY" else "newapi-usd.json")
    write(output, report)
    print(
        "跳过",
        len(report["skipped"]),
        "表达式",
        len(report["pricing"]),
        "待核对",
        len(report["review"]),
        output,
    )
    return bool(report["review"])
