# -*- coding: utf-8 -*-
"""Phase 1 核心数据模型（docs/MODEL_DESIGN_V1.0.md 九实体落地）。

设计要点：
- Store 与 hub Platform 枚举对齐（store_id 统一 qq，命名决议见 MODEL_DESIGN 附录）。
- CREDENTIAL_SCOPE 区分账号级/应用级凭证（CRED 铁律：不把账号级密钥复制进每个 App）。
- ReviewEvent 带 reason_source(api|manual)+raw_state（Phase 0-A 审计：hub 归一化丢原始串，模型层补回）。
- registry.json 读写：load_registry()/save_registry()（600 权限+原子写）+ validate_registry()（引用完整性）。
- 本模块不读真实凭证，只处理引用与元数据。
"""
from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = REPO_ROOT / "config" / "registry.json"


class StoreId:
    """市场 ID 常量（与 hub Platform 枚举值对齐；应用宝命名决议=qq）。"""
    HUAWEI = "huawei"
    HONOR = "honor"
    XIAOMI = "xiaomi"
    OPPO = "oppo"
    VIVO = "vivo"
    QQ = "qq"          # 腾讯应用宝（models.py:24 决议沿用上游；弃用 yyb）
    APPLE = "apple"
    HUAWEI_HARMONY = "huawei-harmony"  # 华为鸿蒙（AGC 独立应用条目，v3 接口；不进 ALL——六店循环不受影响）
    ALL = [HUAWEI, HONOR, XIAOMI, OPPO, VIVO, QQ, APPLE]


STORE_PLATFORM = {
    "huawei": "android", "honor": "android", "xiaomi": "android",
    "oppo": "android", "vivo": "android", "qq": "android", "apple": "ios",
    "huawei-harmony": "harmony",
}
# 凭证作用域（CRED 铁律：账号级凭证不得复制进每个 App）
CREDENTIAL_SCOPE = {
    "huawei": "account", "honor": "account", "xiaomi": "account",
    "oppo": "account", "vivo": "account", "apple": "account",
    "qq": "app",   # 应用宝：user_id+access_secret 主账号级，但 app_id 按 App 映射
    "huawei-harmony": "account",  # 与华为安卓同一对 client_id/secret（AGC 账号级）
}
STORE_DISPLAY = {
    "huawei": "华为", "honor": "荣耀", "xiaomi": "小米",
    "oppo": "OPPO", "vivo": "vivo", "qq": "腾讯应用宝", "apple": "Apple App Store",
    "huawei-harmony": "华为·鸿蒙",
}


class ModelError(ValueError):
    """模型校验错误（引用完整性/枚举非法等）。"""


@dataclass
class Product:
    product_id: str
    name: str
    description: str = ""
    status: str = "active"


@dataclass
class PlatformApp:
    platform_app_id: str          # 平台内唯一：android 用包名，ios 用 bundle_id
    product_id: str
    platform: str                 # android | ios
    package_identifier: str       # android=包名；ios=Bundle ID（≠ASC 数字 ID）
    version_policy: str = ""      # 如 "全渠道最大+1" / "TestFlight 顺延"


@dataclass
class StoreApp:
    store_app_id: str
    platform_app_id: str
    store_id: str
    external_app_id: str = ""     # 市场侧应用 ID（华为数字 ID/ASC 数字 ID/应用宝 app_id；vivo 可空=按包名）
    credential_account_id: str = ""
    status: str = "active"


@dataclass
class CredentialAccount:
    credential_account_id: str
    store_id: str
    credential_scope: str         # account | app
    credential_reference: str     # 凭证引用（.env KEY 前缀/私钥路径），不存凭证内容
    status: str = "active"
    last_checked_at: str = ""


@dataclass
class Artifact:
    artifact_id: str
    platform_app_id: str
    artifact_type: str            # apk | aab | asc_build
    version: str
    build_number: str = ""
    package_identifier: str = ""
    file_path: str = ""           # 本地文件（asc_build 可为空）
    remote_build_id: str = ""     # ASC Build ID（远端态）
    channel: str = ""
    abi: str = ""
    created_at: str = ""


@dataclass
class ReleaseTask:
    task_id: str
    product_id: str
    task_name: str
    status: str = "draft"
    created_at: str = ""
    created_by: str = ""


@dataclass
class ReleaseItem:
    release_item_id: str
    task_id: str
    store_app_id: str
    artifact_id: str
    status: str = "draft"
    remote_status: str = ""
    started_at: str = ""
    completed_at: str = ""


@dataclass
class ReviewEvent:
    review_event_id: str
    release_item_id: str
    status: str                   # 归一化状态（not_submitted/.../rejected/published）
    reason: str = ""              # 无法读取原因的市场填"市场接口未提供"或人工补充
    reason_source: str = "api"    # api | manual
    raw_state: str = ""           # 市场原始状态串（REV-003：归一化不丢原始）
    occurred_at: str = ""


@dataclass
class PublishEvent:
    publish_event_id: str
    release_item_id: str
    action: str                   # precheck | confirm | submit | retry | query | cancel
    result: str = ""
    occurred_at: str = ""


ENTITY_FIELDS = {
    "products": Product, "platform_apps": PlatformApp, "store_apps": StoreApp,
    "credential_accounts": CredentialAccount, "artifacts": Artifact,
    "release_tasks": ReleaseTask, "release_items": ReleaseItem,
    "review_events": ReviewEvent, "publish_events": PublishEvent,
}


