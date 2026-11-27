# -*- coding: utf-8 -*-
"""家族 App 注册表。

只放**公开标识**（包名、各店 appId/objectId——商店页面本就公开，非密钥）。
凭证一律不入本文件，由 env_bridge 从 ~/.store-publisher/.env 注入。

两层结构（2026-11-27 域1 收口）：
- _SEED_APPS：代码内种子（人工核实过的条目，只读）
- config/family-apps.json：覆盖层（collector 验证通过后自动写入，可增可补）
- FAMILY_APPS = 种子 + 覆盖层合并视图（覆盖层只补缺/新增，stores 逐店合并）
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_SEED_APPS = {
    "demoapp": {
        "name": "示例应用",
        "package": "com.example.invoice",
        "repo": os.path.expanduser("~/Documents/Projects/DemoRepo"),
        "dist": "dist/android",
        # 各店应用标识（公开信息，2026-11-24 连通验证实测）
        "stores": {
            "huawei": {"app_id": "123456789"},
            "honor": {"app_id": "123456789"},
            "oppo": {"app_id": "12345678"},
            "qq": {"app_id": "1234567890"},
            "vivo": {"object_id": "123456"},
            # Apple ASC 数字 App ID（FB-008，2026-11-26 实测）
            "apple": {"app_id": "1234567890"},
        },
    },
    "demoapp": {
        "name": "示例应用",
        "package": "com.example.growth",
        "repo": os.path.expanduser("~/Documents/Projects/demo-repo"),
        "dist": "dist/android",
        # 各店 appId：应用宝 2026-11-26 用户提供（应用首页实查）；华为/荣耀/vivo 适配器
        # 按包名自动解析无需登记，收集到其他公开 ID 后照 demoapp 结构补录
        "stores": {
            "qq": {"app_id": "1234567891"},
        },
    },
    # 示例应用/示例应用：接入时经 collector 验证自动写入覆盖层，或人工补种子
}

OVERLAY_PATH = Path(__file__).resolve().parent.parent / "config" / "family-apps.json"


def _load_overlay() -> dict:
    if not OVERLAY_PATH.is_file():
        return {}
    try:
        return json.loads(OVERLAY_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _merged() -> dict:
    merged = {k: {**v, "stores": dict(v.get("stores", {}))} for k, v in _SEED_APPS.items()}
    for key, entry in _load_overlay().items():
        if key in merged:
            base = merged[key]
            base.update({k: v for k, v in entry.items() if k != "stores"})
            base["stores"] = {**base.get("stores", {}), **(entry.get("stores") or {})}
        else:
            merged[key] = entry
    return merged


# 合并视图：模块级单例，import 方持引用有效；覆盖层变更后 reload_apps() 原地刷新
FAMILY_APPS = _merged()


def reload_apps() -> None:
    """覆盖层写盘后原地刷新合并视图（web 长驻进程用）。"""
    FAMILY_APPS.clear()
    FAMILY_APPS.update(_merged())


def upsert_app(app_key: str, entry: dict) -> dict:
    """collector 验证通过后登记应用（写覆盖层，不动种子）。返回合并后的条目。

    新应用必须有 package；给已有应用补店（stores）时 package 可省略。
    """
    if not app_key:
        raise ValueError("登记需要 app_key")
    if not entry.get("package") and app_key not in _merged():
        raise ValueError("新应用登记需要 package")
    overlay = _load_overlay()
    existing = overlay.get(app_key, {})
    merged_entry = {**existing, **entry,
                    "stores": {**(existing.get("stores") or {}), **(entry.get("stores") or {})}}
    overlay[app_key] = merged_entry
    OVERLAY_PATH.parent.mkdir(parents=True, exist_ok=True)
    OVERLAY_PATH.write_text(json.dumps(overlay, ensure_ascii=False, indent=2), encoding="utf-8")
    reload_apps()
    return FAMILY_APPS[app_key]


def get_app(app_key: str) -> dict:
    app = FAMILY_APPS.get(app_key)
    if not app:
        raise KeyError(f"家族注册表无此 App: {app_key}（可选: {', '.join(FAMILY_APPS)}）")
    return app
