"""Standard paid USD prices from first-party Markdown documents."""

import re
import image_prices
from html import unescape


def tables(text):
    header = None
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [x.strip().strip("`") for x in line.strip().strip("|").split("|")]
        if cells[0] in ("Model", "Model ID"):
            header = cells
        elif header and not re.fullmatch("[: -]+", cells[0]):
            if len(header) != len(cells):
                raise ValueError("价格表列数改变")
            yield dict(zip(header, cells))


def usd(cell):
    text = re.sub(r"<sup>\d+</sup>", "", cell)
    m = re.fullmatch(r"\$(\d+(?:\.\d+)?)(?:\s*/\s*MTok)?", text)
    if not m:
        raise ValueError("需核实价格 " + cell[:55])
    return m[1]


def tariff(name, base, rules=None, unit="million_tokens"):
    return dict(
        model_name=name,
        unit=unit,
        currency="USD",
        base=base,
        rules=rules or [],
        requires=[],
    )


def issue(raw, exc):
    return {"review": str(exc), "raw": raw}


def openai(text):
    yield from image_prices.gpt_rows(text, tables, usd, tariff)
    standard = text.split("### Standard pricing data", 1)[1]
    standard = re.split(r"(?m)^### |^<a id=|^Fast\s*$", standard, 1)[0]
    limit = re.search(r"up to ([\d,]+) input tokens", text)
    fields = {
        "input": "input",
        "output": "output",
        "cached input": "cache_read",
        "30m write": "cache_write_30m",
        "12h write": "cache_write_12h",
    }
    for record in tables(standard):
        name = record["Model"].split(" (")[0]
        try:
            base, long = {}, {}
            for col, cell in record.items():
                if col == "Model" or cell in ("-", "—"):
                    continue
                target = long if col.startswith("Long context ") else base
                field = re.sub(r"^(short|long) context ", "", col.lower())
                target[fields[field]] = usd(cell)
            rules = []
            if long:
                if not limit or long.keys() != base.keys():
                    raise ValueError("长上下文价格不完整")
                rules = [
                    dict(
                        when={"context": {"gt": int(limit[1].replace(",", ""))}},
                        replace=long,
                    )
                ]
            elif "Short context input" in record:
                raise ValueError("无长档报价，需核实上限")
            yield name, tariff(name, base, rules)
        except (KeyError, ValueError) as exc:
            yield name, issue(record, exc)


# Only known first-party IDs. New display names remain visible for review.
CLAUDE_IDS = {
    f"Claude {family} {version}": "claude-"
    + family.lower()
    + "-"
    + version.replace(".", "-")
    for family, versions in {
        "Fable": ["5.2", "5.1", "5"],
        "Mythos": ["5.2", "5.1", "5"],
        "Opus": ["5.6", "5.5", "5", "4.8", "4.7", "4.6"],
        "Sonnet": ["5.6", "5.5", "5", "4.6"],
        "Haiku": ["5.5"],
    }.items()
    for version in versions
}


def claude(text):
    section = text.split("## Model pricing", 1)[1]
    section = section[section.index("| Model |") :].split("\n\n", 1)[0]
    fields = {
        "Base input tokens": "input",
        "5m cache writes": "cache_write_5m",
        "1h cache writes": "cache_write_1h",
        "Cache hits and refreshes": "cache_read",
        "Output tokens": "output",
    }
    grouped = {}
    for record in tables(section):
        label = record["Model"]
        if "retired" not in label.lower():
            grouped.setdefault(label.split(" (")[0], []).append(record)
    for label, records in grouped.items():
        try:
            name = CLAUDE_IDS[label]
            rates = {}
            for record in records:
                if set(record) - {"Model"} != fields.keys():
                    raise ValueError("缓存表头变化")
                suffix = record["Model"][len(label) :].strip()
                if suffix.startswith("([limited availability]"):
                    suffix = ""
                suffix = re.sub(
                    r"for prompts (up to|over) ([\d,]+) tokens",
                    lambda m: ("≤" if m[1] == "up to" else ">") + m[2] + " input",
                    suffix,
                )
                if suffix in rates:
                    raise ValueError("档位重复")
                rates[suffix] = {k: usd(record[h]) for h, k in fields.items()}
            if list(rates) == [""]:
                yield name, tariff(name, rates[""])
                continue
            short = next((s for s in rates if s.startswith("(≤")), "")
            match = re.fullmatch(r"\(≤([\d,]+) input\)", short)
            if not match or len(rates) != 2:
                raise ValueError("未识别阶梯")
            cutoff = int(match[1].replace(",", ""))
            yield (
                name,
                tariff(
                    name,
                    rates[short],
                    [
                        dict(
                            when={"context": {"gt": cutoff}},
                            replace=rates[short.replace("≤", ">")],
                        )
                    ],
                ),
            )
        except (KeyError, ValueError) as exc:
            yield label, issue(records, "核对官方 ID 或档位 " + str(exc))


