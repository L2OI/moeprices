"""Compile reviewed pricing facts to local NewAPI configuration fragments."""

import json
from decimal import Decimal
from datetime import datetime, timezone
from itertools import combinations

TOKENS = {
    "input": "p",
    "output": "c",
    "cache_read": "cr",
    "cache_write": "cc",
    "cache_write_5m": "cc",
    "cache_write_30m": "cc",
    "cache_write_1h": "cc1h",
    "cache_write_12h": "cc12h",
    "image_input": "img",
    "image_output": "img_o",
    "image_cache_read": "img_cr",
    "audio_input": "ai",
    "audio_output": "ao",
}
OPS = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
MODE = "billing_setting.billing_mode"
EXPR = "billing_setting.billing_expr"


def amount(value):
    if not isinstance(value, str):
        raise ValueError("金额须为十进制字符串")
    n = Decimal(value)
    if not n.is_finite() or n < 0:
        raise ValueError("无效价格")
    return format(n, "f") if n else "0"


def leaf(unit, rates, label):
    if unit in ("image", "request") and set(rates) == {unit}:
        suffix = " * image_count" if unit == "image" else ""
        return f'tier("{label}", fixed({amount(rates[unit])}))' + suffix
    if (
        unit != "million_tokens"
        or "input" not in rates
        or not ({"output", "image_output"} & rates.keys())
    ):
        raise ValueError("不支持的单位或输入输出不全")
    unknown = rates.keys() - TOKENS.keys()
    if unknown:
        raise ValueError("未映射价格字段 " + ",".join(sorted(unknown)))
    if len(rates.keys() & {"cache_write", "cache_write_5m", "cache_write_30m"}) > 1:
        raise ValueError("cc 重复映射")
    terms = [f"{var} * {amount(rates[k])}" for k, var in TOKENS.items() if k in rates]
    return f'tier("{label}", ' + " + ".join(terms) + ")"


def condition(when, unit):
    if set(when) == {"context"} and unit == "million_tokens":
        bounds = when["context"]
        if (
            not bounds
            or bounds.keys() - OPS.keys()
            or any(type(n) != int or n < 0 for n in bounds.values())
        ):
            raise ValueError("上下文边界无效")
        lo = max(bounds.get("gte", 0), bounds.get("gt", -1) + 1)
        hi = min(bounds.get("lte", float("inf")), bounds.get("lt", float("inf")) - 1)
        if lo > hi:
            raise ValueError("空阶梯")
        return " && ".join(f"len {OPS[k]} {n}" for k, n in sorted(bounds.items())), (
            lo,
            hi,
        )
    if (
        set(when) == {"resolution"}
        and unit == "image"
        and when["resolution"] in ("1K", "2K", "4K", "8K")
    ):
        return 'param("resolution") == ' + json.dumps(when["resolution"]), None
    if (
        set(when) == {"service_tier"}
        and isinstance(when["service_tier"], str)
        and when["service_tier"]
    ):
        return 'param("service_tier") == ' + json.dumps(when["service_tier"]), None
    if set(when) == {"timezone", "weekdays", "windows"}:
        tz = json.dumps(when["timezone"])
        days = when["weekdays"]
        if (
            not days
            or any(type(d) != int or not 1 <= d <= 7 for d in days)
            or not when["windows"]
        ):
            raise ValueError("时段不完整")
        weekdays = " || ".join(f"weekday({tz}) == {d % 7}" for d in days)
        clock = f"(hour({tz}) * 60 + minute({tz}))"
        windows = []
        for start, end in when["windows"]:
            times = []
            for t in (start, end):
                h, m = map(int, t.split(":"))
                if not (0 <= h <= 23 and 0 <= m < 60 or h == 24 and m == 0):
                    raise ValueError("时间无效")
                times.append(h * 60 + m)
            a, b = times
            if a >= b:
                raise ValueError("跨日时段请拆分")
            windows.append(f"({clock} >= {a} && {clock} < {b})")
        return f"({weekdays}) && (" + " || ".join(windows) + ")", None
    raise ValueError("无法等价转换条件 " + ",".join(when))


def compile_price(row):
    if row["requires"]:
        raise ValueError("引擎外部依赖 " + ",".join(row["requires"]))
    if row.get("effective_from") and datetime.fromisoformat(
        row["effective_from"]
    ) > datetime.now(timezone.utc):
        raise ValueError("尚未生效")
    unit, base = row["unit"], row["base"]
    expr = leaf(unit, base, "standard")
    branches = []
    for i, r in enumerate(row["rules"], 1):
        if (
            set(r) != {"when", "replace"}
            or not r["replace"]
            or r["replace"].keys() - base.keys()
        ):
            raise ValueError("规则字段不完整或新增维度")
        cond, interval = condition(r["when"], unit)
        branches.append((cond, interval, leaf(unit, base | r["replace"], f"rule_{i}")))
    for (a, x, _), (b, y, _) in combinations(branches, 2):
        if x and y and (x[1] < y[0] or y[1] < x[0]):
            continue
        if (
            a != b
            and a.startswith("param(")
            and a.partition(" == ")[0] == b.partition(" == ")[0]
        ):
            continue
        raise ValueError("条件重叠或不能证明互斥")
    for cond, _, price in reversed(branches):
        expr = f"({cond}) ? {price} : ({expr})"
    if "variant" in row:
        key, value, other = row["variant"]
        alternate = compile_price(other)[EXPR]
        if alternate != expr:
            expr = f"param({json.dumps(key)}) == {json.dumps(value)} ? ({alternate}) : ({expr})"
    return {MODE: "tiered_expr", EXPR: expr}


def export(rows, currency, config=None):
    entries = {e["model_name"]: e for e in config["entries"]} if config else {}
    report = {"currency": currency, "pricing": {}, "review": []}
    changes = []
    seen = set()
    for row in rows:
        name = row.get("model_name") or row["model"].split("/", 1)[-1]
        if not name.strip() or name in seen:
            raise ValueError("名称为空或重复，请明确指定目标模型 " + name)
        seen.add(name)
        try:
            if row["currency"] != currency:
                raise ValueError("目标币种不一致，不自动换汇")
            pricing = compile_price(row)
        except (ValueError, KeyError, ArithmeticError) as exc:
            report["review"].append({"model": name, "reason": str(exc)})
            continue
        report["pricing"][name] = pricing
        if config is not None:
            e = entries.get(name)
            if not e:
                report["review"].append(
                    {"model": name, "reason": "快照缺少目标模型，禁止猜测版本"}
                )
                continue
            if all(e["effective"].get(k) == v for k, v in pricing.items()):
                continue
            changes.append(
                {
                    "model_name": name,
                    "expected_version": e["version"],
                    "pricing": e["configured"] | pricing,
                }
            )
    if config is not None and not report["review"]:
        report["patch"] = {"changes": changes}
    return report
