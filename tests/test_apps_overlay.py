# -*- coding: utf-8 -*-
"""注册表覆盖层测试（域1：collector 验证通过自动登记，种子代码不动）。"""
import json

import pytest

import family.apps as apps


@pytest.fixture
def overlay(tmp_path, monkeypatch):
    """隔离覆盖层路径；测试后恢复原合并视图（FAMILY_APPS 是模块级单例）。"""
    monkeypatch.setattr(apps, "OVERLAY_PATH", tmp_path / "family-apps.json")
    yield tmp_path / "family-apps.json"
    apps.reload_apps()  # 恢复真实覆盖层视图，防污染其他测试


def test_upsert_new_app(overlay):
    apps.upsert_app("demo", {"name": "演示", "package": "com.demo.app",
                             "stores": {"qq": {"app_id": "123"}}})
    got = apps.get_app("demo")
    assert got["package"] == "com.demo.app" and got["stores"]["qq"]["app_id"] == "123"
    assert json.loads(overlay.read_text(encoding="utf-8"))["demo"]["name"] == "演示"


def test_upsert_merges_over_seed_without_touching_it(overlay):
    """覆盖层给种子应用补店：seed 的 qq 保留，新增 honor；_SEED_APPS 本体不变。"""
    seed_stores_before = dict(apps._SEED_APPS["demo-app"]["stores"])
    apps.upsert_app("demo-app", {"stores": {"honor": {"app_id": "999"}}})
    merged = apps.get_app("demo-app")
    assert merged["stores"]["qq"]["app_id"] == "1111000000"   # 种子保留
    assert merged["stores"]["honor"]["app_id"] == "999"       # 覆盖层补充
    assert apps._SEED_APPS["demo-app"]["stores"] == seed_stores_before  # 种子未动


def test_upsert_requires_package(overlay):
    with pytest.raises(ValueError, match="package"):
        apps.upsert_app("bad", {"name": "缺包名"})


def test_corrupt_overlay_falls_back_to_seed(overlay):
    overlay.write_text("{不是json", encoding="utf-8")
    apps.reload_apps()
    assert "demo-app" in apps.FAMILY_APPS  # 种子仍在，不崩
