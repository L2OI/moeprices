"""Local price-table monitor. Only sync explicitly requested sources."""

import os
import gzip
import html
import re
from datetime import datetime, timedelta, timezone

import deepseek
import global_prices
from moeprices import SOURCES, WORK, download, read, snapshot, validate, write

PATTERNS = {
    "tencent": r"^(?:hy[-34]|hunyuan-)",
    "zhipu": r"^(?:chat)?glm[-\d]",
    "kimi": r"^kimi[- ]?k\d",
    "mimo": r"^mimo-v",
    "minimax": r"^minimax-",
    "qwen": r"^qwen",
    "ming": r"^ming-image-",
    "seedream": r"^(?:doubao[- ])?seedream",
}

# Capture rendered cells and the nearest section label, including merged rows.
TABLES = r"""() => Array.from(document.querySelectorAll('table,[role=table]')).map(t => {
  const clean = x => x.replace(/[\u200b\ufeff]/g,'').replace(/\s+/g,' ').trim();
  let node=t, label='';
  while(node && !label){
    let prev=node.previousElementSibling;
    while(prev && !label){
      if(prev.querySelector('table') || prev.matches('table')) break;
      label=clean(prev.innerText || '').slice(-220);
      prev=prev.previousElementSibling;
    }
    node=node.parentElement;
  }
  const grid=[];
  [...t.querySelectorAll('tr,[role=row]')].forEach((row,i)=>{
    grid[i] ??= [];
    let j=0;
    for(const cell of row.children){
      while(grid[i][j] !== undefined) j++;
      for(let y=i;y<i+(cell.rowSpan||1);y++){
        grid[y] ??= [];
        for(let x=j;x<j+(cell.colSpan||1);x++) grid[y][x]=clean(cell.innerText);
      }
      j+=cell.colSpan||1;
    }
  });
  return [label,grid];
}).filter((_,i)=>document.querySelectorAll('table,[role=table]')[i].getClientRects().length)"""


def rendered(browser, name):
    page = browser.new_page(locale="zh-CN")
    try:
        page.goto(SOURCES[name]["url"], wait_until="domcontentloaded", timeout=45000)
        page.locator("table, [role=table]").filter(
            has_text=re.compile(PATTERNS[name[:-3]][1:], re.I)
        ).first.wait_for(timeout=20000)
        return page.content().encode(), page.evaluate(TABLES)
    finally:
        page.close()


def ming(text):
    name = "ming-image-0.1-design"
    section = " ".join(text.split()).split(name, 1)[-1].split("按张单价", 1)[0]
    rates = {}
    for field, label in (
        ("input", "文本输入"),
        ("image_input", "图片输入"),
        ("image_output", "图片输出"),
    ):
        match = re.search(
            label + r"\s*[：:]?\s*(\d+(?:\.\d+)?)\s*元\s*/\s*百万\s*Tokens?",
            section,
            re.I,
        )
        if not match or name not in text:
            raise ValueError("明图公告缺少百万 Token 单价：" + label)
        rates[field] = match[1]
    return {
        name: global_prices.issue(
            rates, "人民币/百万 Token，文本与图片分计，按张价格仅为估算"
        )
    }


def ming_page(browser, name):
    page = browser.new_page(locale="zh-CN")
    try:
        page.goto(SOURCES[name]["url"], wait_until="domcontentloaded", timeout=45000)
        page.get_by_text("图片输出", exact=False).first.wait_for(timeout=20000)
        return page.content().encode(), ming(page.locator("body").inner_text())
    finally:
        page.close()


def tencent(raw):
    text = (gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw).decode()
    section = text.split("在线推理场景")
    section = next(s for s in section if "广州" in s and "<table" in s and "Hy4" in s)
    before, table = section.split("<table", 1)
    if not re.search(
        r"tse-tabs__item is-active[^>]*>[^<]*<div[^>]*><div[^>]*>广州", before[-1500:]
    ):
        raise ValueError("缺少广州在线推理价格表")
    note = " ".join(re.sub("<[^>]*>", " ", before).split())
    table = table.split("</table>", 1)[0]
    grid = [
        [
            " ".join(html.unescape(re.sub("<[^>]*>", " ", c)).split())
            for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", r, re.S)
        ]
        for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.S)
    ]
    if (
        len(grid[0]) != 9
        or not all(
            k in c
            for k, c in zip(
                [
                    "模型名称",
                    "model",
                    "条件",
                    "峰谷",
                    "推理输入",
                    "推理输出",
                    "缓存命中",
                    "5min",
                    "1h",
                ],
                grid[0],
            )
        )
        or "元/百万" not in grid[0][4]
    ):
        raise ValueError("混元表头改变")
    rows = {}
    for cells in grid[1:]:
        if len(cells) < 2 or not re.match(PATTERNS["tencent"], cells[1]):
            continue
        if len(cells) != 9 or cells[2:4] != ["-", "-"]:
            raise ValueError("混元新增阶梯条件")
        base = {
            k: v
            for k, v in zip(
                ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h"],
                cells[4:],
            )
            if v != "-"
        }
        for name in cells[1].split():
            if not re.fullmatch(r"(hy|hunyuan)[a-z0-9-]+", name):
                raise ValueError("未知混元调用名")
            rows[name] = dict(
                model_name=name,
                unit="million_tokens",
                currency="CNY",
                base=base,
                requires=[],
                rules=[],
            )
            if name == "hy4" and "限时折扣" in note:
                rows[name]["promotion"] = note.split("DeepSeek")[0][-280:]
    if not rows:
        raise ValueError("无混元价格")
    return rows


