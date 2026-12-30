# 耿同学 Agent

用中文核查论文中的具体说法，定位引文、复算数表、追踪公开更正。每次调查保留材料版本、操作记录和证据位置，允许补交材料后继续核查。机器学习课程个人项目，独立开发，未经当事人或机构背书。

[实验报告 PDF](reports/实验报告.pdf) · [模型配置与命令](docs/usage.md) · [系统提示词](PROMPT.md) · [公开案例](cases.json)

## 快速开始

在项目根目录使用 Python 3.12。安装依赖后，以下演示无需密钥或网络。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python agent.py demo shared
python agent.py demo independent
```

两个示例使用同一张虚构表格。步骤 2–6 的数值相同，共享基线可以解释这一现象。换成声称独立运行的方法说明后，程序会请求未舍入的日志。可用 `python agent.py case G1 --as-of 2025-12-31` 查看指定日期的出版记录。

## 用模型调查

将 [.env.example](.env.example) 复制为 `.env`，填写百炼、DeepSeek 或 OpenAI 兼容服务配置。以下示例需要百炼密钥，可能产生费用。`--offline` 仅限制取证工具联网，模型仍会收到材料片段。

```bash
DASHSCOPE_MODEL=qwen4-max python agent.py ask --provider bailian \
  "按step对齐，核查method_A和method_B的连续相等区间。先预览再比较，再查shared.md说明能否解释。给出区间和依据。" \
  -f examples/runs.csv -f examples/shared.md --offline --budget 4
```

使用 `python agent.py ask --id 调查ID -f 新材料路径` 续查。个人调查、评测和复算输出保存在本地 `.geng/`，不进入版本库。

## 实验与复核

| 实验 | 结果 | 记录 |
|---|---|---|
| 百炼 Qwen4-Max 实测 1 例 | 英文检索未命中后改读全文，4 次取证形成 3 条证据 | [结论](reports/qwen/53a154ae1e2b/report-01.md) · [原始记录](reports/qwen/53a154ae1e2b/state.json) |
| 会话选择工具 | 14 题中 12 题严格通过，定位锚点命中 24/26 | [逐题动作与评分](reports/session.json) |
| 固定脚本回放 | 14/14 通过，用于工具回归测试 | [汇总](reports/replay.json) |
| 公开论文复算 | 6 篇中 2 篇取得可复算曲线 | [方法与限制](reports/论文复算.md) · [数值](reports/validation/results.json) |

```bash
python -m pytest -q
python agent.py eval
python verify_public.py --offline
```

[评测题](benchmark/tasks.json) 与[评分标准](benchmark/rubric.json) 分开保存。严格评分检查标签、证据位置和题目约束。会话实验接触过部分题目，固定回放使用预设动作，两者均不计入百炼实测。图形复算仅检验公开的数值关系，无法据此判断作者动机。
