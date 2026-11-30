# -*- coding: utf-8 -*-
"""Phase 1 env_bridge 映射测试（注入假 env，纯本地零真实凭证）。"""
import pytest
from family.apps import FAMILY_APPS
from family.env_bridge import build_credentials


def fake_env() -> dict:
    return {
        "HUAWEI_CLIENT_ID": "1111111111111111111", "HUAWEI_CLIENT_SECRET": "a" * 64,
        "HONOR_CLIENT_ID": "b" * 32, "HONOR_CLIENT_SECRET": "c" * 32,
        "XIAOMI_USERNAME": "demo@example.com", "XIAOMI_PRIVATE_KEY": "d" * 48,
        "XIAOMI_PUBLIC_CER": "~/.store-publisher/xiaomi-dev.api.public.cer",
        "OPPO_CLIENT_ID": "2222222222222222222", "OPPO_CLIENT_SECRET": "e" * 64,
        "VIVO_ACCESS_KEY": "demokey123456", "VIVO_ACCESS_SECRET": "f" * 32,
        "YYB_USER_ID": "1234567890123456789", "YYB_ACCESS_SECRET": "0123456789abcdef0123456789abcdef",
        "APPLE_KEY_ID": "ZPRTFGF23P", "APPLE_ISSUER_ID": "4d402535-0fc7-4eda-864d-a5f4d5b04ead",
        "APPLE_P8_PATH": "~/.store-publisher/AuthKey_ZPRTFGF23P.p8",
    }


def test_build_credentials_all_stores_present():
    creds = build_credentials(fake_env())
    assert set(creds.keys()) >= {"huawei", "honor", "oppo", "vivo", "xiaomi", "qq", "apple"}


def test_xiaomi_alias_mapping():
    """XIAOMI_USERNAME→email / PRIVATE_KEY→password / PUBLIC_CER→public_key 三处异名映射。"""
    x = build_credentials(fake_env())["xiaomi"]["apps"]["com.example.demo"]
    assert x["email"] == "demo@example.com"
    assert x["password"] == "d" * 48
    assert x["public_key"].endswith("xiaomi-dev.api.public.cer")


def test_qq_top_level_structure():
    """应用宝特例：user_id/access_secret 在顶层，apps 映射为字符串 app_id。"""
    qq = build_credentials(fake_env())["qq"]
    assert qq["user_id"] == "1234567890123456789"
    assert qq["apps"]["com.example.demo"] == "1111000000"


def test_missing_key_raises_with_key_name():
    env = fake_env()
    del env["OPPO_CLIENT_SECRET"]
    with pytest.raises(KeyError, match="OPPO_CLIENT_SECRET"):
        build_credentials(env)


def test_apple_section_account_level():
    """Apple 账号级三件套顶层 + apps 数字 ID 映射（不复制密钥进每个 App）。"""
    a = build_credentials(fake_env())["apple"]
    assert a["country"] == "cn"
    assert a["api_key"]["key_id"] == "ZPRTFGF23P"
    # 只含有 Apple ID 的应用（新 App 接入中途无 ID 不进映射，不阻塞其他应用）
    expect = {app["package"] for app in FAMILY_APPS.values()
              if (app.get("stores", {}).get("apple") or {}).get("app_id")}
    assert set(a["apps"].keys()) == expect


def test_app_without_qq_id_skipped_not_crash(monkeypatch):
    """无应用宝 appId 的应用：仅应用宝条目跳过（其 API 必须要 app_id），
    其余五店账号级凭证照出（华为/荣耀适配器按包名自动解析应用）。"""
    import family.env_bridge as eb
    fake_apps = {"demo": {"name": "演示", "package": "com.demo.app",
                          "repo": "", "dist": "", "stores": {}}}
    monkeypatch.setattr(eb, "FAMILY_APPS", fake_apps)
    creds = eb.build_credentials(fake_env())
    assert "com.demo.app" not in creds["qq"].get("apps", {})   # 应用宝必须要 app_id → 跳过
    assert creds["huawei"]["apps"]["com.demo.app"]["app_id"] == ""  # 华为条目照出，app_id 仅鸿蒙用
    for s in ("honor", "oppo", "vivo", "xiaomi"):
        assert "com.demo.app" in creds[s]["apps"]


def test_no_secret_in_registered_apps_py():
    """注册表只存公开标识——grep 级断言：apps.py 内容不含 secret 形态长 hex。"""
    import re
    import family.apps as src
    code = open(src.__file__, encoding="utf-8").read()
    assert not re.search(r"[0-9a-f]{64}", code), "apps.py 疑似包含 64 位 hex（secret 形态）"


def test_app_level_env_ids_fill_gaps_only():
    """collector「应用信息」面板采集的 ID：补注册表空缺，不覆盖已核实值。"""
    env = fake_env()
    # demo-app 华为 app_id 注册表为空 → env 补缺生效（华为条目 app_id 字段）
    env.update({"APP_PACKAGE": "com.example.demo", "HUAWEI_APP_ID": "2099999999"})
    creds = build_credentials(env)
    assert creds["huawei"]["apps"]["com.example.demo"]["app_id"] == "2099999999"

    # demo-app 应用宝种子已核实 1111000000 → env 错值不覆盖
    env2 = fake_env()
    env2.update({"APP_PACKAGE": "com.example.demo", "QQ_APP_ID": "000000000"})
    creds2 = build_credentials(env2)
    assert creds2["qq"]["apps"]["com.example.demo"] == "1111000000"  # 种子核实值


def test_app_level_env_without_package_noop():
    """只填 ID 不填包名：无法定位应用，原样返回（不错误注入）。"""
    env = fake_env()
    env["HUAWEI_APP_ID"] = "2099999999"
    creds = build_credentials(env)
    assert creds["huawei"]["apps"]["com.example.demo"]["app_id"] == ""
