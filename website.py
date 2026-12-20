"""Stage local observations, then build the website solely from Git-tracked catalogs."""

import argparse
import shutil
from datetime import datetime
from types import SimpleNamespace

from automatic import projected_rows
from collect import selected, source_key
from moeprices import ROOT, SOURCES, read, write, digest, render
from newapi_expr import compile_price, EXPR

CAT = ROOT / "catalog"
OUT = ROOT / "dist" / "site"


def stage(providers):
    options = SimpleNamespace(
        profile="newapi",
        only=None,
        thinking="request",
        qwen_cache="implicit",
        openai_write="request",
        glm_k=1024,
    )
    changes = []
    for provider in selected(providers):
        key = source_key(provider)
        src = SOURCES[key]
        rows, meta = projected_rows(options, [provider], {})
        if meta["review"] or not rows:
            raise ValueError(f"{key}: {meta['review'] or '没有可发布报价'}")
        models = {}
        for row in rows:
            name = row.get("model_name") or row["model"].split("/", 1)[-1]
            if name in models or row["currency"] != src["currency"]:
                raise ValueError(name)
            compile_price(row)
            item = {
                k: row[k]
                for k in (
                    "base",
                    "unit",
                    "rules",
                    "variant",
                    "requires",
                    "image_pricing",
                )
                if k in row
            }
            item["notes"] = meta["assumptions"].get(name, [])
            if name in meta["promotions"]:
                item["promotion"] = meta["promotions"][name]
            if name in meta["excluded_services"]:
                item["excluded_services"] = meta["excluded_services"][name]
            models[name] = item
        path = CAT / f"{key}.json"
        previous = read(path)["models"] if path.exists() else {}
        missing = previous.keys() - models.keys()
        if missing:
            raise ValueError(f"{key} 缺少 {sorted(missing)}，先核对下架或解析变化")
        changes.append(
            (
                path,
                dict(
                    source=key,
                    region=src["region"],
                    currency=src["currency"],
                    evidence=meta["evidence"][key],
                    models=models,
                ),
            )
        )
    for path, data in changes:
        write(path, data)
        print(path.name, len(data["models"]))


def build(catalog_dir=CAT, output=OUT):
    catalogs = []
    feeds = {"CNY": {}, "USD": {}}
    for key, src in SOURCES.items():
        item = read(catalog_dir / f"{key}.json")
        e = item["evidence"]
        if (
            not item["models"]
            or item["source"] != key
            or e["source"] != key
            or e["url"] != src["url"]
            or any(item[k] != src[k] for k in ("region", "currency"))
        ):
            raise ValueError("来源或币种不匹配 " + key)
        if datetime.fromisoformat(e["observed_at"]).tzinfo is None:
            raise ValueError(key)
        expressions = feeds[item["currency"]]
        for name, row in item["models"].items():
            if not name.strip() or name in expressions:
                raise ValueError("重复或空名称 " + name)
            if row.get("image_pricing") or row["unit"] == "image":
                row["capabilities"] = ["image_generation"]
            expressions[name] = compile_price(row)[EXPR]
            row["expression"] = expressions[name]
        catalogs.append(item)
    version = digest(render(catalogs).encode())[:16]
    shutil.copytree(ROOT / "site", output, dirs_exist_ok=True)
    write(output / "catalog.json", dict(version=version, providers=catalogs))
    images = {
        name: dict(
            currency=item["currency"],
            source=item["source"],
            **row.get(
                "image_pricing",
                {"kind": "fixed", "prices": {"standard": row["base"].get("image")}},
            ),
        )
        for item in catalogs
        for name, row in item["models"].items()
        if "image_generation" in row.get("capabilities", [])
    }
    write(output / "api" / "images.json", dict(version=version, images=images))
    for currency, exprs in feeds.items():
        write(
            output / "api" / f"{currency.lower()}.json",
            dict(
                success=True,
                version=version,
                currency=currency,
                data=dict(
                    billing_expr=exprs, billing_mode=dict.fromkeys(exprs, "tiered_expr")
                ),
            ),
        )
        print(currency, len(exprs), version)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("stage").add_argument("providers", nargs="*")
    commands.add_parser("build")
    args = parser.parse_args()
    if args.cmd == "stage":
        stage(args.providers)
    else:
        build()
