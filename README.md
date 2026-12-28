# 耿同学 Agent

中文论文证据核查工具，机器学习课程个人作业。项目独立编写，名称指向公开讨论中的核查方法，未经当事人或机构背书。核查范围为一个主张、一篇文献或明确指定的局部对照。先看 [实验报告](reports/实验报告.md)。

[下载课程项目 ZIP](downloads/geng-agent.zip) · [实验报告 PDF](reports/实验报告.pdf) · [合并调查记录 JSON](downloads/geng-traces.json)

## 五分钟演示

在解压后的项目根目录执行。使用 Python 3.12，在 Linux 上验证。首次安装依赖需要网络。Windows PowerShell 用 `.venv\Scripts\Activate.ps1` 激活环境。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python agent.py demo pdf
python agent.py demo shared
python agent.py demo independent
python agent.py demo metrics
python agent.py demo xlsx
python agent.py case
python agent.py case G1 --as-of 2025-12-31
python agent.py eval
python -m pytest -q
```

无需密钥。demo 不带参数会运行全部示范。先对比 shared 和 independent 的最后一步，再看 metrics 的三份报告。examples 的 PDF、表格、作者和方法说明均为教学虚构，运行 examples/make.py 可以重建 PDF 和 XLSX。教学英文译名配真实的德文书目，未声称该条目与某次会议有关。案例卡中“教学改写”是供核查的说法。

## 自主调查

复制 .env.example 为 .env，填写 OPENAI_MODEL、OPENAI_API_KEY、OPENAI_BASE_URL，或在终端设置同名环境变量。使用兼容 Chat Completions、支持函数调用、tool_choice=required 与 parallel_tool_calls=false 的服务。未配置时 ask 会提示缺少设置，绝不以回放冒充模型。

```bash
python agent.py ask "核查引用 [1] 是否支持小样本组的原句，给出表号与两组结果" -f examples/citing.txt -f examples/paper.pdf --offline
python agent.py ask "按 step 核查两列相等的区间，能判断数据来源吗" -f examples/runs.csv --offline
python agent.py ask --id 这里换成上一条打印的12位ID -f examples/shared.md --offline
python agent.py ask "核对 Einstein 1905 年这条参考文献的 DOI、题名和作者" -f benchmark/materials/original.txt --budget 6
python agent.py ask "该审计中的 59.4% 适用于哪些题目" --url https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/
python agent.py case G1 --refresh
python agent.py eval --model
```

- 每个附件用一次 -f。只允许按附件名读取，两个同名文件视为同一材料的新版本。不同文件请先改名。续查不必重输问题。历史文件按内容摘要保存，旧报告不会被改写。调查保存在 .geng/调查ID/。不要同时写同一个 ID。
- --offline 禁止取证工具访问公网，仍会把问题、材料摘录、工具输出及旧报告发给配置的模型。涉及保密材料请使用获准的本地服务。不要分享 .env 或私人调查目录。case --refresh 另存实时记录，不改历史快照。
- Markdown 报告可与同目录 state.json 和 files 整体复制。attempts 记录请求和失败类型，evidence 记录版本、来源、位置、公式和观察，reports 保留历次结论。证据编号在一个调查内有效。时间戳使用 UTC。日志不请求或展示内部思维过程。

## 调查怎样推进

agent.py 读取 PROMPT.md。模型每轮提交子主张、未解决的问题和一个函数。程序验证参数，按剩余预算开放函数。成功的相同工具、材料版本和参数复用编号。远程查询以一轮调查为缓存边界，下一次续查可以重新获取。每轮默认最多 10 次取证，含缓存命中、失败请求。临时网络错误最多再试一次。模型可选择 finish 或 request_material。引文先核对编号和逐字锚点，再用同一模型的独立上下文核对陈述和引用组合，不给它评测答案。此复核计入服务开销，不计入取证次数。无效输出累计三次会保守停止。服务不可用时保留已完成记录。

|工具|用途和边界|
|---|---|
|bibliography|Crossref 按 DOI 或书目组合查询，arXiv 按 ID 查询。记录字段差异、年份和版本关系。首批最多五个候选，译名和姓名转写需结合其他字段判断|
|read_document|附件 PDF、TXT、MD、JSON，显式 --url 的公开 HTTPS 文档及候选书目链接。按页、行、关键词及上下文定位。物理页从 1 起，印刷页是页眉页脚候选。没有 OCR，文本提取可能破坏表格，需向用户要源表|
|audit_table|UTF-8 CSV 和 XLSX。先 preview，再选工作表、记录范围、行键、列、容差、筛选条件、分组或类别。检查相等段、恒差、比例、行偏移、末位、计数、均值、accuracy、macro/micro-F1 及命中数可行性|
|timeline|按日期读取九张案例卡，区分采访、作者解释、第三方观察与处理记录。case 在历史时点另列后续资料。盲测禁用案例卡|

CSV 第一条记录为表头，带换行的单元格仍算一个记录。XLSX 读缓存值，简单小数和百分比格式近似显示。比较每次限一对列，不做全表挑选。单标签分类，缺失行明确排除，未指定 labels 时各组按自身出现的类计算，零分母 F1 取 0。需要固定类别请在问题中给出。复杂权重、图像估读、表格重建和训练过程鉴定超出范围。附件上限 20 MB，数表 5 万行、256 列。

## 如何复核实验

- [任务](benchmark/tasks.json) 中的 resume 是从 0 开始的父题下标。第 8、9 题从同一个单次口径分叉，第 11 题继承第 10 题。其余题均隔离。模型只见题干、当前材料别名和本分支已有证据。书目服务限定为一条真实记录的离线快照，故障组注入超时或空结果。没有自由访问文件系统的工具。
- replay.py 的固定回放使用预写分支，只验证工具与流程。eval --model 走实际模型选工具，另存 reports/model-*。只有全部题跑完才加载 [人工标准](benchmark/rubric.json)。每行依次为标签、依据、误报模式、是否正常对照、必要材料及锚点。自动评分是严格标签和位置检查，同义词可能漏判，否定句也可能误判。提交模型成绩前须逐句复核引用是否支持，不能直接把锚点命中率当作语义正确率。
- [本次汇总](reports/replay-97bc3353/summary.json) 与各编号目录保存本次原始计数。新增运行写入新目录。[真实书目](reports/online/state.json) 与 [数表实算](reports/tables/state.json) 独立保存。来源日期、网址与可核位置见 [案例卡](cases.json)。同一内容多处转载不算多份独立证据。

## 真实论文的验证实验

[三页实验报告](reports/实验报告.pdf) · [原始结果](reports/validation/results.json) · [先前的工具回归报告](reports/baseline/实验报告.pdf)

本实验验证已公开的具体疑点。使用 SRI Lab 提供的生成假设，从两个指定版本的 PDF 重新提取绘图坐标，按前半段拟合、后半段检验。运行方式如下。

```bash
python verify_public.py --offline
python verify_public.py
python verify_public.py --offline --pdf-dir ./papers
```

第一条直接从归档坐标复算，第二条联网下载两份 arXiv v1 并复查公开页面，第三条使用自行下载的 2610.17953v1.pdf 和 2612.24945v1.pdf。出版关系均用 reports/online 的 Crossref 实测快照。默认输出 .geng/validation，不覆盖归档。联网返回状态可能随时间变化。固定验证脚本不调用模型。没有原始运行日志时，图中偏差的重建不能证明训练过程或作者动机。

reports/validation 的 .npy 数组按组、组内线条、点序排列，最后一条为粗线。results.json 提供候选假设来源、PDF 摘要、路径序号、比例系数、各组误差和访问失败记录。图 1 显示 A1 第 1 组的首条细线，点序 51–70。完整测试范围见正文。
