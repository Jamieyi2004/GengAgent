import numpy as np
import pytest

from evidence import ROOT, load, sha
from verify_public import notices, residual, stats

BASE = ROOT / "reports/validation"


@pytest.mark.parametrize("name,n", [("Agent-Reflex", 900), ("ENGRAM", 400)])
def test_public_holdout(name, n):
    record = load(BASE / "results.json")["figures"][name]
    path = BASE / (name + ".npy")
    assert sha(path.read_bytes()) == record["coordinate_sha256"]
    y = np.load(path, allow_pickle=False)
    for k, hits in [("target", n), ("control", 0)]:
        actual = residual(y, record[k]["seed"])["test"]
        assert actual["n"] == n and actual["within"] == hits
        assert actual["rmse"] == pytest.approx(record[k]["test"]["rmse"])
    mean = stats(y[:, -1] - y[:, :-1].mean(1))
    assert mean["within"] == (6 if n == 900 else 160)


def test_corrections():
    a, b, c, d = notices()
    assert a["relations"][0][1] == b["relations"][0][1]
    assert [x["relations"][0][0] for x in (a, b, c, d)] == [
        "correction",
        "retraction",
        "retraction",
        "correction",
    ]
