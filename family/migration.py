# -*- coding: utf-8 -*-
"""Phase 1 数据迁移：旧 catalog.json + family/apps.py → 新 registry.json。

原则（MODEL_DESIGN §5）：
- 只读取旧数据，不修改 catalog.json（hub 继续用它，双源并存至 Phase 3/4 切换）。
- dry-run 默认：不写 registry.json，只输出迁移预览；--apply 才落盘（600+原子写）。
- 凭证只迁移引用（.env KEY 前缀/私钥路径），零凭证内容。
- 迁移前备份：--apply 时若目标已存在，先复制为 .bak。<日期>。
"""
from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from .apps import FAMILY_APPS
from .model import (
    REGISTRY_PATH, Registry, StoreId, CREDENTIAL_SCOPE,
    CredentialAccount, PlatformApp, Product, StoreApp,
)
from .model import ENTITY_FIELDS as ENTITY_CLS

REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = REPO_ROOT / "apps" / "catalog.json"
BACKUP_SUFFIX = ".bak"

# 各店凭证引用（.env KEY 前缀——只存引用名，零内容）
CREDENTIAL_REFS = {
    "huawei": "HUAWEI_* (.env)",
    "huawei-harmony": "HUAWEI_* (.env，与安卓同一对)",
    "honor": "HONOR_* (.env)",
    "xiaomi": "XIAOMI_* (.env) + p8/cer 路径",
    "oppo": "OPPO_* (.env)",
    "vivo": "VIVO_* (.env)",
    "qq": "YYB_* (.env)",
    "apple": "APPLE_* (.env) + AuthKey_*.p8",
}


def build_registry_from_sources(catalog_path: Path = CATALOG_PATH) -> Registry:
    """从 catalog.json（产物路径/版本）+ family/apps.py（各店 appId）合成 Registry。"""
    reg = Registry()
    catalog_apps: List[Dict] = []
    if Path(catalog_path).is_file():
        data = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
        for cat in data.get("categories", []):
            catalog_apps.extend(cat.get("apps", []))

    for key, app in FAMILY_APPS.items():
        product_id = key
        reg.products.append(Product(product_id=product_id, name=app["name"]))
        pkg = app["package"]
        pa_id = f"{product_id}-android"
        reg.platform_apps.append(PlatformApp(
            platform_app_id=pa_id, product_id=product_id, platform="android",
            package_identifier=pkg,
            version_policy="全渠道线上最大+1（versionCode 七店统一）",
        ))
        # 各店 StoreApp（external_app_id 来自注册表；vivo REST 按包名查询，external 可空+备注）
        for store in (StoreId.HUAWEI, StoreId.HONOR, StoreId.OPPO, StoreId.QQ, StoreId.VIVO,
                      StoreId.XIAOMI):
            sid = app.get("stores", {}).get(store, {})
            ext = sid.get("app_id", "") or sid.get("object_id", "")
            note = "（MCP objectId，REST 按包名）" if store == StoreId.VIVO and ext else ""
            # vivo/小米按包名解析（无需登记应用 ID）→ 恒 active；华为/荣耀/OPPO
            # 账号级凭证同样按包名自动解析（env_bridge 实锤），条目仅作占位
            reg.store_apps.append(StoreApp(
                store_app_id=f"{product_id}-{store}", platform_app_id=pa_id,
                store_id=store, external_app_id=ext,
                status="active" if ext or store in (StoreId.VIVO, StoreId.XIAOMI) else "pending",
            ))
        # 鸿蒙（注册表有 huawei-harmony.app_id 才建：AGC 独立应用条目，包名≠安卓包名）
        harmony = app.get("stores", {}).get("huawei-harmony") or {}
        if harmony.get("app_id"):
            h_pkg = harmony.get("package") or f"{pkg}.huawei"
            pa_h = f"{product_id}-harmony"
            reg.platform_apps.append(PlatformApp(
                platform_app_id=pa_h, product_id=product_id, platform="harmony",
                package_identifier=h_pkg,
                version_policy="鸿蒙独立版本轨（HAP versionCode 随 build_ohos.sh）",
            ))
            reg.store_apps.append(StoreApp(
                store_app_id=f"{product_id}-huawei-harmony", platform_app_id=pa_h,
                store_id="huawei-harmony", external_app_id=harmony["app_id"],
                status="active",
            ))
        # iOS（注册表有 apple.app_id 才建平台应用）
        apple_id = (app.get("stores", {}).get("apple") or {}).get("app_id", "")
        if apple_id:
            pa_ios = f"{product_id}-ios"
            reg.platform_apps.append(PlatformApp(
                platform_app_id=pa_ios, product_id=product_id, platform="ios",
                package_identifier=pkg,   # Bundle ID 与包名同值（家族现状），模型上分立
                version_policy="TestFlight 占号顺延",
            ))
            reg.store_apps.append(StoreApp(
                store_app_id=f"{product_id}-apple", platform_app_id=pa_ios,
                store_id=StoreId.APPLE, external_app_id=apple_id,
            ))
        # 凭证账户（引用级）
        for store, ref in CREDENTIAL_REFS.items():
            if store == StoreId.APPLE and not apple_id:
                continue
            if store == "huawei-harmony" and not harmony.get("app_id"):
                continue
            reg.credential_accounts.append(CredentialAccount(
                credential_account_id=f"{product_id}-{store}-cred",
                store_id=store, credential_scope=CREDENTIAL_SCOPE[store],
                credential_reference=ref,
            ))
        # 产物路径回填（catalog 有 apk_build 的应用：把路径记到 Android 平台应用的产物注记）
        for ca in catalog_apps:
            if ca.get("package_name") == pkg and ca.get("apk_build"):
                # Phase 3 ARTIFACT 持久化前，先以 release_notes 占位记录当前产物路径
                # （避免 Phase 1 过度设计：产物实体在 Phase 3 接入 dist_scan 时填充）
                pass
    return reg


