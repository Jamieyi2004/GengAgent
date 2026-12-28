"""复核指定版本的论文曲线。来自公开报告的假设与本次读出的坐标分开保存。"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import pymupdf

from evidence import ROOT, fetch, load, read, save, sha

LAB = "https://www.sri.inf.ethz.ch/blog/iclr2027-irregularities"
DOCS = [
    ("Agent-Reflex", "2610.17953v1", 9, 101, 6, 4, "pIJ0FMoWhq"),
    ("ENGRAM", "2612.24945v1", 22, 20, 8, 6, "bkwlR0ND2g"),
]
TOL = 0.001  # PDF point


def extract(blob, page, n, m, k):
    groups = defaultdict(list)
    with pymupdf.open(stream=blob, filetype="pdf") as d:
        for i, path in enumerate(d[page - 1].get_drawings()):
            seg = path["items"]
            if len(seg) != n - 1 or not all(s[0] == "l" for s in seg):
                continue
            points = np.array([seg[0][1]] + [s[2] for s in seg])
            if not np.all(np.diff(points[:, 0]) > 0):
                continue
            groups[round(points[0, 0]), path["color"]].append(
                (path["width"], points, i)
            )
    if len(groups) != m or any(len(g) != k for g in groups.values()):
        raise ValueError("曲线数量不符，请核对 PDF 版本")
    ids = []
    curves = []
    for g in groups.values():
        g.sort(key=lambda row: row[0])
        if g[-1][0] <= g[-2][0]:
            raise ValueError("无法识别粗线")
        if not all(
            np.allclose(g[0][1][:, 0], p[:, 0], atol=1e-4, rtol=0) for _, p, _ in g
        ):
            raise ValueError("横坐标未对齐")
        ids.append([i for _, _, i in g])
        curves.append([p[:, 1] for _, p, _ in g])
    coords = np.array(curves)
    if not np.isfinite(coords).all():
        raise ValueError("存在缺失坐标")
    return ids, coords


def stats(errors):
    return dict(
        n=errors.size,
        within=int((abs(errors) <= TOL).sum()),
        rmse=float(np.sqrt(np.mean(errors**2))),
        maximum=float(abs(errors).max()),
    )


def residual(y, seed):
    # PDF 的纵轴向下。逐组从粗线坐标减去细线坐标。
    observed = y[:, -1:] - y[:, :-1]
    n = y.shape[-1]
    if n == 101:
        z = np.random.default_rng(seed).standard_normal((6, 4, n))[:, 1:]
        z = z * (1 - np.arange(n) / 130)
        # 第 0 步全部共起点，记录但不参与拟合或检验。
        fit, test = slice(1, 51), slice(51, 101)
    else:
        z = np.random.RandomState(seed).standard_normal((8, 5, n))
        z -= z.mean(axis=1, keepdims=True)
        fit, test = slice(0, 10), slice(10, 20)
    a, b = observed[:, :, fit], z[:, :, fit]
    scale = (a * b).sum((1, 2)) / (b * b).sum((1, 2))
    err = observed - z * scale[:, None, None]
    return dict(
        seed=seed,
        scale=scale.tolist(),
        fit=stats(err[:, :, fit]),
        test=stats(err[:, :, test]),
        groups=[stats(g[:, test]) for g in err],
        sample=dict(
            组=1,
            细线=1,
            起始测试点=test.start,
            观测=observed[0, 0, test][:5].tolist(),
            重建=(z[0, 0, test][:5] * scale[0]).tolist(),
        ),
    )


def notices():
    data = load(ROOT / "reports/online/state.json")
    rows = []
    for eid in ("E01", "E02", "E03", "E04"):
        e = data["evidence"][eid]
        raw = (ROOT / "reports/online" / e["path"]).read_bytes()
        if sha(raw) != e["sha256"]:
            raise ValueError("书目快照校验失败")
        x = json.loads(raw)["message"]
        if x["DOI"] != e["action"]["doi"]:
            raise ValueError("DOI 不一致")
        rel = sorted({(u["type"], u["DOI"]) for u in x["update-to"]})
        rows.append(
            dict(
                id=eid,
                doi=x["DOI"],
                published=x["published"]["date-parts"][0],
                relations=rel,
            )
        )
    return rows


def source_checks():
    pages = [
        ("G1", "https://m.bjnews.com.cn/detail/1779245090168172.html", "第4列加0.3"),
        (
            "G2",
            "https://cnic.cas.cn/cdi/kydd/202608/t20260817_8260894.html",
            "11张图表",
        ),
        (
            "G3",
            "https://www.nature.com/articles/s41556-026-02001-y.pdf",
            "five corrections",
        ),
    ]
    rows = {}
    for key, url, q in pages:
        item = rows[key] = dict(url=url, query=q)
        try:
            raw, _ = fetch(url)
            loc, obs = read(raw, ".html", dict(query=q, context=0))
            line = obs["片段"][0]["摘录"]
            item.update(sha256=sha(raw), location=loc)
            if key == "G1":
                item["interview_only"] = re.search(
                    "第4列加0.3可以完全得到第3列数据", line
                ).group()
            if key == "G2":
                counts = [int(v) for v in re.findall(r"(\d+)张图", line)]
                total, *parts = counts
                if len(parts) != 3:
                    raise ValueError("通报格式变化")
                item.update(
                    total=total,
                    category_counts=parts,
                    sum=sum(parts),
                    agrees=total == sum(parts),
                )
        except Exception as exc:
            item["error"] = str(exc).splitlines()[0]
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf-dir", type=Path, help="用 arXiv ID 加 .pdf 命名")
    parser.add_argument("--out", type=Path, default=ROOT / ".geng/validation")
    parser.add_argument(
        "--offline", action="store_true", help="仅核对归档快照及本地 PDF"
    )
    args = parser.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    results = dict(
        unit="PDF pt",
        tolerance=TOL,
        numpy=np.__version__,
        pymupdf=pymupdf.VersionBind,
        notices=notices(),
        figures={},
    )
    if args.offline and not args.pdf_dir:
        reference = ROOT / "reports/validation"
        archived = load(reference / "results.json")
        for name, item in archived["figures"].items():
            file = reference / (name + ".npy")
            if sha(file.read_bytes()) != item["coordinate_sha256"]:
                raise ValueError("坐标校验失败")
            y = np.load(file, allow_pickle=False)
            result = {k: residual(y, item[k]["seed"]) for k in ("target", "control")}
            result["mean_difference"] = stats(y[:, -1] - y[:, :-1].mean(1))
            print(
                name,
                "离线坐标复算",
                result["target"]["test"],
                result["control"]["test"],
            )
            results["figures"][name] = result
        save(out / "offline.json", results)
        return
    for name, aid, page, n, m, k, section in DOCS:
        url = "https://arxiv.org/pdf/" + aid
        if args.pdf_dir:
            blob = (args.pdf_dir / (aid + ".pdf")).read_bytes()
        elif args.offline:
            raise ValueError("离线请指定 --pdf-dir")
        else:
            blob = fetch(url)[0]
        loc, _ = read(
            blob,
            ".pdf",
            dict(
                page=page,
                query="Figure 4 Comparison" if n == 101 else "Figure 8: Recall",
                context=2,
            ),
        )
        ids, y = extract(blob, page, n, m, k)
        target, control = (7, 1) if n == 101 else (42, 41)
        row = dict(
            source=url,
            sha256=sha(blob),
            hypothesis=LAB + "#case-" + section,
            location=loc,
            paths=ids,
            shape=list(y.shape),
            mean_difference=stats(y[:, -1] - y[:, :-1].mean(1)),
            target=residual(y, target),
            control=residual(y, control),
        )
        if n == 101:
            row["start_spread"] = float(np.ptp(y[:, :, 0]))
        path = out / (name + ".npy")
        np.save(path, y, allow_pickle=False)
        row["coordinate_sha256"] = sha(path.read_bytes())
        results["figures"][name] = row
        print(name, loc, "目标", row["target"]["test"], "对照", row["control"]["test"])
    if not args.offline:
        results["pages"] = source_checks()
        url = "https://openreview.net/pdf?id=RT78MFtfKQ"
        try:
            data, _ = fetch(url)
            status = "取到 PDF，需另核版本" if data.startswith(b"%PDF") else "未获 PDF"
        except Exception as exc:
            status = str(exc)
        results["AIS-Bench"] = dict(
            url=url, status=status, hypothesis=LAB + "#case-RT78MFtfKQ"
        )
        print("AIS-Bench", status)
    save(out / "results.json", results)


if __name__ == "__main__":
    main()
