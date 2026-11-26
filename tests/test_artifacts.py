# -*- coding: utf-8 -*-
"""Phase 3a 构建产物测试：渠道解析/yyb→qq/持久化 roundtrip/双 ABI（纯本地零凭证）。"""
import pytest
from family.artifacts import (
    parse_channel, store_for_channel, scan_to_artifacts,
    load_artifacts, save_artifacts, mapping_suggestions,
)
from family.model import Artifact


@pytest.mark.parametrize("fname,expect", [
    ("示例应用V1.9.1-huawei.apk", "huawei"),
    ("示例应用V1.9.1-honor.apk", "honor"),
    ("示例应用V1.9.1-xiaomi.apk", "xiaomi"),
    ("示例应用V1.9.1-oppo.apk", "oppo"),
    ("示例应用V1.9.1-vivo.apk", "vivo"),
    ("示例应用V1.9.1-yyb.apk", "yyb"),
    ("示例应用V1.9.1-qq.apk", "qq"),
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


def test_scan_to_artifacts_real_dist():
    """真实 dist 目录扫描（示例应用六包）——渠道全部匹配。"""
    import os
    d = "/Users/you/Documents/Projects/DemoRepo/dist/android"
    if not os.path.isdir(d):
        pytest.skip("本机无 dist 目录")
    items = scan_to_artifacts(d, "demoapp", "demoapp-android")
    assert len(items) == 6
    assert all(a.channel for a in items)          # 全部渠道识别
    assert {a.channel for a in items} == {"huawei", "honor", "oppo", "vivo", "xiaomi", "yyb"}
    yyb = next(a for a in items if a.channel == "yyb")
    assert yyb.abi == "dual-abi"                  # yyb 79MB 双 ABI
    assert all(a.abi == "arm64-only" for a in items if a.channel != "yyb")
