"""MoePrices: read-only collection, review diff and local catalog build."""

import argparse
import difflib
import hashlib
import json
import os
import re
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, ProxyHandler, build_opener

import deepseek

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
LIMIT = 64 << 20
SOURCES = json.loads((ROOT / "sources.json").read_text(encoding="utf8"))


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def render(value):
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        + "\n"
    )


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(render(value), encoding="utf8", newline="\n")
    tmp.replace(path)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def download(name, url_key="url"):
    src = SOURCES[name]
    proxy = os.getenv("MOEPRICES_PROXY", "http://127.0.0.1:10808")
    opener = build_opener(ProxyHandler({"https": proxy} if proxy else {}))
    req = Request(
        src[url_key],
        headers={"User-Agent": "MoePrices/1.0", "Accept-Encoding": "identity"},
    )
    with opener.open(req, timeout=35) as response:
        raw = response.read(LIMIT + 1)
    if len(raw) > LIMIT or not raw:
        raise ValueError("来源为空或超过 64 MiB，保留旧快照")
    return raw


def snapshot(name, raw, url_key="url"):
    src = SOURCES[name]
    sha = digest(raw)
    path = WORK / name / sha
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(raw)
    evidence = {
        "source": name,
        "url": src[url_key],
        "sha256": sha,
        "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return evidence


def fetch(name):
    src = SOURCES[name]
    if src["adapter"] in ("table", "usd"):
        from collect import sync

        return sync([name], False)
    raw = download(name)
    evidence = snapshot(name, raw)
    sha = evidence["sha256"]
    path = WORK / name / sha
    if src["adapter"] == "deepseek":
        models = list(deepseek.parse(raw))
        for m in models:
            m.update(
                currency=src["currency"],
                region=src["region"],
                evidence=evidence,
                effective_from=None,
            )
        validate(models)
        write(WORK / name / "candidate.json", models)
        print(name, len(models), "个候选")
    old = path.parent / "latest.json"
    print("原文未变" if old.exists() and read(old)["sha256"] == sha else "新快照", path)
    write(old, evidence)


def due(collect):
    for key, src in SOURCES.items():
        latest = WORK / key / "latest.json"
        if latest.exists():
            checked = datetime.fromisoformat(read(latest)["observed_at"])
            if datetime.now(timezone.utc) < checked + timedelta(
                hours=src["interval_hours"]
            ):
                continue
        print(key, src["adapter"], src["url"])
        if collect and src["adapter"] != "manual":
            fetch(key)


def validate(models):
    ids = set()
    if not models:
        raise ValueError("空目录不能发布")
    for m in models:
        vendor, release = m["model"].split("/", 1)
        if not vendor or not release or not m["region"]:
            raise ValueError("模型和区域不能为空")
        for name in [release, *m["aliases"]]:
            key = (vendor, name, m["region"])
            if not name or key in ids:
                raise ValueError(f"模型或别名重复：{key}")
            ids.add(key)
        e = m["evidence"]
        source = SOURCES[e["source"]]
        if e["url"] != source["url"] or not re.fullmatch("[0-9a-f]{64}", e["sha256"]):
            raise ValueError("缺少官方来源证据")
        if datetime.fromisoformat(e["observed_at"]).tzinfo is None:
            raise ValueError("采集时间必须含时区")
        if not m["coverage"] or not isinstance(m["requires"], list):
            raise ValueError("缺少计价范围或依赖声明")
        if (
            m["effective_from"]
            and not datetime.fromisoformat(m["effective_from"]).tzinfo
        ):
            raise ValueError("生效时间必须含时区")
        if m["currency"] != source["currency"] or m["region"] != source["region"]:
            raise ValueError("原币或区域与来源不一致")
        fields = {
            "million_tokens": {"input", "output"},
            "image": {"image"},
            "second": {"second"},
            "request": {"request"},
        }[m["unit"]]
        if not fields.issubset(m["base"]):
            raise ValueError("基准价格不完整")
        for rates in [m["base"], *(r["replace"] for r in m["rules"])]:
            for k, v in rates.items():
                if (
                    not isinstance(v, str)
                    or not Decimal(v).is_finite()
                    or Decimal(v) < 0
                ):
                    raise ValueError(f"无效金额 {k}={v}")
        for rule in m["rules"]:
            if (
                not rule["when"]
                or not rule["replace"]
                or set(rule["replace"]) - set(m["base"])
            ):
                raise ValueError("未声明条件或计价维度")
        if source["adapter"] == "deepseek" and (
            len(m["rules"]) != 1
            or m["rules"][0]["when"] != deepseek.SCHEDULE
            or set(m["rules"][0]["replace"]) != {"input", "output", "cache_read"}
            or "CN-holiday-calendar" not in m["requires"]
        ):
            raise ValueError("DeepSeek 峰谷规则不完整")


def diff(name):
    old = ROOT / "prices" / (name + ".json")
    new = read(WORK / name / "candidate.json")

    def normalized(rows):
        return render(
            {m["model"]: {k: v for k, v in m.items() if k != "evidence"} for m in rows}
        ).splitlines()

    delta = difflib.unified_diff(
        normalized(read(old) if old.exists() else []),
        normalized(new),
        "baseline",
        "candidate",
        lineterm="",
    )
    print("\n".join(delta) or "价格、版本和条件均未变化")


def build():
    rows = []
    for p in sorted((ROOT / "prices").glob("*.json")):
        batch = read(p)
        if not batch or any(m["evidence"]["source"] != p.stem for m in batch):
            raise ValueError(f"{p.name} 来源键不匹配或缺少记录")
        rows.extend(batch)
    validate(rows)
    catalog = {
        "schema": "moeprices/v1",
        "models": sorted(rows, key=lambda m: (m["model"], m["region"])),
    }
    sha = digest(render(catalog).encode())
    write(ROOT / "dist" / "versions" / f"{sha}.json", catalog)
    write(ROOT / "dist" / "catalog.json", catalog)
    print(len(rows), "条，版本", sha)


if __name__ == "__main__":
    import sys

    sys.modules["moeprices"] = sys.modules[__name__]
    cli = argparse.ArgumentParser(description=__doc__)
    cmds = cli.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "diff"):
        cmds.add_parser(name).add_argument("source", choices=list(SOURCES))
    cmds.add_parser("due").add_argument("--fetch", action="store_true")
    cmds.add_parser("build")
    sync_cmd = cmds.add_parser("sync")
    sync_cmd.add_argument("providers", nargs="*")
    sync_cmd.add_argument("--due", action="store_true")
    expr = cmds.add_parser("expr")
    expr.add_argument("input", type=Path)
    expr.add_argument("--currency", choices=["CNY", "USD"], required=True)
    expr.add_argument("--snapshot", type=Path)
    auto = cmds.add_parser("auto", help="采集并生成 NewAPI 表达式")
    auto.add_argument("providers", nargs="*")
    source = auto.add_mutually_exclusive_group()
    source.add_argument("--offline", action="store_true")
    source.add_argument("--due", action="store_true")
    auto.add_argument("--snapshot", type=Path)
    auto.add_argument("--profile", choices=["newapi", "strict"], default="newapi")
    calc = cmds.add_parser(
        "calc", help="默认按厂商最低输出图单价等比定价，仅读本地观察"
    )
    calc.add_argument("provider")
    calc.add_argument("price", help="最低售价，默认每张输出图")
    calc.add_argument("--anchor", help="手动指定基准模型，默认取最低正单价")
    calc.add_argument("--basis", choices=["input", "output"], default="input")
    calc.add_argument(
        "--currency", choices=["CNY", "USD"], help="目标售价币种，默认沿用原币"
    )
    calc.set_defaults(profile="newapi")
    for command in (auto, calc):
        command.add_argument(
            "--quality",
            choices=["low", "medium", "high", "xhigh", "max"],
            default="medium",
        )
        command.add_argument(
            "--resolution", choices=["0.5K", "1K", "2K", "4K", "8K"], default="1K"
        )
        command.add_argument("--only", choices=["token", "image", "request"])
        command.add_argument(
            "--qwen-cache", choices=["implicit", "explicit", "off"], default="implicit"
        )
        command.add_argument(
            "--thinking", choices=["request", "on", "off"], default="request"
        )
        command.add_argument(
            "--openai-write",
            choices=["split", "request", "30m", "12h", "off"],
            default="split",
        )
        command.add_argument("--glm-k", choices=[1000, 1024], type=int, default=1024)
    calc.set_defaults(only="image")
    args = cli.parse_args()
    if args.cmd == "calc":
        from calculator import calculate

        try:
            calculate(args)
        except (ValueError, ArithmeticError) as exc:
            cli.error(str(exc))
    elif args.cmd == "auto":
        from automatic import generate

        generate(args)
    elif args.cmd == "expr":
        from newapi_expr import export

        rows = read(args.input)
        if isinstance(rows, dict):
            rows = rows["models"]
        config = read(args.snapshot) if args.snapshot else None
        if config is not None:
            config = config.get("data", config)
        report = export(rows, args.currency, config)
        print(render(report), end="")
        if report["review"]:
            raise SystemExit(1)
    elif args.cmd == "sync":
        from collect import sync

        sync(args.providers, args.due)
    elif args.cmd == "fetch":
        fetch(args.source)
    elif args.cmd == "diff":
        diff(args.source)
    elif args.cmd == "due":
        due(args.fetch)
    else:
        build()
