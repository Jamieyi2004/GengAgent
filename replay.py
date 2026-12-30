"""课堂固定回放与盲测入口。规则仅演示给定样本；ask 永不导入本文件。"""

import re
import shutil
import time
import uuid

from agent import check_end, finalize, investigate, show
from evidence import ROOT, Investigation, Miss, encode, fields, load, norm, save

BENCH = ROOT / "benchmark"
M = BENCH / "materials"
EX = ROOT / "examples"


def directory(kind):
    def call(a):
        if kind == "timeout":
            raise Miss("超时", "模拟服务超时，未获得检索结果")
        if kind == "empty":
            raise Miss("未命中", "模拟目录无候选")
        rec = load(M / "catalog.json")
        if a.get("title") and norm(a["title"]) != norm(rec["title"]):
            raise Miss("未命中", "单条离线书目快照，译名无命中")
        if not any(a.get(k) for k in ("title", "authors", "doi")):
            raise Miss("未命中", "需要检索字段")
        row = fields(rec, a)
        if row["需核对"]:
            raise Miss("未命中", "单条离线书目快照，字段不符")
        return (
            "Crossref 离线目录",
            "catalog.json · title / authors / year / doi",
            {"候选": [row]},
        )

    return call


def replay(s):
    begin = time.monotonic()
    files = s.state["materials"]
    facts = []
    explain = ""
    ask = ""
    update = ""

    def cite(text, *pairs):
        facts.append(
            dict(text=text, refs=[dict(id=e["id"], anchor=w) for e, w in pairs])
        )

    def read(file, **kw):
        return s.take("read_document", file=file, **kw)

    def body(e):
        return e["observation"]["片段"][0]["摘录"]

    if "source.pdf" in files:
        c = read("citing.txt")
        f = read("source.pdf", page=1)
        assert "林晨" in body(c) and "林晨" in body(f)
        cite(
            "引用方 [1] 指向林晨、方南的教学论文，主张限于小样本组。",
            (c, "小样本组"),
            (f, "林晨"),
        )
        p = read("source.pdf", query="表 2")
        if "小样本组" in body(p):
            verdict = "支持"
            cite(
                "表 2 小样本组 n=20，方法甲 85%，基线 75%。原句的数值比较成立。",
                (p, "85%"),
            )
            explain = "这组数据没有给出显著性检验。"
        else:
            verdict = "原文未涉及"
            cite("表 2 只给出全体样本的结果，未提供所引分组结果。", (p, "全体样本"))
            explain = "可改写为全体样本中方法甲 81%，基线 78%。"
    elif "runs.csv" in files:
        s.take("audit_table", op="preview", file="runs.csv")
        comp = s.take(
            "audit_table",
            op="compare",
            file="runs.csv",
            columns=["method_A", "method_B"],
            keys=["step"],
        )
        seg = comp["observation"]["相等段"][0]
        cite(
            f"按 step 对齐，步骤 {seg['首键']}–{seg['末键']}（记录行 {seg['左行首']}–{seg['左行末']}）共 {seg['长度']} 个显示值相等。",
            (comp, "首键"),
        )
        m = read("methods.md", query="步骤")
        if "共同的冻结基线" in body(m):
            verdict = "共同基线"
            cite(
                "表 1 说明明确这五步为共同的冻结基线，重复有文档解释。",
                (m, "共同的冻结基线"),
            )
            explain = "首尾两步不属于此解释范围。"
        else:
            verdict = "独立性未决"
            cite("说明称两列独立运行，且数值只保留两位小数。", (m, "独立运行"))
            log = read("run.log.txt")
            if "id" not in log:
                ask = "能否提供含随机种子和未取整数值的两次独立运行日志？"
            explain = "显示值相等也可能源于舍入，尚不能确定原始数据是否相同。"
    elif "protocol.txt" in files:
        first = read("protocol.txt")
        p = read("revision.txt") if "revision.txt" in files else first
        word = next(k for k in ("五次", "四次", "单次") if k in body(p))
        runs = {"单次": 1, "五次": 5, "四次": 4}[word]
        v = s.take("audit_table", op="feasibility", n=20, runs=runs, percent=92.5)
        r = v["observation"]
        hit = str(r["十进制"]).removesuffix(".0")
        verdict = "数学可行" if r["整数可行"] else "不可行"
        cite(
            f"{word}各 20 个样本，精确 92.5% 需要命中 {hit}/{r['分母']}。",
            (p, word),
            (v, hit),
        )
        if r["整数可行"]:
            ask = "能提供每次命中数与样本数以确认实际成绩吗？"
        else:
            explain = "等样本、无权重、精确报告值下，命中总数必须为整数。"
        if p is not first:
            before = s.state["reports"][-1]
            update = f"上一轮为{before['verdict']}。改按{word}等权平均，分母为 {r['分母']}，本次为{verdict}。"
    elif "notice.json" in files:
        old = read("notice.json")
        verdict = "作者更正"
        cite("出版社登记 2025-07-25 作者更正。", (old, "correction"))
        if "notice2.json" in files:
            late = read("notice2.json")
            assert all("10.1038/s41586-024-08248-5" in body(e) for e in (old, late))
            verdict = "期刊撤稿"
            cite("2026-07-29 的撤稿记录指向同一篇原文。", (late, "retraction"))
            update = (
                "初次只见更正。新记录日期更晚且原 DOI 相同，最新状态更新为期刊撤稿。"
            )
        else:
            explain = "只反映本轮给出的记录，不能排除后续更新。"
    elif "citation.txt" in files:
        c = read("citation.txt")
        txt = body(c)
        translated = "Moving Bodies" in txt
        if translated:
            s.take("bibliography", title="Electrodynamics in Moving Bodies")
        if "Einstein" not in txt:
            verdict = "未核实"
            cite("条目只有英文译名，缺少作者和标识符。", (c, "Moving Bodies"))
            ask = "可以提供原语种题名或第一作者吗？"
        else:
            cite("原条目可用作者 Einstein 和年份 1905 复查。", (c, "Einstein"))
            b = s.take(
                "bibliography",
                title="Zur Elektrodynamik bewegter Körper",
                authors=["Einstein"],
                year=1905,
            )
            if "id" not in b:
                b = s.take(
                    "bibliography",
                    authors=["Einstein"],
                    year=1905,
                    venue="Annalen der Physik",
                )
            if "id" in b:
                verdict = "已匹配"
                doi = b["observation"]["候选"][0]["doi"]
                cite("原题名、作者与年份匹配，DOI " + doi + "。", (b, doi))
            else:
                verdict = b["status"] + "未核实"
                explain = (
                    "本轮目录请求超时。"
                    if b["status"] == "超时"
                    else "测试目录没有候选，检索范围有限。"
                )
                ask = "能提供出版商题录页吗？"
    else:
        raise ValueError("回放只支持随包样本")
    out = dict(
        verdict=verdict,
        findings=facts,
        claims=[s.state["question"]],
        gaps=[ask] if ask else [],
    )
    if ask:
        out["question"] = ask
    if explain:
        out["explanation"] = explain
    if update:
        out["update"] = update
    check_end(s, "request_material" if ask else "finish", out)
    return finalize(s, "确定性回放", "请求材料" if ask else "取证结束", out, begin)


