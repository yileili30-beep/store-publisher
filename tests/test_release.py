# -*- coding: utf-8 -*-
"""最小发布闭环测试：D-1 状态推导 / 台账对账与回写 / 重复提交阻断 / ReviewEvent 去重。

全部本地 mock：不触网、不调真实适配器、不写真实 registry（tmp_path 隔离）。
"""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

import family.release as R
from app_store.models import AuditState, Platform, StoreStatus, SubmitResult
from family.model import (Artifact, PlatformApp, Product, ReleaseItem,
                          ReleaseTask, Registry, StoreApp, load_registry)


# ---- 夹具 ----

def _mk_registry(tmp_path):
    return Registry(
        products=[Product(product_id="app1", name="测试应用")],
        platform_apps=[PlatformApp(platform_app_id="app1-android", product_id="app1",
                                   platform="android", package_identifier="com.test.app")],
        store_apps=[StoreApp(store_app_id="app1-honor", platform_app_id="app1-android",
                             store_id="honor"),
                    StoreApp(store_app_id="app1-vivo", platform_app_id="app1-android",
                             store_id="vivo")],
    )


def _mk_artifact(tmp_path, sha_of_file=True):
    apk = tmp_path / "测试V1.0.0-honor.apk"
    apk.write_bytes(b"fake-apk-bytes")
    return Artifact(
        artifact_id="app1-honor-12", platform_app_id="app1-android",
        artifact_type="apk", version="1.0.0", build_number="12",
        package_identifier="com.test.app", file_path=str(apk),
        channel="honor", abi="arm64-only", created_at="2026-11-26T00:00:00")


