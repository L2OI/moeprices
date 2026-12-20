"""Offline proportional selling prices derived from a single official catalog."""

from copy import deepcopy
from decimal import Decimal

from automatic import projected_rows
from collect import selected, source_key
from moeprices import WORK, SOURCES, write
from newapi_expr import amount, export


def model_id(row):
    return row.get("model_name") or row["model"].split("/", 1)[-1]


def scaled(row, target, reference):
    result = deepcopy(row)

    def visit(item):
        for rates in [item["base"], *(rule["replace"] for rule in item["rules"])]:
            for key, value in rates.items():
                original = Decimal(amount(value))
                value = (
                    target if original == reference else original * target / reference
                )
                rates[key] = format(value.normalize(), "f") if value else "0"
        if "variant" in item:
            visit(item["variant"][2])

    visit(result)
    return result


def calculate(args):
    provider = selected([args.provider])[0]
    key = source_key(provider)
    if key not in SOURCES:
        raise ValueError("未知厂商，请查看 sources.json")
    try:
        target = Decimal(args.price)
    except ArithmeticError:
        raise ValueError("目标价必须是正数") from None
    if not target.is_finite() or target <= 0:
        raise ValueError("目标价必须是正数")
    if args.only != "token" and args.basis != "input":
        raise ValueError("按张或按次直接指定目标单价，无需 --basis output")
    basis = args.basis if args.only == "token" else args.only
    original = SOURCES[key]["currency"]
    currency = args.currency or original
    rows, metadata = projected_rows(args, [provider], {})
    if not rows:
        raise ValueError(
            f"{key} 无可用的 {args.only} 报价，检查本地 sync 快照和计价单位。{metadata['review'][:1]}"
        )
    check = export(rows, original)
    metadata["review"].extend(check["review"])
    eligible = {model_id(r): r for r in rows if model_id(r) in check["pricing"]}
    options = {
        n: Decimal(r["base"][basis])
        for n, r in eligible.items()
        if basis in r["base"] and Decimal(r["base"][basis]) > 0
    }
    if not options:
        raise ValueError("找不到正数基准价")
    eligible = {n: r for n, r in eligible.items() if basis in r["base"]}
    anchor = args.anchor or min(options, key=lambda n: (options[n], n))
    if anchor not in options:
        raise ValueError("基准型号不在可用正价列表中，请填写完整型号")
    reference = options[anchor]
    selling = []
    models = {}
    for name, row in eligible.items():
        sale = scaled(row, target, reference)
        sale["currency"] = currency
        selling.append(sale)
        models[name] = {
            "official_base": row["base"],
            "relative_price": format(
                (Decimal(row["base"][basis]) / reference).normalize(), "f"
            ),
            "base": sale["base"],
            "rules": sale["rules"],
        }
        if "variant" in sale:
            param, expected, other = sale["variant"]
            models[name]["variant"] = dict(
                param=param, equals=expected, base=other["base"], rules=other["rules"]
            )
    report = export(selling, currency)
    report["review"].extend(metadata.pop("review"))
    report.update(
        metadata,
        kind="proportional-selling-price",
        models=models,
        source_currency=original,
        anchor={
            "model": anchor,
            "basis": basis,
            "unit": eligible[anchor]["unit"],
            "official": str(reference),
            "target": format(target, "f"),
            "factor": format((target / reference).normalize(), "f"),
        },
    )
    path = WORK / "calculator" / f"{key}-{args.only}-{currency}.json"
    write(path, report)
    print(
        f"{anchor} {basis} ({eligible[anchor]['unit']}) {original} {reference} → {currency} {target}  × {target / reference:.10g}"
    )
    print(
        "型号 | 原价/张 | 相对倍数 | 售价/张"
        if args.only == "image"
        else "型号 | 基准字段原价 | 相对倍数 | 售价"
        + (" | 输入 | 输出 | 缓存读" if args.only == "token" else "")
    )
    for name, info in sorted(
        models.items(), key=lambda x: (Decimal(x[1]["base"][basis]), x[0])
    ):
        base = info["base"]
        if args.only == "image":
            print(
                name,
                info["official_base"]["image"],
                f"{Decimal(info['relative_price']):.8g}×",
                f"{Decimal(base['image']):.8g}",
                sep=" | ",
            )
            continue
        print(
            name,
            info["official_base"][basis],
            info["relative_price"],
            base[basis],
            *(
                [base["input"], base.get("output", "-"), base.get("cache_read", "-")]
                if args.only == "token"
                else []
            ),
            sep=" | ",
        )
    print(
        "表达式",
        len(report["pricing"]),
        "跳过",
        len(report["skipped"]),
        "待核对",
        len(report["review"]),
        path,
    )
    if report["review"]:
        raise SystemExit(1)
