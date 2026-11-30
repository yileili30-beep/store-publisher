# -*- coding: utf-8 -*-
"""P3 统一看板与台账测试：台账 platform 分轨回写 + 上架状态回写 + list_tasks 纯 store。"""
import json

import family.release as R
from app_store.models import AuditState, Platform, StoreStatus, SubmitResult
from family.model import (Artifact, PlatformApp, Product, ReleaseItem,
                          ReleaseTask, Registry, StoreApp)


def _ledger(tmp_path, platform, channel, version, code, artifact, store_status="未上架"):
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    (repo / "build-log.jsonl").write_text(json.dumps({
        "platform": platform, "channel": channel, "version": version, "code": code,
        "artifact": artifact, "time": "2026-11-30T10:00:00", "store_status": store_status,
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(repo)


def _row(tmp_path):
    return json.loads((tmp_path / "repo" / "build-log.jsonl")
                      .read_text(encoding="utf-8").strip())


# ---- 台账 platform 分轨回写 ----

def test_writeback_harmony_platform(tmp_path):
    art = Artifact("app1-huawei-harmony-9", "app1-harmony", "hap", "1.3.0",
                   build_number="9", file_path="/d/x.app", channel="huawei-harmony")
    repo = _ledger(tmp_path, "harmony", "huawei-harmony", "1.3.0", 9, "/d/x.app")
    assert R.writeback_store_status(repo, art, "已提审") == "updated"
    assert _row(tmp_path)["store_status"] == "已提审"


def test_writeback_ios_platform_remote(tmp_path):
    """asc_build 无本地文件：用 remote_build_id 定位台账行（testflight: 前缀）。"""
    art = Artifact("app1-apple-5", "app1-ios", "asc_build", "1.9.1",
                   build_number="5", file_path="", remote_build_id="abc-123",
                   channel="apple")
    repo = _ledger(tmp_path, "ios", "apple", "1.9.1", 5, "testflight:abc-123")
    assert R.writeback_store_status(repo, art, "已提审") == "updated"
    assert _row(tmp_path)["store_status"] == "已提审"


def test_writeback_skips_wrong_platform(tmp_path):
    """harmony 产物不回写 android 台账行（分轨隔离）。"""
    art = Artifact("app1-huawei-harmony-9", "app1-harmony", "hap", "1.3.0",
                   build_number="9", file_path="/d/x.app", channel="huawei-harmony")
    repo = _ledger(tmp_path, "android", "huawei-harmony", "1.3.0", 9, "/d/x.app")
    assert R.writeback_store_status(repo, art, "已提审") == "no_row"


# ---- 上架状态回写 ----

class _LiveAdapter:
    platform = Platform.HONOR

    def check(self):
        return []

    def publish(self, release, dry_run=False):
        return SubmitResult(self.platform, True, "ok", remote_reference="r",
                            state=AuditState.SUBMITTED)

    def query_status(self, pkg):
        return StoreStatus(Platform.HONOR, pkg, state=AuditState.PUBLISHED,
                           live_version_codes=[12], audit_note="已上架")


def test_query_status_writeback_published(tmp_path, monkeypatch):
    """状态回查检测线上已含本次 code → 回写台账「已上架」。"""
    art = Artifact("app1-honor-12", "app1-android", "apk", "1.0.0", build_number="12",
                   file_path="/d/x.apk", channel="honor")
    repo = _ledger(tmp_path, "android", "honor", "1.0.0", 12, "/d/x.apk")
    reg = Registry(
        products=[Product(product_id="app1", name="测试")],
        platform_apps=[PlatformApp(platform_app_id="app1-android", product_id="app1",
                                   platform="android", package_identifier="com.test.app")],
        store_apps=[StoreApp(store_app_id="app1-honor", platform_app_id="app1-android",
                             store_id="honor")],
    )
    reg.artifacts.append(art)
    task = ReleaseTask(task_id="rt-1", product_id="app1", task_name="t", status="running",
                       created_at="2026-11-30", created_by="test")
    item = ReleaseItem(release_item_id="ri-1", task_id="rt-1", store_app_id="app1-honor",
                       artifact_id=art.artifact_id, status="submitted",
                       started_at="2026-11-30")
    reg.release_tasks.append(task)
    reg.release_items.append(item)
    monkeypatch.setattr(R, "save_registry", lambda reg, path=None: None)
    monkeypatch.setattr(R, "get_adapter", lambda store, creds: _LiveAdapter())
    out = R.query_task_status(reg, "rt-1", {}, repo=repo)
    assert out["stores"][0]["item_status"] == "published"
    assert _row(tmp_path)["store_status"] == "已上架"
    assert "✅" in out["stores"][0]["evidence"]["3_code_live"]


# ---- list_tasks 纯 store ----

def test_list_tasks_returns_clean_store():
    """list_tasks 返回纯 store_id（huawei-harmony 不截断、不带应用前缀）。"""
    reg = Registry(
        products=[Product(product_id="app1", name="测试")],
        platform_apps=[PlatformApp(platform_app_id="app1-harmony", product_id="app1",
                                   platform="harmony",
                                   package_identifier="com.test.app.huawei")],
        store_apps=[StoreApp(store_app_id="app1-huawei-harmony",
                             platform_app_id="app1-harmony", store_id="huawei-harmony")],
    )
    task = ReleaseTask(task_id="rt-1", product_id="app1", task_name="t", status="ready",
                       created_at="2026-11-30", created_by="test")
    item = ReleaseItem(release_item_id="ri-1", task_id="rt-1",
                       store_app_id="app1-huawei-harmony", artifact_id="a",
                       status="ready", started_at="2026-11-30")
    reg.release_tasks.append(task)
    reg.release_items.append(item)
    rows = R.list_tasks(reg)
    assert rows[0]["items"][0]["store"] == "huawei-harmony"