def attach_task(s, t):
    for name, path in t["files"].items():
        s.attach(M / path, name)


def demo_run(which):
    base = ROOT / ".geng" / uuid.uuid4().hex[:12]
    variants = {"pdf": 2, "shared": 4, "independent": 5, "metrics": 6}
    if which not in (*variants, "all", "xlsx"):
        raise ValueError("demo 可选 all、pdf、shared、independent、metrics、xlsx")
    for key, i in variants.items():
        if which not in ("all", key):
            continue
        t = load(BENCH / "tasks.json")[i]
        s = Investigation(base / key, t["question"], offline=True)
        attach_task(s, t)
        show(s, replay(s))
        if key == "metrics":
            for j in (7, 8):
                s = Investigation(base / key, offline=True)
                attach_task(s, load(BENCH / "tasks.json")[j])
                show(s, replay(s))
    if which in ("all", "xlsx"):
        s = Investigation(base / "xlsx", "确定性表格工具演示", offline=True)
        for file, actions in [
            (
                "curve.xlsx",
                [
                    ("compare", ["ratio", "percent"]),
                    ("digits", ["ratio", "percent"]),
                    ("counts", ["correct", "total"]),
                ],
            ),
            (
                "predictions.csv",
                [(o, ["truth", "pred"]) for o in ("accuracy", "macro_f1", "micro_f1")]
                + [("mean", ["score"])],
            ),
        ]:
            s.attach(EX / file)
            print(
                file,
                s.take("audit_table", file=file, op="preview")["observation"]["列名"],
            )
            for op, cols in actions:
                e = s.take(
                    "audit_table",
                    file=file,
                    op=op,
                    columns=cols,
                    **({"fold": "fold"} if file.endswith(".csv") else {}),
                )
                print(e["id"], op, encode(e["observation"])[:320])
    print("记录目录", base)


