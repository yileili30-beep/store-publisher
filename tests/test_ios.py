# -*- coding: utf-8 -*-
"""iOS TestFlight 接入（P2）测试：asc_build 入库/远端产物对账/提交时构建关联（纯本地零真实凭证）。"""
import json

import pytest

import family.release as R
from app_store.models import AuditState, Platform, SubmitResult
from family.artifacts import ingest_asc_build, load_artifacts, store_for_channel
from family.model import (Artifact, PlatformApp, Product, ReleaseItem,
                          ReleaseTask, Registry, StoreApp)
from family.release import _match_ledger_row, reconcile_artifact

APP = {"name": "测试应用", "package": "com.test.app",
       "stores": {"apple": {"app_id": "6500000000"}}}
BUILD = {"build_id": "asc-build-uuid-1", "version_name": "1.9.1",
         "build_number": "219", "processing_state": "VALID",
         "uploaded_date": "2026-11-24T02:00:00Z"}


def _ingest(tmp_path, monkeypatch, app=None, build=None):
    from family import artifacts as arts_mod
    monkeypatch.setattr(arts_mod, "ARTIFACTS_PATH", tmp_path / "artifacts.json")
    a = dict(app or APP, repo=str(tmp_path))
    return ingest_asc_build("app1", a, build or dict(BUILD))


# ---------- ingest_asc_build ----------

def test_ingest_asc_happy(tmp_path, monkeypatch):
    out = _ingest(tmp_path, monkeypatch)
    assert out["artifact_id"] == "app1-apple-219"
    assert out["store"] == "apple" and out["channel"] == "apple"
    assert out["file_path"] == "" and out["remote_build_id"] == "asc-build-uuid-1"
    arts = load_artifacts(tmp_path / "artifacts.json")
    assert len(arts) == 1
    a = arts[0]
    assert a.artifact_type == "asc_build" and a.platform_app_id == "app1-ios"
    assert a.package_identifier == "com.test.app" and a.channel == "apple"
    row = json.loads((tmp_path / "build-log.jsonl").read_text(encoding="utf-8").strip())
    assert row["platform"] == "ios" and row["channel"] == "apple"
    assert row["artifact"] == "testflight:asc-build-uuid-1" and row["code"] == 219


def test_ingest_asc_blocks_bad_build_number(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="构建号非法"):
        _ingest(tmp_path, monkeypatch, build=dict(BUILD, build_number="abc"))


def test_ingest_asc_blocks_missing_apple_id(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="未登记 App Store appId"):
        _ingest(tmp_path, monkeypatch, app={"name": "无苹果", "package": "com.test.app",
                                            "stores": {}})


def test_ingest_asc_blocks_processing(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="尚在处理中"):
        _ingest(tmp_path, monkeypatch, build=dict(BUILD, processing_state="PROCESSING"))


# ---------- reconcile（远端产物免本地对账） ----------

def _asc_art():
    return Artifact("app1-apple-219", "app1-ios", "asc_build", "1.9.1",
                    build_number="219", package_identifier="com.test.app",
                    file_path="", remote_build_id="asc-build-uuid-1",
                    channel="apple", created_at="2026-11-30T00:00:00")


def test_reconcile_asc_pass():
    r = reconcile_artifact(_asc_art(), repo="/nonexistent")
    assert r["ok"] is True and "远端 TestFlight" in r["reason"]


def test_reconcile_asc_missing_remote_id_hard_fail():
    art = _asc_art()
    art.remote_build_id = ""
    r = reconcile_artifact(art, repo="/nonexistent")
    assert r["ok"] is False and r["hard"] is True


def test_match_ledger_row_ios_platform():
    rows = [{"platform": "ios", "channel": "apple", "version": "1.9.1", "code": 219,
             "artifact": "testflight:x", "time": "2026-11-30T10:00:00"},
            {"platform": "android", "channel": "apple", "version": "1.9.1", "code": 219}]
    row = _match_ledger_row(rows, _asc_art())
    assert row and row["platform"] == "ios"


def test_apple_channel_maps_to_store():
    assert store_for_channel("apple") == "apple"


# ---------- submit_task：asc 构建关联传给苹果适配器 ----------

class _CaptureAdapter:
    platform = Platform.APPLE

    def __init__(self):
        self.captured = None

    def check(self):
        return []

    def publish(self, release, dry_run=False):
        self.captured = release
        return SubmitResult(self.platform, True, "Apple: 已提交审核",
                            remote_reference="asc-review-1", state=AuditState.SUBMITTED)


def test_submit_passes_apple_build_ref(tmp_path, monkeypatch):
    reg = Registry(
        products=[Product(product_id="app1", name="测试应用")],
        platform_apps=[PlatformApp(platform_app_id="app1-ios", product_id="app1",
                                   platform="ios", package_identifier="com.test.app")],
        store_apps=[StoreApp(store_app_id="app1-apple", platform_app_id="app1-ios",
                             store_id="apple")],
    )
    art = _asc_art()
    reg.artifacts.append(art)
    task = ReleaseTask(task_id="rt-1", product_id="app1", task_name="t",
                       status="ready", created_at="2026-11-30", created_by="test")
    item = ReleaseItem(release_item_id="ri-1", task_id="rt-1",
                       store_app_id="app1-apple", artifact_id=art.artifact_id,
                       status="ready", started_at="2026-11-30")
    reg.release_tasks.append(task)
    reg.release_items.append(item)
    monkeypatch.setattr(R, "save_registry", lambda reg, path=None: None)
    monkeypatch.setattr(R, "run_guard", lambda *a, **k: {
        "ok": True, "message": "✅ 通过", "unverified": [], "online_max": 0})
    fake = _CaptureAdapter()
    monkeypatch.setattr(R, "get_adapter", lambda store, creds: fake)

    out = R.submit_task(reg, "rt-1", creds={}, app=dict(APP, repo=str(tmp_path)),
                        notes="更新说明")
    assert out["ok"] is True
    rel = fake.captured
    assert rel.package_name == "com.test.app" and rel.apk_path == ""
    assert rel.metadata["apple_build"] == {"build_id": "asc-build-uuid-1",
                                           "build_number": "219",
                                           "version_name": "1.9.1"}
    assert out["results"][0]["store"] == "apple"
    assert item.status == "submitted"
