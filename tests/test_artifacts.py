# -*- coding: utf-8 -*-
"""Phase 3a 构建产物测试：渠道解析/yyb→qq/持久化 roundtrip/双 ABI（纯本地零凭证）。"""
import pytest
from family.artifacts import (
    parse_channel, store_for_channel, scan_to_artifacts,
    load_artifacts, save_artifacts, mapping_suggestions,
    remove_artifact, prune_missing,
)
from family.model import Artifact


@pytest.mark.parametrize("fname,expect", [
    ("demoV1.0.0-huawei.apk", "huawei"),
    ("demoV1.0.0-honor.apk", "honor"),
    ("demoV1.0.0-xiaomi.apk", "xiaomi"),
    ("demoV1.0.0-oppo.apk", "oppo"),
    ("demoV1.0.0-vivo.apk", "vivo"),
    ("demoV1.0.0-yyb.apk", "yyb"),
    ("demoV1.0.0-qq.apk", "qq"),
    ("app-release.apk", None),          # 无渠道标识 → 不猜
    ("random-tool.apk", None),
])
def test_parse_channel(fname, expect):
    assert parse_channel(fname) == expect


def test_yyb_maps_to_qq():
    """应用宝命名决议：文件名 yyb → store_id qq。"""
    assert store_for_channel("yyb") == "qq"
    assert store_for_channel("qq") == "qq"


def test_dual_abi_note():
    items = [Artifact("x-yyb-11", "p-android", "apk", "1.9.1", build_number="11",
                      file_path="/d/x-yyb.apk", channel="yyb", abi="dual-abi")]
    sug = mapping_suggestions(items)
    assert "apk32/apk64" in sug["x-yyb-11"]["note"]


def test_persist_roundtrip(tmp_path):
    p = tmp_path / "artifacts.json"
    items = [Artifact("x-huawei-11", "p-android", "apk", "1.9.1", build_number="11",
                      file_path="/d/x-huawei.apk", channel="huawei", abi="arm64-only")]
    save_artifacts(items, p)
    loaded = load_artifacts(p)
    assert len(loaded) == 1 and loaded[0].channel == "huawei" and loaded[0].version == "1.9.1"


def test_same_channel_new_version_overwrites(tmp_path):
    p = tmp_path / "artifacts.json"
    save_artifacts([Artifact("x-huawei-11", "p", "apk", "1.9.1", build_number="11", file_path="/d/a", channel="huawei")], p)
    save_artifacts([Artifact("x-huawei-12", "p", "apk", "1.9.2", build_number="12", file_path="/d/b", channel="huawei")], p)
    loaded = load_artifacts(p)
    assert len(loaded) == 2 and {a.version for a in loaded} == {"1.9.1", "1.9.2"}  # 按 version 键共存


def test_scan_to_artifacts_maps_channels(monkeypatch):
    """扫描行 → Artifact 列表：渠道映射 + 无标识不猜（androguard 解析层独立，此处 mock）。"""
    import family.dist_scan as ds
    rows = [
        {"file": "demoV1.0.0-huawei.apk", "path": "/d/demoV1.0.0-huawei.apk",
         "package": "com.example.demo", "version_name": "1.0.0", "version_code": 11,
         "abi_kind": "arm64-only"},
        {"file": "demoV1.0.0-yyb.apk", "path": "/d/demoV1.0.0-yyb.apk",
         "package": "com.example.demo", "version_name": "1.0.0", "version_code": 11,
         "abi_kind": "dual-abi"},
        {"file": "plain-release.apk", "path": "/d/plain-release.apk",
         "package": "com.example.demo", "version_name": "1.0.0", "version_code": 10,
         "abi_kind": "arm64-only"},
    ]
    monkeypatch.setattr(ds, "scan_dir", lambda d: rows)
    items = scan_to_artifacts("/d", "demo-app", "demo-app-android")
    assert len(items) == 3
    assert {a.channel for a in items[:2]} == {"huawei", "yyb"}
    assert items[0].abi == "arm64-only" and items[1].abi == "dual-abi"
    assert items[2].channel == ""           # 无渠道标识 → 人工确认，不猜


def test_prune_missing_clears_gone_keeps_live(tmp_path):
    """保留规则清了旧包后：指向缺失文件的登记被清，存在的保留；远端（无路径）保留。"""
    live = tmp_path / "live.apk"; live.write_bytes(b"x")
    items = [
        Artifact("a-honor-8", "p", "apk", "1.3.0", build_number="8",
                 file_path=str(live), channel="honor"),
        Artifact("a-honor-7", "p", "apk", "1.2.3", build_number="7",
                 file_path=str(tmp_path / "gone.apk"), channel="honor"),
        Artifact("a-remote-1", "p", "apk", "1.0.0", build_number="1",
                 file_path="", channel=""),
    ]
    p = tmp_path / "artifacts.json"
    save_artifacts(items, p)
    removed = prune_missing(p)
    assert removed == ["a-honor-7"]
    assert [a.artifact_id for a in load_artifacts(p)] == ["a-honor-8", "a-remote-1"]


def test_remove_artifact_single_and_miss(tmp_path):
    p = tmp_path / "artifacts.json"
    save_artifacts([Artifact("x-huawei-11", "p", "apk", "1.9.1", build_number="11",
                             file_path="/d/x.apk", channel="huawei")], p)
    assert remove_artifact("no-such", p) is False
    assert remove_artifact("x-huawei-11", p) is True
    assert load_artifacts(p) == []
