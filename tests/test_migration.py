# -*- coding: utf-8 -*-
"""Phase 1 迁移测试：catalog+apps.py → registry（dry-run/apply/备份/校验失败回滚）。"""
import json
import pytest
from pathlib import Path
from family.migration import migrate, build_registry_from_sources
from family.model import ModelError


@pytest.fixture
def catalog_file(tmp_path):
    data = {
        "categories": [{
            "name": "示例", "apps": [{
                "id": "demo", "name": "示例应用（DEMO）",
                "package_name": "com.example.demo",
                "apk_build": "/tmp/demo-huawei.apk",
                "version_name": "1.0.0", "version_code": 1,
            }]
        }]
    }
    p = tmp_path / "catalog.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def test_build_registry_shapes(catalog_file):
    reg = build_registry_from_sources(catalog_file)
    assert len(reg.products) >= 1
    android = [p for p in reg.platform_apps if p.platform == "android"]
    ios = [p for p in reg.platform_apps if p.platform == "ios"]
    assert android and ios                                   # 双平台应用
    assert any(s.store_id == "apple" for s in reg.store_apps)  # Apple StoreApp
    # 种子（demo-app）：已登记 qq/apple 公开 ID → external 齐全；
    # 未登记的店允许为空（status=pending，适配器按包名解析）
    demo = [s for s in reg.store_apps if s.store_app_id.startswith("demo-app-")]
    assert demo and all(s.external_app_id for s in demo
                        if s.store_id in ("qq", "apple"))
    assert any(s.store_id == "xiaomi" for s in demo)  # 小米不再漏建条目（11-30 修复）
    assert all(s.status == "pending" for s in demo
               if not s.external_app_id and s.store_id not in ("vivo", "xiaomi"))  # vivo/小米按包名解析恒 active


def test_dry_run_does_not_write(catalog_file, tmp_path):
    out = tmp_path / "registry.json"
    result = migrate(dry_run=True, catalog_path=catalog_file, out_path=out)
    assert result["dry_run"] is True and not out.exists()


def test_apply_writes_and_backup(catalog_file, tmp_path):
    out = tmp_path / "registry.json"
    out.write_text('{"version":"0","products":[]}', encoding="utf-8")   # 旧文件触发备份
    result = migrate(dry_run=False, catalog_path=catalog_file, out_path=out)
    assert result["written"] is True
    assert "backup" in result                                           # 迁移前备份
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["version"] == "1" and data["products"]


def test_invalid_reference_blocks_write(catalog_file, tmp_path):
    """引用完整性失败时不落盘（validate 先验）。"""
    reg = build_registry_from_sources(catalog_file)
    reg.platform_apps.append(__import__("family.model", fromlist=["PlatformApp"]).PlatformApp(
        "ghost-android", "ghost-product", "android", "com.ghost"))
    with pytest.raises(ModelError):
        reg.validate()
    # migrate 内部 validate 失败 → 异常向上，registry.json 不落盘
    out = tmp_path / "registry.json"
    reg2 = build_registry_from_sources(catalog_file)
    from family.model import save_registry
    reg2.platform_apps.append(__import__("family.model", fromlist=["PlatformApp"]).PlatformApp(
        "ghost-android", "ghost-product", "android", "com.ghost"))
    with pytest.raises(ModelError):
        save_registry(reg2, out)
    assert not out.exists()


def test_remigrate_preserves_runtime_entities(catalog_file, tmp_path):
    """重迁移保护：任务/事件等运行时实体不被 migrate --apply 清空。"""
    out = tmp_path / "registry.json"
    migrate(dry_run=False, catalog_path=catalog_file, out_path=out)
    data = json.loads(out.read_text(encoding="utf-8"))
    data["release_tasks"] = [{"task_id": "rt-1", "product_id": "demo-app",
                              "task_name": "历史任务", "status": "succeeded"}]
    data["release_items"] = [{"release_item_id": "ri-1", "task_id": "rt-1",
                              "store_app_id": "demo-app-honor", "artifact_id": ""}]
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    result = migrate(dry_run=False, catalog_path=catalog_file, out_path=out)
    assert result["preserved_runtime"]["release_tasks"] == 1
    data2 = json.loads(out.read_text(encoding="utf-8"))
    assert data2["release_tasks"][0]["task_id"] == "rt-1"
    assert data2["release_items"][0]["release_item_id"] == "ri-1"
