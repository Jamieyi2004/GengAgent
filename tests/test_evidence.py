import json

import httpx
import pytest

from agent import check_end, investigate
from evidence import ROOT, Investigation, Miss, fields, load
from providers import client
from replay import attach_task, replay
from tables import audit, feasibility

EX = ROOT / "examples"


@pytest.mark.parametrize(
    "runs,hits,possible", [(1, 18.5, False), (5, 92.5, False), (4, 74, True)]
)
def test_math(runs, hits, possible):
    r = feasibility(20, runs, 92.5)
    assert r["十进制"] == hits and r["整数可行"] == possible


def test_metrics():
    args = dict(columns=["truth", "pred"], fold="fold")

    def calc(op):
        return audit(EX / "predictions.csv", dict(args, op=op, reported="70%"))[1]

    r = calc("accuracy")
    assert (
        r["分母"] == 5
        and r["分子"] == 3
        and r["差值百分点"] == -10
        and r["排除"] == [[7, "缺失"]]
    )
    assert r["分组等权均值"] != r["值"]
    assert calc("micro_f1")["值"] == 0.6
    assert calc("macro_f1")["值"] == pytest.approx((1 / 2 + 2 / 3) / 2)


def test_xlsx():
    f = EX / "curve.xlsx"
    d = audit(f, dict(op="digits", columns=["ratio"]))[1]
    assert {x["来源"] for x in d["分组"]} == {"原始字段", "显示格式"}
    assert audit(f, dict(op="counts", columns=["correct", "total"]))[1]["分母"] == 5000