def _mk_ledger(tmp_path, art, sha=None, store_status="未上架"):
    repo = tmp_path / "repo"
    repo.mkdir(exist_ok=True)
    row = {"batch": "b1", "app": "测试", "platform": "android", "channel": "honor",
           "type": "TEST", "version": art.version, "code": int(art.build_number),
           "time": "2026-11-26T10:00:00", "artifact": art.file_path,
           "sha256": sha if sha is not None else R._sha256(art.file_path),
           "store_status": store_status}
    (repo / "build-log.jsonl").write_text(
        json.dumps({"platform": "android", "channel": "huawei", "version": "9.9.9",
                    "code": 1, "store_status": "已上架"}, ensure_ascii=False) + "\n"
        + json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(repo)


class _FakeAdapter:
    platform = Platform.HONOR

    def __init__(self, ok=True, state=AuditState.SUBMITTED, live_codes=None):
        self._ok, self._state, self._live = ok, state, live_codes or [11]

    def check(self):
        return []

    def publish(self, release, dry_run=False):
        return SubmitResult(self.platform, self._ok,
                            "荣耀: 提审成功" if self._ok else "荣耀: 提审失败",
                            remote_reference="ref-123" if self._ok else "",
                            state=self._state)

    def query_status(self, pkg):
        return StoreStatus(Platform.HONOR, pkg, state=self._state,
                           live_version_codes=self._live, audit_note="审核中")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """隔离环境：tmp registry + fake 适配器 + 假 guard（默认通过）。"""
    reg_path = tmp_path / "registry.json"
    monkeypatch.setattr(R, "save_registry", lambda reg, path=None: _save(reg, reg_path))
    monkeypatch.setattr(R, "run_guard", lambda *a, **k: {
        "ok": True, "message": "✅ 通过", "unverified": [], "online_max": 11})
    fake = _FakeAdapter()
    monkeypatch.setattr(R, "get_adapter", lambda store, creds: fake)
    return {"reg": _mk_registry(tmp_path), "tmp": tmp_path, "fake": fake,
            "reg_path": reg_path}


def _save(reg, path):
    reg.validate()
    path.write_text(json.dumps(reg.to_dict(), ensure_ascii=False), encoding="utf-8")
    return path


APP = {"name": "测试应用", "package": "com.test.app", "repo": ""}


# ---- D-1 父状态推导 ----

def _item(status):
    return ReleaseItem(release_item_id="ri", task_id="rt", store_app_id="s",
                       artifact_id="a", status=status)


def test_derive_status_d1_table():
    assert R.derive_task_status([]) == "draft"
    assert R.derive_task_status([_item("ready")]) == "ready"
    assert R.derive_task_status([_item("ready"), _item("submitted")]) == "running"
    assert R.derive_task_status([_item("submitted"), _item("submitted")]) == "succeeded"
    assert R.derive_task_status([_item("submitted"), _item("submit_failed")]) == "partially_succeeded"
    assert R.derive_task_status([_item("submit_failed")]) == "failed"
    assert R.derive_task_status([_item("published"), _item("failed")]) == "partially_succeeded"


# ---- 台账对账 ----

def test_reconcile_pass(tmp_path):
    art = _mk_artifact(tmp_path)
    repo = _mk_ledger(tmp_path, art)
    r = R.reconcile_artifact(art, repo)
    assert r["ok"] is True and "通过" in r["reason"]


def test_reconcile_sha_mismatch_hard_block(tmp_path):
    art = _mk_artifact(tmp_path)
    repo = _mk_ledger(tmp_path, art, sha="0" * 64)
    r = R.reconcile_artifact(art, repo, allow_no_ledger=True)  # 豁免也救不了
    assert r["ok"] is False and r["hard"] is True and "不一致" in r["reason"]


def test_reconcile_no_ledger_needs_override(tmp_path):
    art = _mk_artifact(tmp_path)
    r = R.reconcile_artifact(art, str(tmp_path / "nowhere"))
    assert r["ok"] is False
    r2 = R.reconcile_artifact(art, str(tmp_path / "nowhere"), allow_no_ledger=True)
    assert r2["ok"] is True and "豁免" in r2["reason"]


def test_reconcile_missing_file_blocks(tmp_path):
    art = _mk_artifact(tmp_path)
    art = replace(art, file_path=str(tmp_path / "gone.apk"))
    r = R.reconcile_artifact(art, str(tmp_path), allow_no_ledger=True)
    assert r["ok"] is False and "不存在" in r["reason"]


# ---- 台账回写 ----

def test_writeback_updates_and_idempotent(tmp_path):
    art = _mk_artifact(tmp_path)
    repo = _mk_ledger(tmp_path, art)
    assert R.writeback_store_status(repo, art, "已提审") == "updated"
    assert R.writeback_store_status(repo, art, "已提审") == "noop"  # 幂等
    rows = [json.loads(l) for l in (tmp_path / "repo" / "build-log.jsonl")
            .read_text(encoding="utf-8").splitlines()]
    assert rows[1]["store_status"] == "已提审"
    assert rows[0]["store_status"] == "已上架"  # 其他行零改动


def test_writeback_no_ledger(tmp_path):
    art = _mk_artifact(tmp_path)
    assert R.writeback_store_status(str(tmp_path / "none"), art, "已提审") == "no_ledger"


# ---- 任务流 ----

def _create(env, tmp_path):
    art = _mk_artifact(tmp_path)
    repo = _mk_ledger(tmp_path, art)
    app = dict(APP, repo=repo)
    task, items, recons = R.create_task(env["reg"], "app1", app, [("honor", art)], repo)
    return task, items[0], app


def test_create_task_happy(env, tmp_path):
    task, item, _ = _create(env, tmp_path)
    assert task.status == "ready" and item.status == "ready"
    assert any(a.artifact_id == "app1-honor-12" for a in env["reg"].artifacts)
    assert any(e.action == "precheck" for e in env["reg"].publish_events)


def test_create_multi_store_atomic_block(env, tmp_path):
    """多店创建原子性：一店产物核验不过 → 整体不落盘。"""
    art_ok = _mk_artifact(tmp_path)
    repo = _mk_ledger(tmp_path, art_ok)
    from dataclasses import replace as _r
    art_bad = _r(art_ok, artifact_id="app1-vivo-12", channel="vivo",
                 file_path=str(tmp_path / "gone.apk"))
    with pytest.raises(R.ReleaseError, match="vivo"):
        R.create_task(env["reg"], "app1", dict(APP, repo=repo),
                      [("honor", art_ok), ("vivo", art_bad)], repo)
    assert not env["reg"].release_tasks and not env["reg"].release_items


def test_create_blocks_on_sha_mismatch(env, tmp_path):
    art = _mk_artifact(tmp_path)
    repo = _mk_ledger(tmp_path, art, sha="f" * 64)
    with pytest.raises(R.ReleaseError, match="不一致"):
        R.create_task(env["reg"], "app1", APP, [("honor", art)], repo)
    assert not env["reg"].release_tasks  # 硬阻断不落任何记录


def test_submit_happy_and_writeback(env, tmp_path):
    task, item, app = _create(env, tmp_path)
    out = R.submit_task(env["reg"], task.task_id, {}, app, notes="测试更新")
    assert out["ok"] is True and out["results"][0]["remote_reference"] == "ref-123"
    assert item.status == "submitted"
    assert out["task_status"] == "succeeded"
    assert out["results"][0]["ledger_writeback"] == "updated"
    actions = [e.action for e in env["reg"].publish_events]
    assert "submit" in actions and "ledger_writeback" in actions


def test_submit_guard_scoped_to_selected_stores(env, tmp_path, monkeypatch):
    """2026-11-26 拍板：守卫只查任务选择的市场（单店任务不查六店）。"""
    task, item, app = _create(env, tmp_path)
    seen = {}
    def spy_guard(creds, pkg, code, stores=None, allow_unverified=False):
        seen["stores"] = stores
        return {"ok": True, "message": "ok", "unverified": [], "online_max": 11}
    monkeypatch.setattr(R, "run_guard", spy_guard)
    R.submit_task(env["reg"], task.task_id, {}, app)
    assert seen["stores"] == ["honor"]  # 单店任务只查 honor，不查全渠道


def test_submit_duplicate_blocked(env, tmp_path):
    task, item, app = _create(env, tmp_path)
    R.submit_task(env["reg"], task.task_id, {}, app)
    with pytest.raises(R.ReleaseError, match="重复提交拦截"):
        R.submit_task(env["reg"], task.task_id, {}, app)


def test_submit_partial_failure_and_retry_only_failed(env, tmp_path, monkeypatch):
    """多店：一店失败一店成功 → partially_succeeded；重试只跑失败店，成功店跳过。"""
    art_h = _mk_artifact(tmp_path)
    from dataclasses import replace as _r
    vivo_apk = tmp_path / "测试V1.0.0-vivo.apk"
    vivo_apk.write_bytes(b"fake-vivo-apk")
    art_v = _r(art_h, artifact_id="app1-vivo-12", channel="vivo", file_path=str(vivo_apk))
    repo = _mk_ledger(tmp_path, art_h)
    with open(tmp_path / "repo" / "build-log.jsonl", "a", encoding="utf-8") as f:  # 补 vivo 台账行
        f.write(json.dumps({"platform": "android", "channel": "vivo", "version": "1.0.0",
                            "code": 12, "time": "2026-11-26T10:01:00",
                            "artifact": str(vivo_apk), "sha256": R._sha256(str(vivo_apk)),
                            "store_status": "未上架"}, ensure_ascii=False) + "\n")
    app = dict(APP, repo=repo)
    task, items, _ = R.create_task(env["reg"], "app1", app,
                                   [("honor", art_h), ("vivo", art_v)], repo)
    calls = []
    class FlakyAdapter(_FakeAdapter):
        def publish(self, release, dry_run=False):
            calls.append(release.apk_path)
            if "vivo" in str(release.apk_path) and len(calls) <= 2:
                return SubmitResult(self.platform, False, "vivo: 网络超时", state=AuditState.UNKNOWN)
            return super().publish(release, dry_run=dry_run)
    monkeypatch.setattr(R, "get_adapter", lambda store, creds: FlakyAdapter())
    out = R.submit_task(env["reg"], task.task_id, {}, app)
    assert out["ok"] is False
    assert out["task_status"] == "partially_succeeded"   # D-1：一成功一失败
    # 重试：已提交店跳过，只重跑失败店
    out2 = R.submit_task(env["reg"], task.task_id, {}, app)
    assert out2["skipped_submitted"] == ["honor"]
    assert out2["task_status"] == "succeeded"


def test_submit_dry_run_zero_persistence(env, tmp_path):
    task, item, app = _create(env, tmp_path)
    n_events = len(env["reg"].publish_events)
    out = R.submit_task(env["reg"], task.task_id, {}, app, dry_run=True)
    assert out["dry_run"] is True and out["ok"] is True
    assert item.status == "ready"  # 状态不变
    assert len(env["reg"].publish_events) == n_events  # 零落盘


def test_submit_guard_block(env, tmp_path, monkeypatch):
    task, item, app = _create(env, tmp_path)
    monkeypatch.setattr(R, "run_guard", lambda *a, **k: {
        "ok": False, "message": "❌ 拦截：本地 12 ≤ 线上最大 12", "unverified": []})
    with pytest.raises(R.ReleaseError, match="版本守卫拦截"):
        R.submit_task(env["reg"], task.task_id, {}, app)
    assert item.status == "ready"  # 拦截不产生副作用


def test_app_key_for_task(env, tmp_path):
    """--app 陷阱修复：任务自身携带 app 身份（product_id），submit/status 可缺省推导。"""
    task, item, app = _create(env, tmp_path)
    assert R.app_key_for_task(env["reg"], task.task_id) == "app1"


def test_discard_task_removes_items_and_events(env, tmp_path):
    task, item, app = _create(env, tmp_path)
    out = R.discard_task(env["reg"], task.task_id)
    assert out["removed_items"] == 1 and out["removed_events"] >= 1
    assert not env["reg"].release_tasks and not env["reg"].release_items
    assert not env["reg"].publish_events and not env["reg"].review_events


def test_discard_blocks_task_with_submitted_item(env, tmp_path):
    """已提审的任务是历史，不可废弃（防抹账）。"""
    task, item, app = _create(env, tmp_path)
    R.submit_task(env["reg"], task.task_id, {}, app, notes="x")
    with pytest.raises(R.ReleaseError, match="不可废弃"):
        R.discard_task(env["reg"], task.task_id)


def test_status_review_event_dedup_and_code_flip(env, tmp_path):
    task, item, app = _create(env, tmp_path)
    R.submit_task(env["reg"], task.task_id, {}, app)
    env["fake"]._state = AuditState.REVIEWING
    out1 = R.query_task_status(env["reg"], task.task_id, {})["stores"][0]
    assert out1["event_recorded"] is True
    assert out1["normalized"] == "in_review"
    out2 = R.query_task_status(env["reg"], task.task_id, {})["stores"][0]  # 同日同状态
    assert out2["event_recorded"] is False
    assert len([e for e in env["reg"].review_events]) == 1
    # 线上 code 翻转 → 三证链闭环
    env["fake"]._state = AuditState.PUBLISHED
    env["fake"]._live = [12]
    out3 = R.query_task_status(env["reg"], task.task_id, {})
    assert out3["stores"][0]["item_status"] == "published"
    assert out3["task_status"] == "succeeded"
    assert "✅" in out3["stores"][0]["evidence"]["3_code_live"]


def test_status_reject_reason_recorded(env, tmp_path):
    task, item, app = _create(env, tmp_path)
    R.submit_task(env["reg"], task.task_id, {}, app)
    env["fake"]._state = AuditState.REJECTED
    out = R.query_task_status(env["reg"], task.task_id, {})["stores"][0]
    assert out["normalized"] == "rejected"
    ev = env["reg"].review_events[-1]
    assert ev.reason_source == "api" and ev.raw_state == "rejected"


def test_release_history_includes_events_and_filters(env, tmp_path):
    """发布记录（域6）：任务+子项+事件流水，倒序、可按应用过滤、纯读零落盘。"""
    task, item, app = _create(env, tmp_path)
    R.submit_task(env["reg"], task.task_id, {}, app, notes="x")
    before = len(env["reg"].publish_events) + len(env["reg"].review_events)

    hist = R.release_history(env["reg"])
    assert len(hist) == 1
    row = hist[0]
    assert row["task_id"] == task.task_id and row["app"] == "app1"
    assert row["status"] == "succeeded"          # D-1 派生，与列表页一致（提审成功=succeeded）
    assert row["created_at"] and row["items"][0]["store"] == "honor"
    actions = [e["action"] for e in row["items"][0]["publish_events"]]
    assert "submit" in actions and "precheck" in actions

    assert R.release_history(env["reg"], "other-app") == []   # 应用过滤
    after = len(env["reg"].publish_events) + len(env["reg"].review_events)
    assert after == before                                     # 纯读零落盘


def test_release_history_sorted_desc(env, tmp_path):
    task1, _, app = _create(env, tmp_path)
    env["reg"].release_tasks[0].created_at = "2026-11-20T10:00:00"
    t2 = ReleaseTask(task_id="rt-app1-honor-20261127", product_id="app1",
                     task_name="第二次", status="ready", created_at="2026-11-27T09:00:00")
    env["reg"].release_tasks.append(t2)
    hist = R.release_history(env["reg"])
    assert [h["task_id"] for h in hist] == ["rt-app1-honor-20261127", task1.task_id]
