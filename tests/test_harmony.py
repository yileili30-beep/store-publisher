# -*- coding: utf-8 -*-
"""鸿蒙接入（P1）测试：HAP 解析/认包入库/凭证注入/适配器别名与 .hap 路由（纯本地零真实凭证）。"""
import json
import zipfile
import pathlib

import pytest

from family.artifacts import (
    harmony_package_of, inspect_hap, ingest_hap, load_artifacts, store_for_channel,
)
from family.dist_scan import hap_manifest_info
from family.model import Artifact
from family.release import _match_ledger_row, _store_of
from family.model import ReleaseItem, ReleaseTask


def _make_hap(tmp_path, bundle="com.example.demo.huawei", vname="1.0.0", vcode=1,
              name="demo.hap", with_pack_info=True):
    """造一个最小合法 HAP（zip + pack.info[/module.json]）。"""
    p = tmp_path / name
    pack_info = {"summary": {"app": {"bundleName": bundle, "bundleType": "app",
                                     "version": {"code": vcode, "name": vname}}}}
    module_json = {"app": {"bundleName": bundle, "versionName": vname, "versionCode": vcode}}
    with zipfile.ZipFile(p, "w") as z:
        if with_pack_info:
            z.writestr("pack.info", json.dumps(pack_info))
        z.writestr("module.json", json.dumps(module_json))
    return str(p)


# ---------- dist_scan.hap_manifest_info ----------

def test_hap_manifest_info_pack_info(tmp_path):
    hap = _make_hap(tmp_path, vname="2.0.0", vcode=12)
    meta = hap_manifest_info(hap)
    assert meta == {"package": "com.example.demo.huawei",
                    "version_name": "2.0.0", "version_code": 12}


def test_hap_manifest_info_module_fallback(tmp_path):
    hap = _make_hap(tmp_path, with_pack_info=False)
    meta = hap_manifest_info(hap)
    assert meta["package"] == "com.example.demo.huawei" and meta["version_code"] == 1


def test_hap_manifest_info_rejects_non_zip(tmp_path):
    bad = tmp_path / "bad.hap"
    bad.write_bytes(b"not a zip")
    with pytest.raises(ValueError):
        hap_manifest_info(str(bad))


# ---------- artifacts ----------

def test_harmony_package_of_default_suffix():
    app = {"package": "com.example.demo", "stores": {}}
    assert harmony_package_of(app) == "com.example.demo.huawei"


def test_harmony_package_of_registered():
    app = {"package": "com.example.demo",
           "stores": {"huawei-harmony": {"app_id": "1", "package": "com.example.demo.huawei2"}}}
    assert harmony_package_of(app) == "com.example.demo.huawei2"


def test_huawei_harmony_channel_maps_to_store():
    assert store_for_channel("huawei-harmony") == "huawei-harmony"


def test_inspect_hap_matches_demo_app(tmp_path):
    """demo-app 未注册鸿蒙条目时按缺省 <pkg>.huawei 推导认应用。"""
    hap = _make_hap(tmp_path)
    out = inspect_hap(hap, "demo.hap")
    assert out["channel"] == "huawei-harmony"
    assert out["recommended_store"] == "huawei-harmony"
    assert out["matched_app"] and out["matched_app"]["key"] == "demo-app"
    assert out["artifact_type"] == "hap"


def test_ingest_hap_saves_and_ledgers(tmp_path, monkeypatch):
    from family import artifacts as arts_mod
    art_path = tmp_path / "artifacts.json"
    monkeypatch.setattr(arts_mod, "ARTIFACTS_PATH", art_path)
    hap = _make_hap(tmp_path, vname="1.3.0", vcode=8)
    app = {"name": "Demo", "package": "com.example.demo", "repo": str(tmp_path),
           "stores": {"huawei-harmony": {"app_id": "999"}}}
    out = ingest_hap("demo-app", app, hap, "demo.hap", creds=None)
    assert out["artifact_id"] == "demo-app-huawei-harmony-8"
    assert out["channel"] == "huawei-harmony" and out["store"] == "huawei-harmony"
    dest = tmp_path / "dist" / "ohos" / "DemoV1.3.0-huawei-harmony.hap"
    assert dest.is_file() and out["file_path"] == str(dest)
    arts = load_artifacts(art_path)
    assert len(arts) == 1
    assert arts[0].artifact_type == "hap" and arts[0].platform_app_id == "demo-app-harmony"
    assert arts[0].package_identifier == "com.example.demo.huawei"
    ledger = (tmp_path / "build-log.jsonl").read_text(encoding="utf-8")
    row = json.loads(ledger.strip().splitlines()[-1])
    assert row["platform"] == "harmony" and row["channel"] == "huawei-harmony"
    assert row["type"] == "RELEASE" and row["code"] == 8
    names = [c["name"] for c in out["checks"]]
    assert "包名匹配" in names and "版本守卫" in names and "SHA256" in names


