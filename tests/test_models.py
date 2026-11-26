# -*- coding: utf-8 -*-
"""Phase 1 模型测试：九实体 roundtrip + 引用完整性校验（纯本地零凭证零网络）。"""
import pytest
from family.model import (
    ModelError, Registry, StoreId, CREDENTIAL_SCOPE,
    Product, PlatformApp, StoreApp, CredentialAccount, Artifact,
    ReleaseTask, ReleaseItem, ReviewEvent, PublishEvent,
)


def make_registry() -> Registry:
    reg = Registry()
    reg.products.append(Product("p1", "示例应用（DEMO）"))
    reg.platform_apps += [
        PlatformApp("p1-android", "p1", "android", "com.example.demo", "全渠道最大+1"),
        PlatformApp("p1-ios", "p1", "ios", "com.example.demo", "TestFlight 顺延"),
    ]
    reg.store_apps += [
        StoreApp("p1-huawei", "p1-android", StoreId.HUAWEI, "DEMO-HUAWEI"),
        StoreApp("p1-qq", "p1-android", StoreId.QQ, "DEMO-YYB"),
        StoreApp("p1-apple", "p1-ios", StoreId.APPLE, "DEMO-APPLE"),
    ]
    reg.credential_accounts.append(CredentialAccount("p1-huawei-cred", StoreId.HUAWEI, "account", "HUAWEI_* (.env)"))
    return reg


def test_roundtrip_preserves_all_entities():
    reg = make_registry()
    data = reg.to_dict()
    reg2 = Registry.from_dict(data)
    assert len(reg2.products) == 1 and len(reg2.platform_apps) == 2
    assert len(reg2.store_apps) == 3 and len(reg2.credential_accounts) == 1
    assert reg2.store_apps[1].store_id == StoreId.QQ      # 应用宝命名决议=qq


def test_store_platform_match_enforced():
    reg = make_registry()
    reg.store_apps.append(StoreApp("bad", "p1-android", StoreId.APPLE, "X"))  # android 应用挂 apple 店
    with pytest.raises(ModelError, match="平台不匹配"):
        reg.validate()


def test_dangling_product_reference_rejected():
    reg = make_registry()
    reg.platform_apps.append(PlatformApp("x-android", "ghost", "android", "com.x"))
    with pytest.raises(ModelError, match="不存在的 product"):
        reg.validate()


def test_dangling_store_app_reference_rejected():
    reg = make_registry()
    reg.release_tasks.append(ReleaseTask("t1", "p1", "示例任务"))
    reg.release_items.append(ReleaseItem("i1", "t1", "ghost-store-app", ""))
    with pytest.raises(ModelError, match="不存在的 store_app"):
        reg.validate()


def test_credential_scope_must_match_store():
    reg = make_registry()
    # 应用宝(qq) scope 必须是 app；误标 account 应被拦截
    reg.credential_accounts.append(CredentialAccount("bad-qq-cred", StoreId.QQ, "account", "YYB_* (.env)"))
    with pytest.raises(ModelError, match="scope"):
        reg.validate()


def test_unknown_store_id_rejected():
    reg = make_registry()
    reg.credential_accounts.append(CredentialAccount("bad-store", "yyb", "app", "ref"))  # yyb 已弃用
    with pytest.raises(ModelError, match="store_id 非法"):
        reg.validate()


def test_review_event_requires_reason_source_default():
    reg = make_registry()
    reg.release_items.append(ReleaseItem("i1", "none-task", "p1-huawei", ""))
    # 上面 task/store 引用缺失会先报——构造合法链
    reg2 = make_registry()
    reg2.release_tasks.append(ReleaseTask("t1", "p1", "示例任务"))
    reg2.release_items.append(ReleaseItem("i1", "t1", "p1-huawei", ""))
    reg2.review_events.append(ReviewEvent("e1", "i1", "rejected", reason="市场接口未提供", reason_source="manual", raw_state="REJECTED"))
    data = reg2.to_dict()
    ev = data["review_events"][0]
    assert ev["reason_source"] == "manual" and ev["raw_state"] == "REJECTED"


def test_artifact_supports_asc_build_without_file():
    reg = make_registry()
    reg.artifacts.append(Artifact("a1", "p1-ios", "asc_build", "1.9.1", build_number="12", remote_build_id="ASC123"))
    data = reg.to_dict()
    assert data["artifacts"][0]["file_path"] == "" and data["artifacts"][0]["remote_build_id"] == "ASC123"
    Registry.from_dict(data).validate()   # 远端构建无本地文件是合法形态