def test_reorder(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("i,a,j,b\nx,1,y,4\ny,2,x,2\nz,,z,3\n")
    r = audit(p, dict(op="compare", keys=["i", "j"], columns=["a", "b"]))[1]
    assert r["有效配对数"] == 2 and r["固定比例"] == "2" and r["排除数"] == 1
    assert r["恒差"] is None


def test_same_name_new_material(tmp_path):
    s = Investigation(tmp_path, "核查", budget=3)
    s.attach(EX / "shared.md", "m.md")

    def read():
        return s.take("read_document", file="m.md")

    assert read() == read()
    assert s.state["attempts"][-1]["status"] == "缓存"
    s.attach(EX / "independent.md", "m.md")
    assert read()["id"] == "E02"
    with pytest.raises(Miss):
        read()
    assert len(list((tmp_path / "files").iterdir())) == 2
    with pytest.raises(ValueError):
        Investigation(tmp_path, blind=True)


def test_blind(tmp_path):
    s = Investigation(tmp_path, "新问题", blind=True)
    assert s.take("timeline", case="G1")["status"] == "受限"
    assert (
        s.take("read_document", file="../benchmark/rubric.json")["status"] == "未提供"
    )
    assert s.take("bibliography", doi="10.1002/andp.19053221004")["status"] == "受限"


def test_history(tmp_path):
    s = Investigation(tmp_path, "新问题")
    e = s.take("timeline", case="G1", as_of="2025-12-31")
    assert len(e["observation"]["来源"]) == 1
    with pytest.raises(ValueError):
        check_end(
            s, "finish", dict(findings=[dict(refs=[dict(id="E01", anchor="更正")])])
        )


def test_id_fields():
    r = fields(
        dict(doi="10.1000/a-b", year=[2020, 2021]), dict(doi="10.1000/ab", year=2021)
    )
    assert r["需核对"] == ["doi"] and r["相符"] == ["year"]


@pytest.mark.parametrize(
    "i,verdict", [(2, "支持"), (3, "原文未涉及"), (4, "共同基线"), (5, "独立性未决")]
)
def test_paired(tmp_path, i, verdict):
    t = load(ROOT / "benchmark/tasks.json")[i]
    s = Investigation(tmp_path, t["question"], blind=True)
    attach_task(s, t)
    r = replay(s)
    assert r["verdict"] == verdict
    if i in (2, 3):
        assert "第 14 页" in s.state["evidence"]["E03"]["location"]
    if i == 5:
        assert s.state["attempts"][-1]["status"] == "未提供"


def test_resume(tmp_path):
    tasks = load(ROOT / "benchmark/tasks.json")
    for i in (9, 10):
        s = Investigation(tmp_path, tasks[i]["question"], blind=True)
        attach_task(s, tasks[i])
        replay(s)
    r = load(tmp_path / "state.json")["reports"]
    assert (
        r[0]["verdict"] == "作者更正"
        and r[1]["verdict"] == "期刊撤稿"
        and r[1]["update"]
    )


@pytest.mark.parametrize(
    "provider,prefix,endpoint,model",
    [
        ("openai", "OPENAI", "https://api.openai.com/v1", "mock"),
        ("deepseek", "DEEPSEEK", "https://api.deepseek.com", "deepseek-flash"),
        (
            "bailian",
            "DASHSCOPE",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "qwen-plus",
        ),
    ],
)
def test_sdk_loop(tmp_path, monkeypatch, provider, prefix, endpoint, model):
    """模拟服务，实际走 SDK 序列化、工具、预算、纠错和复核。"""
    s = Investigation(tmp_path, "说明写了什么", blind=True, budget=1)
    s.attach(EX / "shared.md", "m.md")
    base = dict(claims=["说明内容"], gaps=[])
    sequence = iter(
        [
            ("read_document", dict(base, file="m.md")),
            ("finish", "E99"),
            ("finish", "E01"),
            ("verify", False),
            ("finish", "E01"),
            ("verify", True),
        ]
    )

    def handler(req):
        data = json.loads(req.content)
        assert "rubric.json" not in req.content.decode()
        assert str(req.url) == endpoint + "/chat/completions"
        assert req.headers["authorization"] == "Bearer test-" + prefix
        assert data["model"] == model
        if provider == "deepseek":
            assert data["thinking"] == {"type": "disabled"}
            assert "parallel_tool_calls" not in data
        else:
            assert data["parallel_tool_calls"] is False
        if provider == "bailian":
            assert data["enable_thinking"] is False
            assert data["tool_choice"] == (
                "auto"
                if len(data["tools"]) > 1
                else {"type": "function", "function": {"name": "verify"}}
            )
        else:
            assert data["tool_choice"] == "required"
        name, v = next(sequence)
        names = [x["function"]["name"] for x in data["tools"]]
        assert "timeline" not in names and name in names
        if name == "finish":
            assert "read_document" not in names
            v = dict(
                base,
                verdict="材料说明",
                findings=[
                    dict(
                        text="文中写明共同的冻结基线"
                        if data["messages"][-1]["content"].startswith(
                            '{"参数校验失败": "引文复核'
                        )
                        else "文中说是独立运行",
                        refs=[dict(id=v, anchor="冻结基线")],
                    )
                ],
            )
        if name == "verify":
            v = dict(items=[v], summary=v, issue="" if v else "与来源相反")
        msg = dict(
            role="assistant",
            tool_calls=[
                dict(
                    id="a",
                    type="function",
                    function=dict(name=name, arguments=json.dumps(v)),
                )
            ],
        )
        return httpx.Response(
            200,
            json=dict(
                id="test",
                model="mock",
                created=0,
                object="chat.completion",
                choices=[dict(index=0, message=msg, finish_reason="tool_calls")],
            ),
        )

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://unrelated.invalid")
    monkeypatch.setenv("OPENAI_API_KEY", "wrong")
    monkeypatch.setenv(prefix + "_API_KEY", "test-" + prefix)
    monkeypatch.delenv(prefix + "_BASE_URL", raising=False)
    monkeypatch.setenv(prefix + "_MODEL", "mock" if provider == "openai" else "")
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        api = client(provider, http_client=http)
        r = investigate(s, api, "模拟服务")
    assert provider in r["mode"] and model in r["mode"]
    assert "test-" + prefix not in json.dumps(s.state)
    assert r["calls"] == 1 and "共同" in r["findings"][0]["text"]
    assert [x["status"] for x in s.state["attempts"] if x["tool"] == "引文复核"] == [
        "退回",
        "通过",
    ]


def test_provider_config(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "bailian")
    monkeypatch.setenv("OPENAI_API_KEY", "wrong")
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="DASHSCOPE_API_KEY"):
        client()
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test")
    monkeypatch.setenv("DASHSCOPE_MODEL", "custom")
    monkeypatch.setenv(
        "DASHSCOPE_BASE_URL", "https://workspace.example/compatible-mode/v1"
    )
    api = client()
    assert api.model == "custom"
    assert api.sdk.base_url.host == "workspace.example"
    api.sdk.close()
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        client("unknown")