def grok(text):
    grouped = {}
    for record in tables(
        text.split("### Text API Pricing", 1)[1].split("### Voice Pricing")[0]
    ):
        name = record["Model"].split(" (")[0]
        if name.startswith("grok-"):
            grouped.setdefault(name, []).append(record)
    for name, records in grouped.items():
        try:
            if "Cost" in records[0]:
                value, unit = map(str.strip, records[0]["Cost"].split("/"))
                if unit != "image":
                    raise ValueError("按秒或其他单位，需核实用量")
                yield name, tariff(name, {"image": usd(value)}, unit="image")
                continue
            tiers = {}
            for row in records:
                suffix = row["Model"][len(name) :].strip()
                rates = {
                    k: usd(row[h + " / 1M tokens"])
                    for h, k in [
                        ("Input", "input"),
                        ("Cached input", "cache_read"),
                        ("Output", "output"),
                    ]
                }
                tiers[suffix] = rates
            if list(tiers) == [""]:
                yield name, tariff(name, tiers[""])
                continue
            first = next((s for s in tiers if s.startswith("(< ")), "")
            match = re.fullmatch(r"\(< (\d+)([kK]?) prompt tokens\)", first)
            if not match or len(tiers) != 2:
                raise ValueError("长短档边界不全")
            cutoff = int(match[1]) * (1000 if match[2] else 1)
            yield (
                name,
                tariff(
                    name,
                    tiers[first],
                    [
                        dict(
                            when={"context": {"gte": cutoff}},
                            replace=tiers[first.replace("<", "≥")],
                        )
                    ],
                ),
            )
        except (ValueError, KeyError) as exc:
            yield name, issue(records, exc)


def gemini(text):
    for section in re.split(r"(?m)^## ", text)[1:]:
        ident = re.search(r"`(gemini-[\w.-]+)`", section[:500])
        if not ident:
            continue
        name = ident[1]
        standard = re.search(
            r"(?m)^Standard\s*<table[^>]*>(.*?)</table>", section, re.S
        )
        if not standard:
            yield name, issue(section[:100], "未定位 Standard 表")
            continue
        grid = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", standard[1], re.S):
            grid.append(
                [
                    " ".join(unescape(re.sub(r"</?[A-Za-z][^>]*>", " ", cell)).split())
                    for cell in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, re.S)
                ]
            )
        try:
            if name.endswith("-image") or name.startswith("gemini-nano-banana"):
                yield name, image_prices.gemini_row(name, section, grid, tariff)
                continue
            paid = next(
                i
                for i, h in enumerate(grid[0])
                if "Paid Tier" in h and "1M" in h and "USD" in h
            )
            rates, long, extra = {}, {}, {}
            for row in grid[1:]:
                for label, k in [
                    ("Input price", "input"),
                    ("Output price", "output"),
                    ("Context caching price", "cache_read"),
                ]:
                    if row[0].startswith(label):
                        if k in rates:
                            raise ValueError("重复价格维度")
                        cell = row[paid].split(" Implicit caching only")[0]
                        storage = re.search(
                            r" (\$[0-9.]+ / 1,000,000 tokens per hour \(storage price\))$",
                            cell,
                        )
                        if storage:
                            extra["storage"] = storage[1]
                            cell = cell[: storage.start()]
                        tier = re.fullmatch(
                            r"(\$[0-9.]+), prompts <= 200k(?: tokens)? (\$[0-9.]+), prompts > 200k(?: tokens)?",
                            cell,
                        )
                        if tier:
                            rates[k] = usd(tier[1])
                            long[k] = usd(tier[2])
                        else:
                            rates[k] = usd(cell)
            if not {"input", "output"} <= rates.keys():
                raise ValueError("缺少标准输入输出")
            if long and rates.keys() != long.keys():
                raise ValueError("长上下文列不全")
            result = tariff(
                name,
                rates,
                [dict(when={"context": {"gt": 200000}}, replace=long)] if long else [],
            )
            if extra:
                result["excluded_services"] = extra
            yield name, result
        except (StopIteration, IndexError, ValueError) as exc:
            yield name, issue(grid, "多模态、阶梯或单位待核实 " + str(exc))


PARSERS = {"openai": openai, "claude": claude, "gemini": gemini, "grok": grok}


def parse(provider, raw):
    rows = {}
    for name, row in PARSERS[provider](raw.decode("utf-8-sig").replace("\r\n", "\n")):
        if name in rows and rows[name] != row:
            row = issue([rows[name], row], "重复型号存在不同报价")
        rows[name] = row
    if not rows:
        raise ValueError("原厂文档没有匹配的价格表")
    return rows