def test_ingest_hap_blocks_package_mismatch(tmp_path, monkeypatch):
    from family import artifacts as arts_mod
    monkeypatch.setattr(arts_mod, "ARTIFACTS_PATH", tmp_path / "artifacts.json")
    hap = _make_hap(tmp_path, bundle="com.example.other.huawei")
    app = {"name": "Demo", "package": "com.example.demo", "repo": str(tmp_path), "stores": {}}
    with pytest.raises(ValueError, match="鸿蒙包名不匹配"):
        ingest_hap("demo-app", app, hap, "demo.hap")


# ---------- env_bridge 鸿蒙凭证条目 ----------

def test_build_credentials_harmony_entry(monkeypatch):
    from family import env_bridge as eb
    apps = {"demo-app": {"name": "Demo", "package": "com.example.demo",
                         "stores": {"huawei-harmony": {"app_id": "777777"}}}}
    monkeypatch.setattr(eb, "FAMILY_APPS", apps)
    env = {"HUAWEI_CLIENT_ID": "cid", "HUAWEI_CLIENT_SECRET": "sec",
           "HONOR_CLIENT_ID": "h", "HONOR_CLIENT_SECRET": "h",
           "XIAOMI_USERNAME": "u", "XIAOMI_PRIVATE_KEY": "k", "XIAOMI_PUBLIC_CER": "/c",
           "OPPO_CLIENT_ID": "o", "OPPO_CLIENT_SECRET": "o",
           "VIVO_ACCESS_KEY": "v", "VIVO_ACCESS_SECRET": "v",
           "YYB_USER_ID": "y", "YYB_ACCESS_SECRET": "y"}
    creds = eb.build_credentials(env)
    entry = creds["huawei"]["apps"]["com.example.demo.huawei"]
    assert entry["app_id"] == "777777"
    assert entry["app_kind"] == "harmony"   # query_status 据此路由 v3 鸿蒙查询
    assert entry["client_id"] == "cid"      # 与安卓同一对账号级凭证
    assert creds["huawei"]["apps"]["com.example.demo"]["harmony_app_id"] == "777777"


def test_build_credentials_no_harmony_no_entry(monkeypatch):
    from family import env_bridge as eb
    apps = {"demo-app": {"name": "Demo", "package": "com.example.demo", "stores": {}}}
    monkeypatch.setattr(eb, "FAMILY_APPS", apps)
    env = {"HUAWEI_CLIENT_ID": "cid", "HUAWEI_CLIENT_SECRET": "sec",
           "HONOR_CLIENT_ID": "h", "HONOR_CLIENT_SECRET": "h",
           "XIAOMI_USERNAME": "u", "XIAOMI_PRIVATE_KEY": "k", "XIAOMI_PUBLIC_CER": "/c",
           "OPPO_CLIENT_ID": "o", "OPPO_CLIENT_SECRET": "o",
           "VIVO_ACCESS_KEY": "v", "VIVO_ACCESS_SECRET": "v",
           "YYB_USER_ID": "y", "YYB_ACCESS_SECRET": "y"}
    creds = eb.build_credentials(env)
    assert "com.example.demo.huawei" not in creds["huawei"]["apps"]


# ---------- registry 别名 + 华为适配器 .hap 路由 ----------

def test_get_adapter_alias_huawei_harmony():
    from app_store.registry import get_adapter
    from app_store.stores.huawei import HuaweiAdapter
    ad = get_adapter("huawei-harmony", {"huawei": {"client_id": "x", "client_secret": "y"}})
    assert isinstance(ad, HuaweiAdapter)


