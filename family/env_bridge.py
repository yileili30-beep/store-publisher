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


def build_credentials(env: Dict[str, str]) -> Dict[str, dict]:
    """按 hub example.credentials.json 的结构，为家族全部 App 生成凭证。"""
    def need(key: str) -> str:
        v = env.get(key, "")
        if not v:
            raise KeyError(f".env 缺字段: {key}")
        return v

    creds: Dict[str, dict] = {"huawei": {"apps": {}}, "honor": {"apps": {}},
                              "oppo": {"apps": {}}, "vivo": {"apps": {}},
                              "xiaomi": {"apps": {}}, "qq": {}}
    # Apple ASC（FB-008；账号级 API Key：issuer/key/p8 顶层共用，apps 包名→数字 ID 映射。
    # 宽松构建：APPLE_KEY_ID 缺席时跳过（Apple 处于配置中途不影响安卓六店））
    if env.get("APPLE_KEY_ID"):
        apple_apps = {}
        for app in FAMILY_APPS.values():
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
    for app in FAMILY_APPS.values():
        pkg = app["package"]
        sid = app["stores"]
        # 华为/应用宝凭证含应用级 app_id：无 ID 的应用跳过该店条目（新 App 接入中途
        # 不阻塞其他店；适配器按包名取凭证，缺条目=该店不可用而非报错）
        huawei_id = (sid.get("huawei") or {}).get("app_id", "")
        if huawei_id:
            creds["huawei"]["apps"][pkg] = {
                "client_id": need("HUAWEI_CLIENT_ID"),
                "client_secret": need("HUAWEI_CLIENT_SECRET"),
                "app_id": huawei_id,
            }
        # 荣耀/OPPO/vivo/小米为账号级凭证：适配器按包名自动解析应用（honor._get_app_id
        # 实锤），无需应用级 ID，无条件生成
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