def markdown(raw):
    section = raw.decode().split("### 官方模型", 1)[1].split("\n#", 1)[0]
    rows = [
        [x.strip().replace("**", "") for x in line.strip("|").split("|")]
        for line in section.splitlines()
        if line.startswith("|")
    ]
    return [("官方模型", rows[:1] + rows[2:])]


def extract(provider, tables):
    result = {}
    for label, grid in tables:
        if not grid:
            continue
        if provider == "mimo" and not any(
            "¥" in "".join(row) or "￥" in "".join(row) for row in grid
        ):
            continue
        if provider == "qwen" and not re.search(
            r"华北\s*2[（(]北京[）)]|^北京$", label
        ):
            continue
        headers = []
        started = False
        for cells in grid:
            cells = [c or "" for c in cells]
            compact = "".join(cells).replace(" ", "")
            if (
                not started
                and re.search("模型|单价|输入|输出|价格|缓存", compact)
                and not any(re.match(PATTERNS[provider], c, re.I) for c in cells)
            ):
                headers.append(cells)
                continue
            model = next(
                (c for c in cells if re.match(PATTERNS[provider], c, re.I)), None
            )
            if not model:
                continue
            started = True
            head = "".join(sum(headers, []))
            if not re.search("输入|输出|价格|单价|缓存", head):
                continue
            if (
                "$" in compact
                or "美元" in head + compact
                or "海外定价" in label
                or not re.search("人民币|(?<!美)元|¥|￥|CNY", head + compact + label)
            ):
                continue
            if not any(re.search(r"\d|免费", c) for c in cells if c != model):
                continue
            key = model.split()[0] if provider == "qwen" else model
            record = {"section": label, "headers": headers, "cells": cells}
            rows = result.setdefault(key, [])
            if record not in rows:
                rows.append(record)
    if not result:
        raise ValueError("未找到匹配的人民币价格表，请检查地区、表头和渲染方式")
    return result


def save(name, raw, rows, cache=None):
    folder = WORK / name
    evidence = snapshot(name, raw)
    if cache is not None:
        evidence["cache"] = snapshot(name, cache, "cache_url")
    past = folder / "observations.json"
    old = read(past)["rows"] if past.exists() else {}
    changed = {
        k: {"before": old.get(k), "after": rows.get(k)}
        for k in sorted(old.keys() | rows.keys())
        if old.get(k) != rows.get(k)
    }
    if name == "deepseek-cn":
        models = [
            dict(m, evidence=evidence, region="CN", currency="CNY", effective_from=None)
            for m in rows.values()
        ]
        validate(models)
        write(folder / "candidate.json", models)
    if changed:
        write(folder / "changes.json", {"evidence": evidence, "changes": changed})
        print(
            name,
            "首次" if not old else "变化",
            len(changed),
            ", ".join(list(changed)[:5])[:140],
        )
    write(
        folder / "summary.json",
        {"observed_at": evidence["observed_at"], "changed": list(changed)},
    )
    write(past, {"evidence": evidence, "rows": rows})
    write(folder / "latest.json", evidence)


def source_key(provider):
    return provider + ("-global" if provider in global_prices.PARSERS else "-cn")


def selected(providers):
    keys = [p.removesuffix("-cn").removesuffix("-global") for p in providers] or [
        "deepseek",
        *PATTERNS,
        *global_prices.PARSERS,
    ]
    return list(
        dict.fromkeys({"glm": "zhipu", "hunyuan": "tencent"}.get(k, k) for k in keys)
    )


def sync(providers, due, *, report_errors=False):
    browser = driver = None
    failures = {}
    try:
        for provider in selected(providers):
            name = source_key(provider)
            try:
                if provider not in ("deepseek", *PATTERNS, *global_prices.PARSERS):
                    raise ValueError("不支持的来源")
                last = WORK / name / "observations.json"
                if due and last.exists():
                    checked = datetime.fromisoformat(
                        read(last)["evidence"]["observed_at"]
                    )
                    if datetime.now(timezone.utc) < checked + timedelta(
                        hours=SOURCES[name]["interval_hours"]
                    ):
                        continue
                if provider in (
                    "openai",
                    "kimi",
                    "qwen",
                    "zhipu",
                    "seedream",
                    "mimo",
                    "ming",
                ):
                    if not browser:
                        from playwright.sync_api import sync_playwright

                        driver = driver or sync_playwright().start()
                        proxy = os.getenv("MOEPRICES_PROXY", "http://127.0.0.1:10808")
                        browser = driver.chromium.launch(
                            proxy={"server": proxy} if proxy else None
                        )
                if provider in global_prices.PARSERS:
                    raw = download(name)
                    rows = global_prices.parse(provider, raw)
                    if provider == "openai":
                        from image_prices import gpt_estimates

                        gpt_estimates(browser, rows)
                elif provider == "deepseek":
                    raw = download(name)
                    rows = {m["model"]: m for m in deepseek.parse(raw)}
                elif provider == "ming":
                    raw, rows = ming_page(browser, name)
                elif provider == "tencent":
                    raw = download(name)
                    rows = tencent(raw)
                elif provider == "minimax":
                    raw = download(name)
                    rows = extract(provider, markdown(raw))
                else:
                    raw, tables = rendered(browser, name)
                    rows = extract(provider, tables)
                cache = download(name, "cache_url") if provider == "qwen" else None
                save(name, raw, rows, cache)
            except Exception as exc:
                failures[name] = str(exc).partition("\n")[0][:160]
                print(name, "失败", failures[name])
    finally:
        if browser:
            browser.close()
        if driver:
            driver.stop()
    if report_errors:
        return failures
    if failures:
        raise SystemExit(1)