def _harmony_creds():
    return {"huawei": {"apps": {"com.example.demo.huawei": {
        "client_id": "x", "client_secret": "y", "app_id": "999", "app_kind": "harmony"}}}}


def test_publish_routes_app_to_harmony_dry_run(tmp_path):
    """正式 .app 走鸿蒙 dry-run 通过（2026-11-30：正式上架只收 .app）。"""
    from app_store.registry import get_adapter
    from app_store.models import Release
    app = _make_hap(tmp_path, name="demo.app")
    ad = get_adapter("huawei-harmony", _harmony_creds())
    res = ad.publish(Release(package_name="com.example.demo.huawei",
                             version_name="1.0.0", version_code=1, apk_path=app),
                     dry_run=True)
    assert res.ok and "鸿蒙" in res.message


def test_publish_rejects_hap_for_harmony_dry_run(tmp_path):
    """.hap 是测试包，送审被拦（提示改用 .app）。"""
    from app_store.registry import get_adapter
    from app_store.models import Release
    from app_store.base import StoreError
    hap = _make_hap(tmp_path)
    ad = get_adapter("huawei-harmony", _harmony_creds())
    with pytest.raises(StoreError, match="正式上架须 .app"):
        ad.publish(Release(package_name="com.example.demo.huawei",
                           version_name="1.0.0", version_code=1, apk_path=hap),
                   dry_run=True)


def test_publish_android_dry_run_unchanged(tmp_path):
    from app_store.registry import get_adapter
    from app_store.models import Release
    apk = tmp_path / "demo.apk"
    apk.write_bytes(b"PK fake")
    creds = {"huawei": {"apps": {"com.example.demo": {"client_id": "x", "client_secret": "y",
                                                      "app_id": "111"}}}}
    ad = get_adapter("huawei", creds)
    res = ad.publish(Release(package_name="com.example.demo",
                             version_name="1.0.0", version_code=1, apk_path=str(apk)),
                     dry_run=True)
    assert res.ok and res.message == "华为: dry-run 通过"


# ---------- release：连字符市场 ID 还原 + 鸿蒙台账匹配 ----------

def test_store_of_hyphenated():
    task = ReleaseTask(task_id="rt-1", product_id="demo-app", task_name="t",
                       status="ready", created_at="2026-11-30", created_by="test")
    item = ReleaseItem(release_item_id="ri-1", task_id="rt-1",
                       store_app_id="demo-app-huawei-harmony", artifact_id="a",
                       status="ready", started_at="2026-11-30")
    assert _store_of(item, task) == "huawei-harmony"


def test_match_ledger_row_harmony_platform():
    art = Artifact("demo-app-huawei-harmony-8", "demo-app-harmony", "hap", "1.3.0",
                   build_number="8", file_path="/d/x.hap", channel="huawei-harmony")
    rows = [
        {"platform": "android", "channel": "huawei-harmony", "version": "1.3.0", "code": 8},
        {"platform": "harmony", "channel": "huawei-harmony", "version": "1.3.0", "code": 8,
         "artifact": "/d/x.hap", "time": "2026-11-30T10:00:00", "sha256": "abc"},
    ]
    row = _match_ledger_row(rows, art)
    assert row and row["platform"] == "harmony"


# ---------- migration：鸿蒙平台应用与市场条目 ----------

def test_migration_harmony_entries(monkeypatch):
    from family import migration as mig
    apps = {"demo-app": {"name": "Demo", "package": "com.example.demo",
                         "stores": {"huawei-harmony": {"app_id": "777777"}}}}
    monkeypatch.setattr(mig, "FAMILY_APPS", apps)
    reg = mig.build_registry_from_sources(pathlib.Path("no-catalog.json"))
    pa = next(p for p in reg.platform_apps if p.platform_app_id == "demo-app-harmony")
    assert pa.platform == "harmony" and pa.package_identifier == "com.example.demo.huawei"
    sa = next(s for s in reg.store_apps if s.store_app_id == "demo-app-huawei-harmony")
    assert sa.store_id == "huawei-harmony" and sa.external_app_id == "777777"
    assert sa.status == "active"
    cred = next(c for c in reg.credential_accounts
                if c.credential_account_id == "demo-app-huawei-harmony-cred")
    assert cred.credential_scope == "account"
    reg.validate()   # 引用完整性（含 harmony 平台枚举）通过