@dataclass
class Registry:
    """registry.json 的内存模型（config/registry.json，gitignored）。"""
    products: List[Product] = field(default_factory=list)
    platform_apps: List[PlatformApp] = field(default_factory=list)
    store_apps: List[StoreApp] = field(default_factory=list)
    credential_accounts: List[CredentialAccount] = field(default_factory=list)
    artifacts: List[Artifact] = field(default_factory=list)
    release_tasks: List[ReleaseTask] = field(default_factory=list)
    release_items: List[ReleaseItem] = field(default_factory=list)
    review_events: List[ReviewEvent] = field(default_factory=list)
    publish_events: List[PublishEvent] = field(default_factory=list)
    version: str = "1"

    def to_dict(self) -> Dict:
        d = {"version": self.version}
        for key, cls in ENTITY_FIELDS.items():
            d[key] = [asdict(x) for x in getattr(self, key)]
        return d

    @classmethod
    def from_dict(cls, data: Dict) -> "Registry":
        reg = cls(version=data.get("version", "1"))
        for key, entity_cls in ENTITY_FIELDS.items():
            for item in data.get(key, []):
                known = {f for f in entity_cls.__dataclass_fields__}
                filtered = {k: v for k, v in item.items() if k in known}
                getattr(reg, key).append(entity_cls(**filtered))
        reg.validate()
        return reg

    def validate(self) -> None:
        """引用完整性与枚举校验（模型层防线，不涉及真实凭证）。"""
        product_ids = {p.product_id for p in self.products}
        pa_ids = {p.platform_app_id for p in self.platform_apps}
        sa_ids = {s.store_app_id for s in self.store_apps}
        art_ids = {a.artifact_id for a in self.artifacts}
        task_ids = {t.task_id for t in self.release_tasks}
        item_ids = {i.release_item_id for i in self.release_items}
        ca_ids = {c.credential_account_id for c in self.credential_accounts}
        for pa in self.platform_apps:
            if pa.platform not in ("android", "ios", "harmony"):
                raise ModelError(f"PlatformApp.platform 非法: {pa.platform}")
            if pa.product_id not in product_ids:
                raise ModelError(f"PlatformApp {pa.platform_app_id} 引用不存在的 product: {pa.product_id}")
        for sa in self.store_apps:
            if sa.store_id not in STORE_PLATFORM:
                raise ModelError(f"StoreApp.store_id 非法: {sa.store_id}")
            if sa.platform_app_id not in pa_ids:
                raise ModelError(f"StoreApp {sa.store_app_id} 引用不存在的 platform_app: {sa.platform_app_id}")
            if sa.credential_account_id and sa.credential_account_id not in ca_ids:
                raise ModelError(f"StoreApp {sa.store_app_id} 引用不存在的 credential: {sa.credential_account_id}")
            expect = STORE_PLATFORM[sa.store_id]
            pa = next(p for p in self.platform_apps if p.platform_app_id == sa.platform_app_id)
            if pa.platform != expect:
                raise ModelError(f"StoreApp {sa.store_app_id}({sa.store_id}) 与平台应用 {pa.platform_app_id}({pa.platform}) 平台不匹配")
        for c in self.credential_accounts:
            if c.store_id not in STORE_PLATFORM:
                raise ModelError(f"CredentialAccount.store_id 非法: {c.store_id}")
            if c.credential_scope != CREDENTIAL_SCOPE[c.store_id]:
                raise ModelError(f"CredentialAccount {c.credential_account_id} scope 应为 {CREDENTIAL_SCOPE[c.store_id]}")
        for a in self.artifacts:
            if a.platform_app_id not in pa_ids:
                raise ModelError(f"Artifact {a.artifact_id} 引用不存在的 platform_app: {a.platform_app_id}")
        for t in self.release_tasks:
            if t.product_id not in product_ids:
                raise ModelError(f"ReleaseTask {t.task_id} 引用不存在的 product: {t.product_id}")
        for i in self.release_items:
            if i.task_id not in task_ids:
                raise ModelError(f"ReleaseItem {i.release_item_id} 引用不存在的 task: {i.task_id}")
            if i.store_app_id not in sa_ids:
                raise ModelError(f"ReleaseItem {i.release_item_id} 引用不存在的 store_app: {i.store_app_id}")
            if i.artifact_id and i.artifact_id not in art_ids:
                raise ModelError(f"ReleaseItem {i.release_item_id} 引用不存在的 artifact: {i.artifact_id}")
        for e in self.review_events + self.publish_events:
            if e.release_item_id not in item_ids:
                raise ModelError(f"事件 {e} 引用不存在的 release_item: {e.release_item_id}")

    def find_platform_app(self, package_identifier: str, platform: str = "") -> Optional[PlatformApp]:
        for pa in self.platform_apps:
            if pa.package_identifier == package_identifier and (not platform or pa.platform == platform):
                return pa
        return None


def load_registry(path: Path = REGISTRY_PATH) -> Registry:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"registry 不存在: {p}（可运行 family migrate-catalog 从 catalog 生成）")
    data = json.loads(p.read_text(encoding="utf-8"))
    return Registry.from_dict(data)


def save_registry(reg: Registry, path: Path = REGISTRY_PATH) -> Path:
    reg.validate()
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(reg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out)                                   # 原子写（防半写文件）
    os.chmod(out, stat.S_IRUSR | stat.S_IWUSR)             # 600（含业务标识，gitignored）
    return out
