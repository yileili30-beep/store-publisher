# -*- coding: utf-8 -*-
"""family 薄接口层测试（W1）：真 HTTP server + mock family 函数。

薄壳验收标准：接口只做「收参→调函数→返回 JSON」，业务逻辑正确性由
test_release.py 等引擎层测试保证，此处只验参数传递与错误映射。
"""
from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from app_store.web import Handler


@pytest.fixture
def server(tmp_path, monkeypatch):
    """临时配置起真 server（无 board.json = 本机模式免登录），端口随机。"""
    monkeypatch.setattr(Handler, "credentials_path", str(tmp_path / "creds.json"))
    monkeypatch.setattr(Handler, "catalog_path", str(tmp_path / "catalog.json"))
    monkeypatch.setattr(Handler, "board_config_path", str(tmp_path / "board.json"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 绕开环境代理，直连本机


def _get(base, path):
    with _OPENER.open(base + path, timeout=10) as r:
        return json.loads(r.read())


def _post(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with _OPENER.open(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_family_apps_lists_registry(server):
    out = _get(server, "/api/family/apps")
    keys = [a["key"] for a in out["apps"]]
    assert "demo-app" in keys  # 中性种子（真实应用走本地覆盖层，不入库）


def test_family_artifacts_unknown_app_404(server):
    with pytest.raises(urllib.error.HTTPError) as ei:
        _get(server, "/api/family/artifacts?app=nope")
    assert ei.value.code == 404


def test_release_create_passes_params(server, monkeypatch):
    """create 端点把 app/stores 原样传给引擎，引擎结果原样返回。"""
    import family.release as R
    seen = {}

    class _Task:
        task_id, status = "rt-demo-1", "ready"

    def fake_create(reg, app_key, app, store_arts, repo, allow_no_ledger=False):
        seen.update(app_key=app_key, stores=[s for s, _ in store_arts], repo=repo)
        art = store_arts[0][1]
        return _Task(), [], [{"ok": True, "reason": "台账对账通过", "sha256": "x" * 64}]

    monkeypatch.setattr(R, "pick_store_artifacts",
                        lambda arts, stores, aid="": [(s, _FakeArt()) for s in stores])
    monkeypatch.setattr(R, "create_task", fake_create)
    monkeypatch.setattr("family.model.load_registry", lambda *a, **k: object())
    status, out = _post(server, "/api/family/release/create",
                        {"app": "demo-app", "stores": ["honor"]})
    assert status == 200 and out["ok"] is True and out["task_id"] == "rt-demo-1"
    assert seen["app_key"] == "demo-app" and seen["stores"] == ["honor"]
    assert seen["repo"].endswith("repos/demo-app")  # repo 来自注册表条目


def test_release_create_missing_params_400(server):
    status, out = _post(server, "/api/family/release/create", {"app": "demo-app"})
    assert status == 400 and "stores" in out["error"]


def test_release_submit_derives_app_from_task(server, monkeypatch):
    """submit 端点必须经 app_key_for_task 推导（--app 陷阱修复的 web 侧保证）。"""
    import family.release as R
    seen = {}
    monkeypatch.setattr(R, "app_key_for_task", lambda reg, tid: seen.setdefault("task", tid) and "demo-app")
    monkeypatch.setattr("family.model.load_registry", lambda *a, **k: object())
    monkeypatch.setattr("app_store.web.load_credentials", lambda *a, **k: {})
    monkeypatch.setattr(R, "submit_task",
                        lambda reg, tid, creds, app, **kw: {"ok": True, "task_id": tid,
                                                            "dry_run": kw.get("dry_run"),
                                                            "results": [], "task_status": "ready",
                                                            "skipped_submitted": []})
    status, out = _post(server, "/api/family/release/submit",
                        {"task_id": "rt-x-1", "dry_run": True})
    assert status == 200 and out["ok"] is True and out["dry_run"] is True
    assert seen["task"] == "rt-x-1"


def test_apps_register_writes_overlay(server, tmp_path, monkeypatch):
    import family.apps as apps
    monkeypatch.setattr(apps, "OVERLAY_PATH", tmp_path / "family-apps.json")
    try:
        status, out = _post(server, "/api/family/apps/register",
                            {"key": "demo", "name": "演示", "package": "com.demo.app",
                             "stores": {"qq": {"app_id": "1"}}})
        assert status == 200 and out["ok"] is True
        assert apps.get_app("demo")["package"] == "com.demo.app"
    finally:
        apps.reload_apps()


class _FakeArt:
    artifact_id = "demo-honor-1"
    version, build_number = "1.0.0", "1"