def visible_text(page):
    page = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S)
    return " ".join(unescape(re.sub("<[^>]+>", " ", page)).split())


def meta(text):
    for name, price in re.findall(
        r"(muse-image-[\d.]+) \$([\d.]+)/image", visible_text(text)
    ):
        yield name, tariff(name, {"image": price}, unit="image")


def microsoft(text):
    import json

    for table in re.findall(r"<table\b.*?</table>", text, re.S):
        if "Output (Per 1M tokens)" not in table:
            continue
        for model, body in re.findall(
            r"<td>(MAI-Image-[\d.]+ Flash) Global</td>(.*?)</tr>", table, re.S
        ):
            name = model.lower().replace(" ", "-")
            text_in, image_in, image_out = [
                str(json.loads(v)["regional"]["us-east"])
                for v in re.findall(r"data-amount='([^']+)'", body)
            ]
            yield (
                name,
                tariff(
                    name,
                    dict(input=text_in, image_input=image_in, image_output=image_out),
                ),
            )


def recraft(text):
    section = text.split("## Image editing models")[0]
    section = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", section)
    for row in tables(section):
        if row["Model"].startswith("V"):
            name = "recraft-" + row["Model"].lower().replace(" ", "-")
            yield (
                name,
                tariff(
                    name, {"image": usd(row["Price"].removeprefix("\\"))}, unit="image"
                ),
            )


def krea(text):
    for variant, endpoint in re.findall(
        r"\| \*\*(\w+)\*\* \| `POST /generate/image/krea/krea-2/([\w-]+)`", text
    ):
        line = next(
            l for l in text.splitlines() if l.startswith(f"| **{variant}** | \\$")
        )
        rates = [usd(c.strip().removeprefix("\\")) for c in line.split("|")[2:-1]]
        yield (
            "krea-2-" + endpoint,
            issue(
                dict(zip(("text", "style", "moodboard"), rates, strict=True)),
                "美元/张，情绪板与风格同时使用时按情绪板计价",
            ),
        )


def ideogram(text):
    groups = {}
    for row in re.findall(r'<tr class="pricing-catalog-offering".*?</tr>', text, re.S):
        match = re.search(
            r"<span>((?:Ideogram [\d.]+a?|P-Image Ideogram)[^<]*)</span><code>([^<]+)</code>",
            row,
        )
        if match:
            label, path = match.groups()
            model = re.match(r"Ideogram [\d.]+a?|P-Image Ideogram", label)[0]
            price = re.search(r'data-pricing-price="US \$([\d.]+)"', row)
            if price:
                groups.setdefault(model.lower().replace(" ", "-"), []).append(
                    dict(option=label, endpoint=path, usd=price[1])
                )
    for name, options in groups.items():
        yield name, issue(options, "按接口、质量和尺寸分档，保留各档美元报价")


def bfl(text):
    page = visible_text(text)
    for variant, first, extra, ref in re.findall(
        r"FLUX\.2 \[(\w+\](?: [49]B)?) 1st MP \$([\d.]+) Add'l MP \$([\d.]+) Ref img \$([\d.]+) /MP",
        page,
    ):
        name = "flux-2-" + variant.replace("]", "").lower().replace(" ", "-")
        yield (
            name,
            issue(
                dict(first_mp=first, additional_mp=extra, reference_mp=ref),
                "美元/百万像素，首档、增量和参考图分开计费",
            ),
        )
    for model, grid in re.findall(
        r"(FLUX 3 Image(?: Klein)?) ((?:(?:768 × 768|[\d.]+K) \$[\d.]+ /img )+)", page
    ):
        yield (
            model.lower().replace(" ", "-"),
            issue(
                dict(re.findall(r"(768 × 768|[\d.]+K) \$([\d.]+) /img", grid)),
                "美元/张，按输出分辨率分档",
            ),
        )


def pruna(text):
    models, prices = (
        visible_text(text)
        .split("Model Model ", 1)[1]
        .split(" Price from Price from ", 1)
    )
    names = re.findall(r"(P-[\w-]+(?: LoRA| Trainer)?) \1(?= |$)", models)
    # The responsive layout repeats the two-part try-on rate.
    rates = re.split(r"(?<!&) (?=\$)", prices.split(" Inference Providers", 1)[0])
    rates = [
        rate
        for i, rate in enumerate(rates)
        if not ("first garment" in rate and i and rate == rates[i - 1])
    ]
    for name, rate in zip(names, rates, strict=True):
        if name in ("P-Image", "P-Image-2", "P-Image-Edit"):
            yield (
                name.lower(),
                issue(rate, "原厂按输出图片公布起价，需核实适用条件"),
            )


PARSERS.update(
    bfl=bfl,
    ideogram=ideogram,
    krea=krea,
    recraft=recraft,
    pruna=pruna,
    meta=meta,
    microsoft=microsoft,
)
