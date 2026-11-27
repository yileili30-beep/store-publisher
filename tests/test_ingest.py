# -*- coding: utf-8 -*-
"""认包上传链路测试（2026-11-27 拍板①-⑤）：包名/渠道硬阻断、版本守卫分级、入库三件套。

解析层（androguard）全部 mock——引擎比对与入库逻辑是验收对象。
"""
import json

import pytest

import family.artifacts as A
from family.artifacts import ingest_apk


@pytest.fixture
def env(tmp_path, monkeypatch):
    """隔离环境：假解析（包名/渠道可指定）+ tmp dist/台账/产物库。"""
    state = {"package": "com.example.growth", "version_name": "1.3.0",
             "version_code": 8, "label": "示例应用", "channel": "honor"}
    monkeypatch.setattr("app_store.apk_meta.parse_apk",
                        lambda p: {k: state[k] for k in
                                   ("package", "version_name", "version_code", "label")}
                        | {"package_name": state["package"]})
    monkeypatch.setattr("family.dist_scan.apk_manifest_channel", lambda p: state["channel"])
    monkeypatch.setattr("family.dist_scan.apk_abis", lambda p: ["arm64-v8a"])
    monkeypatch.setattr(A, "ARTIFACTS_PATH", tmp_path / "artifacts.json")
    src = tmp_path / "upload-tmp.apk"
    src.write_bytes(b"fake-apk-bytes")
    app = {"name": "示例应用", "package": "com.example.growth",
           "repo": str(tmp_path / "repo"), "dist": "dist/android"}
    (tmp_path / "repo").mkdir()
    return {"state": state, "src": str(src), "app": app, "tmp": tmp_path}


def _ingest(env, store="honor", creds=None):
    return ingest_apk("demoapp", env["app"], store, env["src"],
                      "示例应用V1.3.0-honor.apk", creds=creds)


def test_package_mismatch_hard_blocked_nothing_saved(env):
    env["state"]["package"] = "com.example.invoice"  # 传错 App 的包
    with pytest.raises(ValueError, match="包名不匹配.*已拦截"):
        _ingest(env)
    assert not (env["tmp"] / "repo" / "dist").exists()          # 未落盘
    assert not (env["tmp"] / "repo" / "build-log.jsonl").exists()  # 未入账
    assert not (env["tmp"] / "artifacts.json").exists()            # 未登记


def test_channel_mismatch_hard_blocked(env):
    with pytest.raises(ValueError, match="渠道不匹配.*已拦截"):
        _ingest(env, store="vivo")  # 包内 honor ≠ 所选 vivo


def test_no_channel_hard_blocked(env):
    env["state"]["channel"] = ""
    with pytest.raises(ValueError, match="未解析到渠道标识"):
        ingest_apk("demoapp", env["app"], "honor", env["src"], "无渠道后缀.apk")


def test_success_saves_dist_artifact_ledger(env):
    out = _ingest(env)
    assert all(c["ok"] for c in out["checks"])
    assert [c["name"] for c in out["checks"]] == ["包名匹配", "渠道匹配", "版本守卫", "SHA256"]
    dest = env["tmp"] / "repo" / "dist" / "android" / "示例应用V1.3.0-honor.apk"
    assert dest.is_file() and out["file_path"] == str(dest)
    arts = A.load_artifacts(env["tmp"] / "artifacts.json")
    assert len(arts) == 1 and arts[0].artifact_id == "demoapp-honor-8"
    assert arts[0].channel == "honor" and arts[0].abi == "arm64-only"
    rows = [json.loads(l) for l in
            (env["tmp"] / "repo" / "build-log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[0]["channel"] == "honor" and rows[0]["code"] == 8
    assert rows[0]["sha256"] == out["sha256"] and rows[0]["store_status"] == "未上架"
    assert rows[0]["batch"].startswith("upload-")


def test_guard_definitive_fail_blocks(env, monkeypatch):
    import family.guard as G
    monkeypatch.setattr(G, "guard", lambda *a, **k: {
        "ok": False, "message": "❌ 拦截：本地 8 ≤ 线上最大 8", "unverified": []})
    with pytest.raises(ValueError, match="版本守卫拦截"):
        _ingest(env, creds={"fake": 1})
    assert not (env["tmp"] / "repo" / "dist").exists()


def test_guard_query_failure_passes_with_badge(env, monkeypatch):
    """查询失败不拦（提交时 guard 仍 fail-closed），checks 里标未验证。"""
    import family.guard as G
    monkeypatch.setattr(G, "guard", lambda *a, **k: {
        "ok": False, "message": "查询失败", "unverified": ["honor"]})
    out = _ingest(env, creds={"fake": 1})
    guard_check = [c for c in out["checks"] if c["name"] == "版本守卫"][0]
    assert guard_check["ok"] is True and "未验证" in guard_check["detail"]


def test_inspect_identifies_app_channel_store(env, monkeypatch):
    """主流程前两步：纯解析识别应用/渠道/推荐市场，零落盘零网络。"""
    from family.artifacts import inspect_apk
    out = inspect_apk(env["src"], "示例应用V1.3.0-honor.apk")
    assert out["package"] == "com.example.growth"
    assert out["channel"] == "honor" and out["recommended_store"] == "honor"
    assert out["matched_app"]["key"] == "demoapp"
    assert not (env["tmp"] / "repo" / "dist").exists()  # 识别零落盘


def test_inspect_unknown_package_returns_none_app(env):
    env["state"]["package"] = "com.example.unknown"
    from family.artifacts import inspect_apk
    out = inspect_apk(env["src"], "x.apk")
    assert out["matched_app"] is None  # 前端据此引导登记新应用
