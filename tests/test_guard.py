# -*- coding: utf-8 -*-
"""guard fail-closed 口径测试（2026-11-26 修复：查询失败的店按不通过处理）。

修复前缺陷：error 行无 live_codes 被 online_max_code 跳过 → online_max 被拉低
→ 守卫静默放行（fail-open）。本组测试钉死新口径。
"""
from __future__ import annotations

import family.guard as g


def _rows(huawei_code=11, honor_error=False):
    rows = {
        "huawei": {"live_codes": [huawei_code], "live_names": ["1.9.1"],
                   "reviewing": [], "summary": "ok"},
        "honor": {"live_codes": [huawei_code], "live_names": ["1.9.1"],
                  "reviewing": [], "summary": "ok"},
    }
    if honor_error:
        rows["honor"] = {"error": "TimeoutError: 连接超时"}
    return rows


def _patch(monkeypatch, rows):
    monkeypatch.setattr(g, "query_all", lambda creds, pkg, stores=None: rows)


def test_pass_when_local_greater(monkeypatch):
    _patch(monkeypatch, _rows(huawei_code=11))
    r = g.guard({}, "com.x", 12)
    assert r["ok"] is True
    assert r["unverified"] == []
    assert r["online_max"] == 11


def test_block_when_local_not_greater(monkeypatch):
    _patch(monkeypatch, _rows(huawei_code=11))
    r = g.guard({}, "com.x", 11)
    assert r["ok"] is False
    assert "至少 12" in r["message"]


def test_query_failure_blocks_by_default(monkeypatch):
    """核心回归：一店查询失败 → 即使本地 code 大于已知线上，也必须拦截。"""
    _patch(monkeypatch, _rows(huawei_code=11, honor_error=True))
    r = g.guard({}, "com.x", 12)
    assert r["ok"] is False
    assert r["unverified"] == ["honor"]
    assert "fail-closed" in r["message"]
    assert "honor" in r["message"]


def test_query_failure_overridable_with_flag(monkeypatch):
    _patch(monkeypatch, _rows(huawei_code=11, honor_error=True))
    r = g.guard({}, "com.x", 12, allow_unverified=True)
    assert r["ok"] is True
    assert "人工豁免" in r["message"]
    assert r["unverified"] == ["honor"]  # 豁免也留痕


def test_code_block_wins_over_unverified(monkeypatch):
    """code 不够时优先报 code 拦截（比查询失败更根本）。"""
    _patch(monkeypatch, _rows(huawei_code=11, honor_error=True))
    r = g.guard({}, "com.x", 10)
    assert r["ok"] is False
    assert "至少 12" in r["message"]


def test_all_stores_error_blocks(monkeypatch):
    rows = {"huawei": {"error": "x"}, "honor": {"error": "y"}}
    _patch(monkeypatch, rows)
    r = g.guard({}, "com.x", 99)
    assert r["ok"] is False
    assert r["unverified"] == ["honor", "huawei"]
