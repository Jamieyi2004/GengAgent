from pathlib import Path

import pymupdf as fitz
from openpyxl import Workbook

base = Path(__file__).parent
for name, table in [
    ("paper", "表 2  小样本组 n=20，方法甲 85%，基线 75%。"),
    ("overall", "表 2  全体样本 n=200，方法甲 81%，基线 78%。未按样本规模分组。"),
]:
    doc = fitz.open()
    for i, lines in enumerate(
        [
            [
                "分层测试中的样本规模",
                "林晨，方南    教学会议，2025",
                "课堂虚构论文，仅供测试。",
                "方法：同一测试集，对比方法甲与基线的准确率。",
            ],
            ["第 3 节  结果", table, "局限：未进行显著性检验。本实验只涵盖该测试集。"],
        ]
    ):
        p = doc.new_page(width=595, height=500)
        for j, line in enumerate(lines + [f"第 {13 + i} 页"]):
            p.insert_text((35, 60 + 55 * j), line, fontsize=12, fontname="china-s")
    doc.save(base / (name + ".pdf"))
book = Workbook()
sheet = book.active
sheet.title = "曲线"
sheet.append(["step", "ratio", "percent", "correct", "total"])
for i, v in enumerate([0.123, 0.234, 0.345, 0.456, 0.567], 1):
    sheet.append([i, v, v * 100, round(v * 1000), 1000])
    sheet.cell(i + 1, 2).number_format = "0.00%"
    sheet.cell(i + 1, 3).number_format = "0.0"
book.save(base / "curve.xlsx")