def migrate(dry_run: bool = True, catalog_path: Path = CATALOG_PATH,
            out_path: Path = REGISTRY_PATH) -> Dict:
    reg = build_registry_from_sources(catalog_path)
    # 重迁移保护：配置实体（产品/应用/市场/凭证引用）由源头重建，
    # 运行时实体（产物/任务/子任务/事件）从既有 registry 原样保留——
    # 否则一次 migrate --apply 就会清空发布历史（踩过 catalog 覆盖事故的同类坑）。
    preserved = {"artifacts": 0, "release_tasks": 0, "release_items": 0,
                 "review_events": 0, "publish_events": 0}
    out = Path(out_path)
    if out.is_file():
        try:
            old = json.loads(out.read_text(encoding="utf-8"))
            for key in preserved:
                getattr(reg, key).extend(
                    ENTITY_CLS[key](**{k: v for k, v in it.items()
                                       if k in ENTITY_CLS[key].__dataclass_fields__})
                    for it in old.get(key, []))
                preserved[key] = len(old.get(key, []))
        except (json.JSONDecodeError, TypeError, KeyError):
            pass  # 旧文件损坏时按全新迁移（下方备份仍保留原文件）
    preview = {
        "products": len(reg.products),
        "platform_apps": len(reg.platform_apps),
        "store_apps": len(reg.store_apps),
        "credential_accounts": len(reg.credential_accounts),
        "preserved_runtime": preserved,
        "store_app 详情": [
            f"{s.store_app_id}: {s.store_id} ext={s.external_app_id or '-'} ({s.status})"
            for s in reg.store_apps
        ],
        "out_path": str(out_path),
        "dry_run": dry_run,
    }
    reg.validate()   # 引用完整性先验（失败即抛 ModelError，不落盘）
    if not dry_run:
        if out.is_file():
            bak = out.with_suffix(BACKUP_SUFFIX + datetime.now().strftime(".%Y%m%d%H%M%S"))
            shutil.copy2(out, bak)
            preview["backup"] = str(bak)
        from .model import save_registry
        save_registry(reg, out)
        preview["written"] = True
    return preview
