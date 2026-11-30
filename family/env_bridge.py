# -*- coding: utf-8 -*-
"""凭证桥接：~/.store-publisher/.env（KEY=VALUE）→ hub 的 config/credentials.json。

纪律：.env 与 credentials.json 都严禁入 git（hub 的 .gitignore 已拦后者）。
appId 等公开标识来自 family.apps，凭证值只来自 .env。
"""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Dict

from .apps import FAMILY_APPS

ENV_PATH = Path.home() / ".store-publisher" / ".env"
REPO_ROOT = Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = REPO_ROOT / "config" / "credentials.json"


def load_env(path: Path = ENV_PATH) -> Dict[str, str]:
    p = Path(path).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"凭证 .env 不存在: {p}（先按 docs 收集六店凭证）")
    env: Dict[str, str] = {}
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip()
    return env


# 应用级公开 ID（collector「应用信息」面板采集）：env KEY → (store, stores 字段)
APP_LEVEL_ENV = {
    "HUAWEI_APP_ID": ("huawei", "app_id"),
    "HARMONY_APP_ID": ("huawei-harmony", "app_id"),  # HarmonyOS 应用 ID（AGC 独立条目）
    "HONOR_APP_ID": ("honor", "app_id"),
    "QQ_APP_ID": ("qq", "app_id"),
    "VIVO_OBJECT_ID": ("vivo", "object_id"),
    "APPLE_APP_ID": ("apple", "app_id"),
}


def merged_family_apps(env: Dict[str, str]) -> Dict[str, dict]:
    """FAMILY_APPS + .env 应用级 ID 合成：只补注册表空缺，不覆盖已核实值。

    APP_PACKAGE 定位目标应用（须已在 family/apps.py 注册——新应用接入仍需加一行
    注册条目，本函数不动态建应用）；未匹配/未填 APP_PACKAGE 时原样返回。
    """
    apps = {k: dict(v, stores={sk: dict(sv) for sk, sv in v.get("stores", {}).items()})
            for k, v in FAMILY_APPS.items()}
    pkg = (env.get("APP_PACKAGE") or "").strip()
    if not pkg:
        return apps
    target = next((a for a in apps.values() if a["package"] == pkg), None)
    if target is None:
        return apps
    for env_key, (store, field) in APP_LEVEL_ENV.items():
        val = (env.get(env_key) or "").strip()
        if val and not target["stores"].get(store, {}).get(field):
            target["stores"].setdefault(store, {})[field] = val
    return apps


def build_credentials(env: Dict[str, str]) -> Dict[str, dict]:
    """按 hub example.credentials.json 的结构，为家族全部 App 生成凭证。

    应用清单 = FAMILY_APPS ∪ .env 应用级 ID 补充（merged_family_apps，只补缺不覆盖）。
    """
    def need(key: str) -> str:
        v = env.get(key, "")
        if not v:
            raise KeyError(f".env 缺字段: {key}")
        return v

    family_apps = merged_family_apps(env)

    creds: Dict[str, dict] = {"huawei": {"apps": {}}, "honor": {"apps": {}},
                              "oppo": {"apps": {}}, "vivo": {"apps": {}},
                              "xiaomi": {"apps": {}}, "qq": {}}
    # Apple ASC（FB-008；账号级 API Key：issuer/key/p8 顶层共用，apps 包名→数字 ID 映射。
    # 宽松构建：APPLE_KEY_ID 缺席时跳过（Apple 处于配置中途不影响安卓六店））
    if env.get("APPLE_KEY_ID"):
        apple_apps = {}
        for app in family_apps.values():
            aid = (app.get("stores", {}).get("apple") or {}).get("app_id", "")
            if aid:
                apple_apps[app["package"]] = int(aid) if str(aid).isdigit() else aid
        creds["apple"] = {
            "country": "cn",
            "api_key": {
                "issuer_id": env.get("APPLE_ISSUER_ID", ""),
                "key_id": env["APPLE_KEY_ID"],
                "private_key_path": os.path.expanduser(env.get("APPLE_P8_PATH", "")),
            },
            "apps": apple_apps,
        }
    for app in family_apps.values():
        pkg = app["package"]
        sid = app["stores"]
        # 华为/荣耀/OPPO/vivo/小米五店均为账号级凭证：适配器按包名自动解析应用
        # （huawei.py:221-226 / honor._get_app_id 实锤），无条件生成。
        # app_id=安卓 AGC 应用 ID；鸿蒙是独立 AGC 条目：适配器按「鸿蒙包名」查
        # creds（huawei.py:234/423 _cred_for(harmony_package)["app_id"]），
        # 故另写一条 keyed by 鸿蒙包名（<pkg>.huawei，HAP pack.info 实锤），
        # app_id=HarmonyOS AGC 应用 ID。
        creds["huawei"]["apps"][pkg] = {
            "client_id": need("HUAWEI_CLIENT_ID"),
            "client_secret": need("HUAWEI_CLIENT_SECRET"),
            "app_id": (sid.get("huawei") or {}).get("app_id", ""),
            "harmony_app_id": (sid.get("huawei-harmony") or {}).get("app_id", ""),
        }
        harmony = sid.get("huawei-harmony") or {}
        if harmony.get("app_id"):
            h_pkg = harmony.get("package") or f"{pkg}.huawei"
            creds["huawei"]["apps"][h_pkg] = {
                "client_id": need("HUAWEI_CLIENT_ID"),
                "client_secret": need("HUAWEI_CLIENT_SECRET"),
                "app_id": harmony["app_id"],
                "app_kind": "harmony",  # query_status 据此路由 v3 鸿蒙查询（huawei.py:215）
            }
        creds["honor"]["apps"][pkg] = {
            "client_id": need("HONOR_CLIENT_ID"),
            "client_secret": need("HONOR_CLIENT_SECRET"),
        }
        creds["oppo"]["apps"][pkg] = {
            "client_id": need("OPPO_CLIENT_ID"),
            "client_secret": need("OPPO_CLIENT_SECRET"),
        }
        creds["vivo"]["apps"][pkg] = {
            "access_key": need("VIVO_ACCESS_KEY"),
            "access_secret": need("VIVO_ACCESS_SECRET"),
        }
        creds["xiaomi"]["apps"][pkg] = {
            "email": need("XIAOMI_USERNAME"),
            "password": need("XIAOMI_PRIVATE_KEY"),
            "public_key": os.path.expanduser(need("XIAOMI_PUBLIC_CER")),
        }
        qq_id = (sid.get("qq") or {}).get("app_id", "")
        if qq_id:
            creds["qq"].setdefault("user_id", need("YYB_USER_ID"))
            creds["qq"].setdefault("access_secret", need("YYB_ACCESS_SECRET"))
            creds["qq"].setdefault("apps", {})[pkg] = qq_id
    return creds


def sync(out_path: Path = CREDENTIALS_PATH, env_path: Path = ENV_PATH) -> Path:
    creds = build_credentials(load_env(env_path))
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(creds, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(out, stat.S_IRUSR | stat.S_IWUSR)  # 600
    return out
