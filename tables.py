"""只读、逐行可定位。CSV 行是记录序号，标题行是 1。"""

import csv
import re
from collections import Counter, defaultdict
from decimal import Decimal as D
from decimal import InvalidOperation
from fractions import Fraction
from statistics import mean

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter as letter


def number(v):
    s = str(v).strip()
    try:
        x = D(s.removesuffix("%")) / (100 if s.endswith("%") else 1)
        if not x.is_finite() or abs(x.adjusted()) > 100:
            raise ValueError
        return x
    except (InvalidOperation, ValueError):
        raise ValueError("非有限十进制数 " + s[:40])


def load(path, sheet):
    formats = {}
    if path.suffix.lower() == ".xlsx":
        book = load_workbook(path, read_only=True, data_only=True)
        ws = book[sheet] if sheet else book.active
        sheet = ws.title
        rows = []
        for i, row in enumerate(ws.rows, 1):
            if i > 50001 or len(row) > 256:
                raise ValueError("请先截取目标区域")
            rows.append(["" if c.value is None else str(c.value) for c in row])
            formats[i] = [str(c.number_format or "") for c in row]
        names = book.sheetnames
        book.close()
    else:
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        names = []
        sheet = "CSV"
    if not rows or len(rows) > 50001 or len(rows[0]) > 256:
        raise ValueError("空表或超过 5 万行 / 256 列")
    headers = rows.pop(0)
    if len(headers) != len(set(headers)) or any(not x.strip() for x in headers):
        raise ValueError("列名为空或重复")
    if any(len(row) != len(headers) for row in rows):
        raise ValueError("表格行宽不一致")
    return headers, rows, sheet, names, formats


def feasibility(n, runs, percent):
    if n <= 0 or runs <= 0:
        raise ValueError("样本量与次数须为正数")
    value = Fraction(number(percent))
    if not 0 <= value <= 100:
        raise ValueError("百分数应介于 0 和 100")
    hits = value * n * runs / 100
    return dict(
        公式="所需总命中数 = 百分数 × 每次样本数 × 次数 / 100",
        每次样本数=n,
        次数=runs,
        分母=n * runs,
        所需命中数=str(hits),
        十进制=float(hits),
        整数可行=hits.denominator == 1,
        前提="精确报告值、每次等样本、等权平均且无样本权重。可行不代表实际达到。",
    )


