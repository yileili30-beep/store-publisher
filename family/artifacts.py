# -*- coding: utf-8 -*-
"""Phase 3a 构建产物持久层（FB-001/ART-004/005）。

- dist/android/*.apk → Artifact 记录（渠道从文件名解析，yyb→qq 命名决议沿用）
- 持久化 config/artifacts.json（gitignored：含本机路径）
- 映射建议：channel 与 store_id 直接同名匹配（命名规范 -<channel>.apk），
  无法匹配的产物标 unmatched（人工确认，不猜）
"""
from __future__ import annotations

import json
import os
import stat
from datetime import datetime
from pathlib import Path
from dataclasses import asdict
from typing import Dict, List, Optional

from .model import Artifact, StoreId

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_PATH = REPO_ROOT / "config" / "artifacts.json"

# 渠道文件名标识 → store_id（产物命名规范：*-{channel}.apk）
CHANNEL_TO_STORE = {
    "huawei": StoreId.HUAWEI, "honor": StoreId.HONOR, "xiaomi": StoreId.XIAOMI,
    "oppo": StoreId.OPPO, "vivo": StoreId.VIVO, "yyb": StoreId.QQ, "qq": StoreId.QQ,
    "huawei-harmony": StoreId.HUAWEI_HARMONY,  # 鸿蒙 HAP（AGC 独立应用条目）
    "apple": StoreId.APPLE,                    # iOS TestFlight 远端构建（asc_build）
}
KNOWN_CHANNELS = list(CHANNEL_TO_STORE.keys())


def harmony_package_of(app: Dict) -> str:
    """应用的鸿蒙包名：注册表 stores.huawei-harmony.package 优先，缺省 <安卓包名>.huawei。

    家族两款 App 的 HAP pack.info 实锤均为 .huawei 后缀（2026-11-30）。
    """
    h = (app.get("stores") or {}).get("huawei-harmony") or {}
    return h.get("package") or (app.get("package", "") + ".huawei")


def parse_channel(filename: str) -> Optional[str]:
    """从文件名解析渠道标识（-huawei/-yyb 等），未匹配返回 None（不猜）。"""
    stem = Path(filename).stem.lower()
    for ch in KNOWN_CHANNELS:
        if stem.endswith("-" + ch) or f"-{ch}-" in stem:
            return ch
    return None


def store_for_channel(channel: Optional[str]) -> Optional[str]:
    return CHANNEL_TO_STORE.get(channel)


def inspect_apk(tmp_path: str, orig_name: str) -> Dict:
    """认包识别（主流程前两步：自动识别应用 + 自动识别渠道 + 推荐市场）。

    纯解析零落盘零网络：包名去注册表认应用，manifest CHANNEL 映射推荐市场。
    认不出应用（matched_app=None）由前端引导登记新应用；推荐市场用户可手改，
    最终仍以 ingest_apk 的硬校验为准（识别是推荐，入库是裁决）。
    """
    from app_store.apk_meta import parse_apk
    from .apps import FAMILY_APPS
    from .dist_scan import apk_abis, abi_kind, apk_manifest_channel

    meta = parse_apk(tmp_path)
    channel = apk_manifest_channel(tmp_path) or (parse_channel(orig_name) or "")
    store = store_for_channel(channel)
    matched = None
    for key, a in FAMILY_APPS.items():
        if a.get("package") == meta["package_name"]:
            matched = {"key": key, "name": a.get("name"),
                       "stores": sorted((a.get("stores") or {}).keys())}
            break
    return {"package": meta["package_name"], "version_name": meta.get("version_name") or "",
            "version_code": int(meta.get("version_code") or 0),
            "label": meta.get("label") or "", "channel": channel,
            "recommended_store": str(store or ""), "matched_app": matched,
            "abi": abi_kind(apk_abis(tmp_path))}


