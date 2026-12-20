"""DeepSeek CN tariff adapter. Parse table columns together, never infer a release from a suffix."""

from decimal import Decimal
from html.parser import HTMLParser


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cell = None
        self.footnote = False
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self.cell = []
        elif tag == "sup":
            self.footnote = True

    def handle_data(self, data):
        self.text.append(data)
        if self.cell is not None and not self.footnote:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag == "sup":
            self.footnote = False
        elif tag in ("td", "th"):
            self.rows[-1].append("".join(self.cell).strip())
            self.cell = None


SCHEDULE = {
    "timezone": "Asia/Shanghai",
    "weekdays": [1, 2, 3, 4, 5],
    "windows": [["09:00", "12:00"], ["14:00", "18:00"]],
    "exclude_holidays": "CN",
}
FIELDS = {
    "百万tokens输入（缓存命中）": "cache_read",
    "百万tokens输入（缓存未命中）": "input",
    "百万tokens输出": "output",
}


def parse(raw):
    page = Table()
    page.feed(raw.decode("utf8"))
    if (
        "北京时间周一至周五（不含中国法定节假日）9:00-12:00、14:00-18:00为高峰时段"
        not in "".join("".join(page.text).split())
    ):
        raise ValueError("官网时段说明发生变化，需复核")
    rows = {}
    metric = None
    for row in page.rows:
        if not row:
            continue
        if row[0] in ("模型", "模型版本"):
            if row[0] in rows:
                raise ValueError("存在多张模型表，需复核")
            rows[row[0]] = row[1:]
        for i, cell in enumerate(row):
            if cell in FIELDS:
                metric = FIELDS[cell]
            if cell in ("高峰时段", "空闲时段"):
                key = (cell, metric)
                if key in rows or not metric:
                    raise ValueError(f"价格行不明确：{key}")
                rows[key] = row[i + 1 :]
    if not rows["模型"] or any(len(v) != len(rows["模型"]) for v in rows.values()):
        raise ValueError("列数不一致")
    for i, alias in enumerate(rows["模型"]):

        def rates(period):
            result = {}
            for field in FIELDS.values():
                value = rows[period, field][i]
                if not value.endswith("元") or not Decimal(value[:-1]) > 0:
                    raise ValueError(f"币种或价格异常：{value}")
                result[field] = str(Decimal(value[:-1]))
            return result

        yield {
            "model": "deepseek/" + rows["模型版本"][i].lower(),
            "aliases": [alias],
            "unit": "million_tokens",
            "base": rates("空闲时段"),
            "rules": [{"when": SCHEDULE, "replace": rates("高峰时段")}],
            "coverage": "text",
            "requires": ["CN-holiday-calendar"],
        }
