# 模型配置与工具说明

在项目根目录执行以下命令。

## 自主调查

把 `.env.example` 复制为 `.env`（已有配置请保留），选择一家服务并在本地填写对应密钥。环境变量优先于文件，命令行 `--provider` 优先于 `LLM_PROVIDER`。保留旧配置时，未指定服务默认读取 OPENAI 系列变量。不要把密钥贴到命令行、报告或仓库中。

| 服务 | LLM_PROVIDER | 密钥变量 | 默认模型 | 可选覆盖 |
|---|---|---|---|---|
| DeepSeek | deepseek | DEEPSEEK_API_KEY | deepseek-flash | DEEPSEEK_MODEL、DEEPSEEK_BASE_URL |
| 阿里云百炼 | bailian | DASHSCOPE_API_KEY | qwen-plus | DASHSCOPE_MODEL、DASHSCOPE_BASE_URL |
| 原有兼容接口 | openai | OPENAI_API_KEY | 需设置 OPENAI_MODEL | OPENAI_BASE_URL |

百炼示例使用北京地域。如需改地域或使用业务空间专属地址，请按[百炼接入文档](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)填写对应密钥和以 `/compatible-mode/v1` 结尾的地址，不要追加 `/chat/completions`。两家服务均使用非思考模式。[DeepSeek](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion) 要求每轮调用工具，[百炼千问](https://help.aliyun.com/zh/model-studio/qwen-function-calling) 调查阶段使用 auto，复核时指定 verify。程序只接受单个合法调用，普通文本不会被当成取证结果。

先用一组虚构材料试跑，任选一条。命令会向所选服务发送材料片段并可能消耗额度。`--offline` 只禁止取证工具联网。

```bash
python agent.py ask --provider deepseek "核查两列重复区间，再查方法说明能否解释" -f examples/runs.csv -f examples/shared.md --offline
python agent.py ask --provider bailian "核查两列重复区间，再查方法说明能否解释" -f examples/runs.csv -f examples/shared.md --offline
```

完整盲测用 `python agent.py eval --model --provider deepseek` 或 `python agent.py eval --model --provider bailian`。每次会运行 14 题并发起多轮模型请求。调查报告标明服务和请求模型，评测汇总保存在新建的 .geng/model-* 目录。续查时请留意所选服务也会收到历史证据摘要。未配置密钥时不会切换到其他服务或冒充真实模型。

### 更多用法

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