def ingest_apk(app_key: str, app: Dict, store: str, tmp_path: str, orig_name: str,
               creds: Optional[Dict] = None) -> Dict:
    """上传 APK 认包入库（2026-11-27 拍板链路①-⑤：选应用→选市场→传包→比对→保存）。

    解析真实元数据（包名/版本/versionCode/manifest CHANNEL/ABI/sha256）
    → 与所选应用和市场比对：包名、渠道**硬阻断**（不过不落任何痕迹）；
    版本守卫为信息级（查询失败不拦——提交时 guard 仍 fail-closed；
    确定不过（code ≤ 线上最大）则拦截：永远发不出去的包不入可发布产物库）。
    全过 → 落 dist 标准命名 + artifacts.json 登记 + 台账入账（type=UPLOAD 来源可辨）。
    """
    import hashlib
    import shutil
    from app_store.apk_meta import parse_apk
    from .dist_scan import apk_abis, abi_kind, apk_manifest_channel

    meta = parse_apk(tmp_path)  # 非法 APK 在此抛 StoreError
    checks: List[Dict] = []

    # ④-a 预期包名比对（硬阻断——上游老链路"警告但仍保存"缺陷的根治）
    if meta["package_name"] != app["package"]:
        raise ValueError(
            f"包名不匹配：APK 内={meta['package_name']} ≠ 应用「{app.get('name', app_key)}」"
            f"配置={app['package']}——已拦截，未保存")
    checks.append({"name": "包名匹配", "ok": True, "detail": meta["package_name"]})

    # ④-b 预期渠道比对（manifest 真实渠道优先，文件名兜底；硬阻断）
    channel = apk_manifest_channel(tmp_path) or (parse_channel(orig_name) or "")
    if not channel:
        raise ValueError("未解析到渠道标识（manifest 无 CHANNEL，文件名亦无 -honor 等后缀）"
                         "——无法映射市场，已拦截，未保存")
    mapped = store_for_channel(channel)
    if str(mapped) != store:
        raise ValueError(f"渠道不匹配：包内渠道={channel}（映射市场 {mapped}）≠ 所选市场={store}"
                         f"——已拦截，未保存")
    checks.append({"name": "渠道匹配", "ok": True, "detail": f"{channel} → {store}"})

    # ④-c 版本守卫（信息级比对；确定性失败才拦截）
    guard_row: Dict = {"name": "版本守卫", "ok": True, "detail": "未验证（凭证/网络不可用，提交时仍强制校验）"}
    code = int(meta.get("version_code") or 0)
    if creds:
        try:
            from .guard import guard as run_guard
            g = run_guard(creds, meta["package_name"], code, stores=[store])
            if g["ok"]:
                guard_row = {"name": "版本守卫", "ok": True, "detail": g["message"]}
            elif g.get("unverified"):
                guard_row = {"name": "版本守卫", "ok": True,
                             "detail": f"未验证（{','.join(g['unverified'])} 查询失败，提交时仍强制校验）"}
            else:
                raise ValueError(f"版本守卫拦截：{g['message']}——已拦截，未保存")
        except ValueError:
            raise
        except Exception:  # noqa: BLE001 查询异常按未验证放行（提交时 fail-closed 兜底）
            pass
    checks.append(guard_row)

    # ⑤ 保存：dist 标准命名落盘（同渠道同版本重传=覆盖，sha256 重算）
    dist_dir = Path(os.path.expanduser(app.get("repo", ""))) / (app.get("dist") or "dist/android")
    dist_dir.mkdir(parents=True, exist_ok=True)
    dest = dist_dir / f"{app.get('name', app_key)}V{meta['version_name']}-{channel}.apk"
    shutil.copyfile(tmp_path, dest)
    h = hashlib.sha256()
    with open(dest, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    sha = h.hexdigest()
    checks.append({"name": "SHA256", "ok": True, "detail": f"{sha[:16]}…"})

    artifact = Artifact(
        artifact_id=f"{app_key}-{channel}-{code}", platform_app_id=f"{app_key}-android",
        artifact_type="apk", version=meta["version_name"] or "", build_number=str(code),
        package_identifier=meta["package_name"], file_path=str(dest),
        channel=channel, abi=abi_kind(apk_abis(str(dest))),
        created_at=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    save_artifacts([artifact], ARTIFACTS_PATH)  # 显式传路径：调用期查模块全局，测试可 monkeypatch

    # 台账入账（"包"的账：上传来源可辨；reconcile 免豁免直过）
    ledger = Path(os.path.expanduser(app.get("repo", ""))) / "build-log.jsonl"
    row = {"batch": f"upload-{datetime.now().strftime('%Y%m%d%H%M%S')}",
           "app": app.get("name", app_key), "platform": "android", "channel": channel,
           "type": "TEST" if code >= 9000 else "RELEASE",
           "version": artifact.version, "code": code,
           "time": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
           "artifact": str(dest), "sha256": sha, "store_status": "未上架"}
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

    return {"artifact_id": artifact.artifact_id, "file_path": str(dest),
            "version": artifact.version, "build_number": artifact.build_number,
            "channel": channel, "store": store, "abi": artifact.abi,
            "sha256": sha, "label": meta.get("label") or "", "checks": checks}


def inspect_hap(tmp_path: str, orig_name: str) -> Dict:
    """鸿蒙包认包识别（与 inspect_apk 同口径：纯解析零落盘零网络）。

    接受 .app（正式上架包）与 .hap（测试包），都读 zip 内 pack.info；
    鸿蒙包名 ≠ 安卓包名（<pkg>.huawei，pack.info 实锤），按鸿蒙包名认应用；
    渠道固定 huawei-harmony（鸿蒙只上 AGC 一个店，无多渠道）。
    """
    from .apps import FAMILY_APPS
    from .dist_scan import hap_manifest_info

    meta = hap_manifest_info(tmp_path)
    matched = None
    for key, a in FAMILY_APPS.items():
        if harmony_package_of(a) == meta["package"]:
            matched = {"key": key, "name": a.get("name"),
                       "stores": sorted((a.get("stores") or {}).keys())}
            break
    return {"package": meta["package"], "version_name": meta.get("version_name") or "",
            "version_code": int(meta.get("version_code") or 0),
            "label": "", "channel": "huawei-harmony",
            "recommended_store": StoreId.HUAWEI_HARMONY, "matched_app": matched,
            "abi": "", "artifact_type": "hap"}


def ingest_hap(app_key: str, app: Dict, tmp_path: str, orig_name: str,
               creds: Optional[Dict] = None) -> Dict:
    """鸿蒙包认包入库（与 ingest_apk 同链路①-⑤：包名硬阻断→版本守卫信息级→落盘登记入账）。

    接受 .app（正式上架包）与 .hap（测试包），都读 zip 内 pack.info 解析；
    落盘保留原扩展名到 repo/dist/ohos；登记 artifact_type=hap、channel=huawei-harmony；
    台账 platform=harmony。送审时由华为适配器按扩展名拦截 .hap（只 .app 可送审）。
    """
    import hashlib
    import shutil
    from .dist_scan import hap_manifest_info

    meta = hap_manifest_info(tmp_path)  # 非法 HAP 在此抛 ValueError
    checks: List[Dict] = []

    # ④-a 预期鸿蒙包名比对（硬阻断）
    expect_pkg = harmony_package_of(app)
    if meta["package"] != expect_pkg:
        raise ValueError(
            f"鸿蒙包名不匹配：HAP 内={meta['package']} ≠ 应用「{app.get('name', app_key)}」"
            f"预期={expect_pkg}——已拦截，未保存")
    checks.append({"name": "包名匹配", "ok": True, "detail": meta["package"]})

    # ④-b 版本守卫（信息级；确定性失败才拦截——code ≤ 鸿蒙线上最大则永远发不出去）
    code = int(meta.get("version_code") or 0)
    guard_row: Dict = {"name": "版本守卫", "ok": True, "detail": "未验证（凭证/网络不可用，提交时仍强制校验）"}
    if creds:
        try:
            from .guard import guard as run_guard
            g = run_guard(creds, meta["package"], code, stores=[StoreId.HUAWEI_HARMONY])
            if g["ok"]:
                guard_row = {"name": "版本守卫", "ok": True, "detail": g["message"]}
            elif g.get("unverified"):
                guard_row = {"name": "版本守卫", "ok": True,
                             "detail": f"未验证（{','.join(g['unverified'])} 查询失败，提交时仍强制校验）"}
            else:
                raise ValueError(f"版本守卫拦截：{g['message']}——已拦截，未保存")
        except ValueError:
            raise
        except Exception:  # noqa: BLE001 查询异常按未验证放行（提交时 fail-closed 兜底）
            pass
    checks.append(guard_row)

    # ⑤ 保存：dist/ohos 标准命名落盘 + 登记 + 台账（.app 正式包 / .hap 测试包保留原扩展名）
    dist_dir = Path(os.path.expanduser(app.get("repo", ""))) / (app.get("dist_ohos") or "dist/ohos")
    dist_dir.mkdir(parents=True, exist_ok=True)
    suffix = ".app" if orig_name.lower().endswith(".app") else ".hap"
    dest = dist_dir / f"{app.get('name', app_key)}V{meta['version_name']}-huawei-harmony{suffix}"
    shutil.copyfile(tmp_path, dest)
    h = hashlib.sha256()
    with open(dest, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    sha = h.hexdigest()
    checks.append({"name": "SHA256", "ok": True, "detail": f"{sha[:16]}…"})

    artifact = Artifact(
        artifact_id=f"{app_key}-huawei-harmony-{code}", platform_app_id=f"{app_key}-harmony",
        artifact_type="hap", version=meta["version_name"] or "", build_number=str(code),
        package_identifier=meta["package"], file_path=str(dest),
        channel="huawei-harmony", abi="",
        created_at=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    save_artifacts([artifact], ARTIFACTS_PATH)

    ledger = Path(os.path.expanduser(app.get("repo", ""))) / "build-log.jsonl"
    row = {"batch": f"upload-{datetime.now().strftime('%Y%m%d%H%M%S')}",
           "app": app.get("name", app_key), "platform": "harmony", "channel": "huawei-harmony",
           "type": "TEST" if code >= 9000 else "RELEASE",
           "version": artifact.version, "code": code,
           "time": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
           "artifact": str(dest), "sha256": sha, "store_status": "未上架"}
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

    return {"artifact_id": artifact.artifact_id, "file_path": str(dest),
            "version": artifact.version, "build_number": artifact.build_number,
            "channel": "huawei-harmony", "store": StoreId.HUAWEI_HARMONY, "abi": "",
            "sha256": sha, "label": "", "checks": checks}


def ingest_asc_build(app_key: str, app: Dict, build: Dict,
                     creds: Optional[Dict] = None) -> Dict:
    """TestFlight 构建关联入库（iOS 无本地产物，远端态登记；2026-11-30 P2）。

    build = apple.list_builds 的一行：{build_id, version_name, build_number,
    processing_state, uploaded_date}。校验：版本号/构建号非空、应用已登记苹果
    appId、processing_state=VALID（还在处理的构建不可送审）；
    登记 artifact_type=asc_build、remote_build_id=ASC Build ID、file_path 空；
    台账 platform=ios 入账（source=testflight 可辨）。
    """
    from datetime import datetime as _dt

    build_id = str(build.get("build_id") or "").strip()
    version = str(build.get("version_name") or "").strip()
    build_number = str(build.get("build_number") or "").strip()
    checks: List[Dict] = []
    if not build_id:
        raise ValueError("缺 build_id（ASC 构建 ID）——已拦截，未保存")
    if not version:
        raise ValueError("构建缺商店版本号（preReleaseVersion.version）——已拦截，未保存")
    if not build_number or not build_number.isdigit():
        raise ValueError(f"构建号非法（须纯数字）: {build_number!r}——已拦截，未保存")
    apple_id = ((app.get("stores") or {}).get("apple") or {}).get("app_id", "")
    if not apple_id:
        raise ValueError(f"应用「{app.get('name', app_key)}」未登记 App Store appId——"
                         "先到「应用信息」面板补 APPLE_APP_ID，已拦截，未保存")
    checks.append({"name": "苹果 appId 已登记", "ok": True, "detail": apple_id})
    state = str(build.get("processing_state") or "").upper()
    if state and state != "VALID":
        raise ValueError(f"构建尚在处理中（processingState={state}），等 Apple 处理完再送审"
                         "——已拦截，未保存")
    checks.append({"name": "构建状态 VALID", "ok": True,
                   "detail": state or "未提供（列表未返回，提交时 Apple 侧再验）"})

    artifact = Artifact(
        artifact_id=f"{app_key}-apple-{build_number}", platform_app_id=f"{app_key}-ios",
        artifact_type="asc_build", version=version, build_number=build_number,
        package_identifier=app.get("package", ""), file_path="",
        remote_build_id=build_id, channel="apple", abi="",
        created_at=_dt.now().strftime("%Y-%m-%dT%H:%M:%S"))
    save_artifacts([artifact], ARTIFACTS_PATH)

    ledger = Path(os.path.expanduser(app.get("repo", ""))) / "build-log.jsonl"
    row = {"batch": f"upload-{_dt.now().strftime('%Y%m%d%H%M%S')}",
           "app": app.get("name", app_key), "platform": "ios", "channel": "apple",
           "type": "RELEASE", "version": version, "code": int(build_number),
           "time": _dt.now().strftime("%Y-%m-%dT%H:%M:%S"),
           "artifact": f"testflight:{build_id}", "sha256": "",
           "store_status": "未上架", "source": "testflight",
           "uploaded_date": str(build.get("uploaded_date") or "")}
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    checks.append({"name": "台账入账", "ok": True, "detail": "platform=ios / source=testflight"})

    return {"artifact_id": artifact.artifact_id, "file_path": "",
            "version": artifact.version, "build_number": artifact.build_number,
            "channel": "apple", "store": "apple", "abi": "",
            "sha256": "", "label": "", "remote_build_id": build_id, "checks": checks}


def scan_to_artifacts(dist_dir: str, product_id: str,
                      platform_app_id: str) -> List[Artifact]:
    """扫描目录 → Artifact 列表（channel 未匹配时置空由人工确认）。"""
    from .dist_scan import scan_dir
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    out: List[Artifact] = []
    for row in scan_dir(dist_dir):
        channel = parse_channel(row["file"])
        out.append(Artifact(
            artifact_id=f"{product_id}-{channel or Path(row['file']).stem}-{row['version_code']}",
            platform_app_id=platform_app_id,
            artifact_type="apk",
            version=row["version_name"],
            build_number=str(row["version_code"]),
            package_identifier=row["package"],
            file_path=row["path"],
            channel=channel or "",
            abi=row["abi_kind"],
            created_at=now,
        ))
    return out


def load_artifacts(path: Path = ARTIFACTS_PATH) -> List[Artifact]:
    p = Path(path)
    if not p.is_file():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    return [Artifact(**{k: v for k, v in it.items() if k in Artifact.__dataclass_fields__})
            for it in data.get("artifacts", [])]


def _dump_artifacts(items: List[Artifact], path: Path) -> Path:
    """全量覆写（原子替换 + 600 权限）。"""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": "1",
                               "artifacts": [asdict(a) for a in items]},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out)
    os.chmod(out, stat.S_IRUSR | stat.S_IWUSR)
    return out


def save_artifacts(items: List[Artifact], path: Path = ARTIFACTS_PATH) -> Path:
    """按 (platform_app_id, channel, version) 去重覆盖（同渠道新版本覆盖旧记录）。"""
    merged: Dict[str, Artifact] = {}
    for old in load_artifacts(path):
        merged[f"{old.platform_app_id}|{old.channel}|{old.version}"] = old
    for it in items:
        merged[f"{it.platform_app_id}|{it.channel}|{it.version}"] = it
    return _dump_artifacts(list(merged.values()), path)


def remove_artifact(artifact_id: str, path: Path = ARTIFACTS_PATH) -> bool:
    """移除单条产物登记（文件不动——只清账；文件清理由 dist 保留规则负责）。"""
    items = load_artifacts(path)
    rest = [a for a in items if a.artifact_id != artifact_id]
    if len(rest) == len(items):
        return False
    _dump_artifacts(rest, path)
    return True


def prune_missing(path: Path = ARTIFACTS_PATH) -> List[str]:
    """清掉指向已不存在文件的登记（dist 保留规则清了旧包后，账上残留会误导对账爆红）。

    file_path 为空（远端产物）保留不动。返回被清掉的 artifact_id 列表。
    """
    items = load_artifacts(path)
    keep = [a for a in items if not a.file_path or os.path.isfile(a.file_path)]
    removed = [a.artifact_id for a in items if a not in keep]
    if removed:
        _dump_artifacts(keep, path)
    return removed


def mapping_suggestions(items: List[Artifact]) -> Dict[str, dict]:
    """产物→市场映射建议：channel 同名匹配 store_id；无 channel/未匹配标 unmatched。"""
    sug: Dict[str, dict] = {}
    for a in items:
        store = store_for_channel(a.channel or None)
        sug[a.artifact_id] = {
            "file": Path(a.file_path).name if a.file_path else "(远端)",
            "channel": a.channel or "(未识别)",
            "store_id": store or "(unmatched)",
            "abi": a.abi,
            "note": ("yyb 双 ABI 包走应用宝 apk32/apk64 双槽位" if a.channel == "yyb" and a.abi == "dual-abi" else ""),
        }
    return sug