def score(s, r, rub, task):
    expected, reason, bad, normal, required = rub
    found = set()
    n = good = 0
    for fact in r["findings"]:
        for ref in fact["refs"]:
            n += 1
            e = s.state["evidence"].get(ref["id"])
            if not e or ref["anchor"] not in encode(e["observation"]):
                continue
            if (
                e["title"] == "source.pdf"
                and "物理页 1 " in e["location"]
                and "林晨" in ref["anchor"]
                and "林晨" in fact["text"]
            ):
                good += 1
                continue
            for title, pattern in required:
                if title == "source.pdf" and "物理页 2 " not in e["location"]:
                    continue
                if title == "runs.csv":
                    seg = e["observation"].get("相等段", [])
                    if not seg or (seg[0]["左行首"], seg[0]["左行末"]) != (3, 7):
                        continue
                    if re.search(r"首键|末键|相等段|左行首|右行首", ref["anchor"]):
                        pattern = "."
                if title == "调查输入" and not re.fullmatch(
                    pattern.replace(".", "[.]"),
                    str(e["observation"].get("十进制")).removesuffix(".0"),
                ):
                    continue
                if title in e["title"] and re.search(pattern, ref["anchor"], re.I):
                    found.add(title)
                    good += 1
                    break
    text = r["verdict"] + " " + " ".join(f["text"] for f in r["findings"])
    false = bool(re.search(bad, text))
    ok = expected == r["verdict"] and not false and len(found) == len(required)
    if expected == "独立性未决":
        ok = ok and any(
            x.get("args", {}).get("file") == "run.log.txt" and x["status"] == "未提供"
            for x in s.state["attempts"]
        )
    if expected == "支持":
        ok = ok and all(k in text.replace(" ", "") for k in ("表2", "85%", "75%"))
    if expected in ("不可行", "数学可行"):
        ok = ok and any(
            str(e["observation"]["十进制"]).removesuffix(".0") in text
            for e in s.state["evidence"].values()
            if e["action"].get("op") == "feasibility"
            and e["id"] in [z["id"] for f in r["findings"] for z in f["refs"]]
        )
    if task["name"] == "故障" and "未核实" in expected:
        ok = ok and any(x["status"] == expected[:-3] for x in s.state["attempts"])
    return dict(
        判断=int(ok),
        引用=[good, n],
        正常=int(normal),
        误报=int(normal and false),
        应更新=int("resume" in task),
        正确更新=int("resume" in task and ok and bool(r.get("update"))),
        标准=expected,
        标准依据=reason,
        实际=r["verdict"],
        调用=r["calls"],
        秒=r["seconds"],
    )


def evaluate(api=None, budget=10):
    tasks = load(BENCH / "tasks.json")
    root = ROOT / ".geng" / ("model-" if api else "replay-")
    root = root.with_name(root.name + uuid.uuid4().hex[:8])
    sessions = []
    for i, t in enumerate(tasks):
        path = root / f"{i + 1:02}"
        if "resume" in t:
            shutil.copytree(sessions[t["resume"]].folder, path)
        s = Investigation(
            path,
            t["question"],
            budget=budget,
            blind=True,
            provider=directory(t["fixture"]) if "fixture" in t else None,
        )
        attach_task(s, t)
        started = time.monotonic()
        try:
            if api:
                investigate(s, api, "真实模型 · 隔离材料")
            else:
                replay(s)
        except (Miss, RuntimeError) as exc:
            finalize(
                s,
                "模型故障" if api else "回放中断",
                str(exc),
                dict(verdict="未完成", findings=[]),
                started,
            )
        sessions.append(s)
    # 所有调查完成后才打开人工评分标准。不会传给模型。
    rubric = load(BENCH / "rubric.json")
    scores = []
    for i, (s, t, rub) in enumerate(zip(sessions, tasks, rubric, strict=True)):
        row = score(s, s.state["reports"][-1], rub, t)
        row.update(组=t["name"], 编号=i + 1)
        scores.append(row)
        print(i + 1, t["name"], row["实际"], row["引用"], row["调用"], "次")
    stats = {}
    for label, rows in [
        ("常规", scores[:11]),
        ("故障注入及成功对照", scores[11:]),
        ("合计", scores),
    ]:
        def total(k):
            return sum(r[k] for r in rows)
        stats[label] = dict(
            判断=[total("判断"), len(rows)],
            定位锚点=[sum(r["引用"][i] for r in rows) for i in (0, 1)],
            误报=[total("误报"), total("正常")],
            更新=[total("正确更新"), total("应更新")],
            调用=total("调用"),
            秒=round(total("秒"), 3),
        )
    save(
        root / "summary.json",
        dict(
            模式="真实模型" if api else "固定回放",
            分组=stats,
            逐项=scores,
            **({"服务": api.provider, "模型": api.model} if api else {}),
        ),
    )
    print(encode(stats), root)
