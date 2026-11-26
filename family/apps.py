# -*- coding: utf-8 -*-
"""家族 App 注册表。

只放**公开标识**（包名、各店 appId/objectId——商店页面本就公开，非密钥）。
凭证一律不入本文件，由 env_bridge 从 ~/.store-publisher/.env 注入。
"""
from __future__ import annotations

import os

FAMILY_APPS = {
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
    # 示例应用/示例应用：接入时照 demoapp 结构补条目（P2）
}


def get_app(app_key: str) -> dict:
    app = FAMILY_APPS.get(app_key)
    if not app:
        raise KeyError(f"家族注册表无此 App: {app_key}（可选: {', '.join(FAMILY_APPS)}）")
    return app