def audit(path, a):
    op = a["op"]
    h, rows, sheet, names, fmt = load(path, a.get("sheet"))
    if op == "preview":
        return sheet + " 标题及前 5 行", dict(
            工作表=names,
            当前表=sheet,
            列名=h,
            数据行数=len(rows),
            前五行=rows[:5],
            格式=fmt.get(2),
            提示="先确认单位、行键与分母。XLSX 仅读取已保存的公式缓存，空缓存按缺失处理。",
        )
    lo = a.get("start", 2)
    hi = a.get("end", len(rows) + 1)
    if not 2 <= lo <= hi <= len(rows) + 1:
        raise ValueError("请检查行范围，数据从第 2 行开始")
    def ix(k):
        return h.index(k)
    used = a.get("columns", [])
    if not used:
        raise ValueError("请提供 columns")
    if op == "mean" and len(used) != 1:
        raise ValueError("均值一次只核算一列")
    for col in used:
        ix(col)
    where = f"{sheet} 记录行 {lo}–{hi} " + " / ".join(
        f"{c}({letter(ix(c) + 1)})" for c in used
    )
    excluded = []
    data = []
    keys = a.get("keys", [])
    fold = a.get("fold")
    group = a.get("filter_column")
    for i in range(lo, hi + 1):
        r = rows[i - 2]
        if group and r[ix(group)] != a["filter_value"]:
            excluded.append([i, "未通过筛选"])
            continue
        data.append((i, r))
    out = {
        "输入范围": where,
        "检查行数": hi - lo + 1,
        "排除": excluded,
        "列": used,
        "行键": keys or "按文件行序",
    }

    def val(r, c):
        return r[ix(c)].strip()

    def missing(r, c):
        return val(r, c).lower() in ("", "na", "nan", "n/a", "null")

    if op == "compare":
        if len(used) != 2 or len(keys) > 2:
            raise ValueError("指定两列及零、一或两个行键")
        x, y = used
        tol = number(a.get("tolerance", "0"))
        if tol < 0:
            raise ValueError("容差不可为负")
        shift = a.get("shift", 0)
        if keys and shift:
            raise ValueError("键对齐与按文件移行请分开计算")

        def index(col, k):
            result = {}
            for i, r in data:
                label = val(r, k) if k else i
                if not label:
                    excluded.append([i, col, "行键缺失"])
                    continue
                if label in result:
                    raise ValueError(f"行键 {label} 重复，请消歧")
                result[label] = (i, r)
            return result

        left = index(x, keys[0] if keys else None)
        right = index(y, keys[-1] if keys else None)
        pairs = []
        segments = []
        active = None
        seen = set()
        for key, (i, r) in left.items():
            other = key if keys else key + shift
            if other not in right:
                excluded.append([i, "右列无对应键"])
                active = None
                continue
            j, b = right[other]
            seen.add(other)
            if missing(r, x) or missing(b, y):
                excluded.append([i, j, "缺失"])
                active = None
                continue
            u, v = number(val(r, x)), number(val(b, y))
            diff = v - u
            equal = abs(diff) <= tol
            pairs.append((u, v, diff))
            if equal:
                if active is None or i != active["左行末"] + 1:
                    active = {"首键": key, "左行首": i, "右行首": j, "长度": 0}
                    segments.append(active)
                active.update(末键=key, 左行末=i, 右行末=j, 长度=active["长度"] + 1)
            else:
                active = None
        excluded.extend([right[k][0], "左列无对应键"] for k in right if k not in seen)
        diffs = [p[2] for p in pairs]
        ratio = next((v / u for u, v, _ in pairs if u), None)
        out.update(
            公式="差 = 右 − 左，|差| ≤ 容差。比例按 |右 − k×左| ≤ 容差",
            容差=str(tol),
            错位行数=shift,
            有效配对数=len(pairs),
            候选列对数=1,
            相等段=segments,
            差值范围=[str(min(diffs)), str(max(diffs))] if diffs else None,
            恒差=str(diffs[0])
            if len(pairs) > 1 and all(abs(d - diffs[0]) <= tol for d in diffs)
            else None,
            固定比例=str(ratio)
            if len(pairs) > 1
            and ratio is not None
            and all(abs(v - u * ratio) <= tol for u, v, _ in pairs)
            else None,
            注意="只反映所给精度。核对共同基线、单位、舍入、排序和独立运行记录。",
        )
    elif op == "digits":
        groups = defaultdict(Counter)
        for i, r in data:
            for col in used:
                if missing(r, col):
                    excluded.append([i, col, "缺失"])
                    continue
                raw = val(r, col)
                number(raw)
                style = fmt[i][ix(col)] if fmt else "文本"
                for source, s in [("原始字段", raw), ("显示格式", None)]:
                    if not s:
                        if not re.fullmatch(r"0(?:\.0+)?%?", style):
                            continue
                        places = style.count("0") - 1
                        s = format(
                            number(raw) * (100 if style.endswith("%") else 1),
                            f".{places}f",
                        ) + ("%" if style.endswith("%") else "")
                    digits = format(D(s.rstrip("%")), "f")
                    places = len(digits.partition(".")[2])
                    groups[
                        (col, source, style, "百分数" if "%" in s else "数值", places)
                    ][digits[-1]] += 1
        out.update(
            公式="原字段按十进制小数位分组，末位频数计数。简单 XLSX 格式按近似显示另计",
            分组=[
                dict(
                    字段=k[0],
                    来源=k[1],
                    格式=k[2],
                    类型=k[3],
                    小数位=k[4],
                    样本数=sum(v.values()),
                    频数=dict(v),
                )
                for k, v in groups.items()
            ],
            限制="未假定末位均匀。需核对量化步长、舍入和分母。",
        )
    else:
        buckets = defaultdict(list)
        for i, r in data:
            if any(missing(r, c) for c in used + ([fold] if fold else [])):
                excluded.append([i, "缺失"])
                continue
            buckets[val(r, fold) if fold else "全部"].append([val(r, c) for c in used])
        if not buckets:
            raise ValueError("没有有效行")

        def calc(values):
            n = len(values)
            if op == "mean":
                xs = [number(v[0]) for v in values]
                return dict(
                    公式="sum(x)/n", 分子=str(sum(xs)), 分母=n, 值=float(mean(xs))
                )
            if len(used) != 2:
                raise ValueError("需要两列：真实、预测，或命中数、总数")
            if op == "counts":
                nums = [(int(x), int(y)) for x, y in values]
                if any(x < 0 or x > y or y <= 0 for x, y in nums):
                    raise ValueError("计数不合法")
                hit = sum(x for x, _ in nums)
                total = sum(y for _, y in nums)
                return dict(
                    公式="Σ命中 / Σ样本",
                    分子=hit,
                    分母=total,
                    值=hit / total,
                    逐行等权平均=mean(x / y for x, y in nums),
                )
            labels = a.get("labels") or sorted({v for row in values for v in row})
            if len(set(labels)) != len(labels):
                raise ValueError("类别重复")
            if any(t not in labels or p not in labels for t, p in values):
                raise ValueError("存在类别集合外的值，请核对排除规则")
            hit = sum(t == p for t, p in values)
            if op == "accuracy":
                return dict(公式="正确数 / 有效样本数", 分子=hit, 分母=n, 值=hit / n)
            stats = {}
            for k in labels:
                tp = sum(t == p == k for t, p in values)
                den = sum((t == k) + (p == k) for t, p in values)
                stats[k] = dict(分子=2 * tp, 分母=den, F1=2 * tp / den if den else 0)
            return dict(
                公式="F1=2TP/(2TP+FP+FN)，零分母取 0，macro 按类等权，micro 汇总计数",
                各类=stats,
                值=mean(x["F1"] for x in stats.values())
                if op == "macro_f1"
                else hit / n,
                样本数=n,
            )

        pooled = calc([row for v in buckets.values() for row in v])
        out.update(pooled)
        out["有效行数"] = sum(map(len, buckets.values()))
        if fold:
            detail = {k: calc(v) for k, v in buckets.items()}
            out.update(分组=detail, 分组等权均值=mean(v["值"] for v in detail.values()))
        if "reported" in a:
            diff = pooled["值"] - float(number(a["reported"]))
            out["复算减报告"] = diff
            if op != "mean":
                out["差值百分点"] = round(diff * 100, 10)
    out["排除数"] = len(excluded)
    return where, out
