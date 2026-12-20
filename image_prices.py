"""First-party image output references, distinct from native token billing."""

import re
from decimal import Decimal

GUIDE = "https://developers.openai.com/api/docs/guides/image-generation"


def gpt_estimates(browser, rows):
    page = browser.new_page(locale="en-US")
    page.set_default_timeout(12000)
    try:
        page.goto(GUIDE, wait_until="domcontentloaded", timeout=45000)
        trigger = page.locator("[role=button]").filter(has_text="GPT-Image-2").first
        trigger.scroll_into_view_if_needed()
        group = page.get_by_role("group", name="Quality setting")
        panel = group.locator(
            'xpath=ancestor::*[.//input and contains(.,"Estimated image output cost")][1]'
        )
        page.wait_for_timeout(2000)
        for family in ["2.6", "2.5", "2"]:
            label = (
                "GPT-Image-"
                + family
                + (" (Sunburst and Flare)" if family != "2" else "")
            )
            if label not in trigger.inner_text() or family == "2":
                trigger.click()
                page.get_by_role("option", name=label, exact=True).click()
            if [i.input_value() for i in panel.locator("input").all()] != [
                "1024",
                "1024",
            ]:
                raise ValueError("官网默认图片尺寸发生变化")
            estimates = {}
            for q in ("low", "medium", "high", "xhigh", "max"):
                if family == "2" and q in ("xhigh", "max"):
                    continue
                btn = group.get_by_role("radio", name=q, exact=True)
                btn.click()
                page.wait_for_timeout(160)
                text = panel.inner_text()
                match = re.search(
                    r"Output tokens\s+([\d,]+)\s+Estimated image output cost\s+\$([\d.]+)",
                    text,
                )
                if not match or btn.get_attribute("aria-checked") != "true":
                    raise ValueError("未读取图片估算 " + text[:230])
                estimates[q] = {
                    "tokens": int(match[1].replace(",", "")),
                    "price": match[2],
                }
            for name, row in rows.items():
                if name == "gpt-image-" + family or name.startswith(
                    "gpt-image-" + family + "-"
                ):
                    for spec in estimates.values():
                        if abs(
                            Decimal(row["base"]["image_output"])
                            * spec["tokens"]
                            / 1000000
                            - Decimal(spec["price"])
                        ) > Decimal("0.000005"):
                            raise ValueError("估价与输出 Token 费率不符")
                    row["image_pricing"] = {
                        "kind": "official_estimate",
                        "size": "1024x1024",
                        "url": GUIDE,
                        "prices": {q: v["price"] for q, v in estimates.items()},
                        "tokens": {q: v["tokens"] for q, v in estimates.items()},
                    }
        if any(
            n.startswith("gpt-image-") and "image_pricing" not in r
            for n, r in rows.items()
        ):
            raise ValueError("未识别 GPT Image 系列")
    finally:
        page.close()


def gpt_rows(text, tables, usd, tariff):
    section = (
        text.split('id="image-generation"', 1)[1]
        .split("### Grouped Pricing Table data", 1)[1]
        .strip()
        .split("\n\n", 1)[0]
    )
    pairs = {}
    for r in tables(section):
        if r["Model"].startswith("gpt-image-"):
            pairs.setdefault(r["Model"], {})[r["Modality"]] = r
    if not pairs:
        raise ValueError("缺少 GPT Image 标准价格表")
    for name, pair in pairs.items():
        t, i = pair["Text"], pair["Image"]
        if t["Output"] != "-":
            raise ValueError("新增文字输出费率")
        base = dict(
            input=usd(t["Input"]),
            cache_read=usd(t["Cached input"]),
            image_input=usd(i["Input"]),
            image_output=usd(i["Output"]),
            image_cache_read=usd(i["Cached input"]),
        )
        yield name, tariff(name, base)


def gemini_row(name, section, grid, tariff):
    paid = next(
        i
        for i, h in enumerate(grid[0])
        if "Paid Tier" in h and "USD" in h and "1M" in h
    )
    inp = next(r[paid] for r in grid if r[0].startswith("Input price"))
    out = next(r[paid] for r in grid if r[0].startswith("Output price"))
    base = {"input": re.match(r"\$([\d.]+)", inp)[1]}
    if "per image" in out and "Equivalent" not in out:
        base["output"] = re.search(r"Text output is priced at \$([\d.]+)", section)[1]
        base["image_output"] = re.search(
            r"Image output is priced at \$([\d.]+)", section
        )[1]
        prices = {"1K": re.match(r"\$([\d.]+)", out)[1]}
    else:
        base["output"], base["image_output"] = re.match(
            r"\$([\d.]+) \(text and thinking\) \$([\d.]+) \(images\)", out
        ).groups()
        prices = {
            size: v
            for v, sizes in re.findall(
                r"\$([\d.]+) per ([\d.K/]+) (?:resolution )?image", out
            )
            for size in sizes.split("/")
        }
    if not prices:
        raise ValueError("缺少图片档位 " + name)
    return dict(
        tariff(name, base),
        image_pricing={"kind": "official_equivalent", "prices": prices},
    )
