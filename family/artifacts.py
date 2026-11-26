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
}
KNOWN_CHANNELS = list(CHANNEL_TO_STORE.keys())


def parse_channel(filename: str) -> Optional[str]:
    """从文件名解析渠道标识（-huawei/-yyb 等），未匹配返回 None（不猜）。"""
    stem = Path(filename).stem.lower()
    for ch in KNOWN_CHANNELS:
        if stem.endswith("-" + ch) or f"-{ch}-" in stem:
            return ch
    return None


def store_for_channel(channel: Optional[str]) -> Optional[str]:
    return CHANNEL_TO_STORE.get(channel)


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


def save_artifacts(items: List[Artifact], path: Path = ARTIFACTS_PATH) -> Path:
    """按 (platform_app_id, channel) 去重覆盖（同渠道新版本覆盖旧记录）。"""
    merged: Dict[str, Artifact] = {}
    for old in load_artifacts(path):
        merged[f"{old.platform_app_id}|{old.channel}|{old.version}"] = old
    for it in items:
        merged[f"{it.platform_app_id}|{it.channel}|{it.version}"] = it
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": "1",
                               "artifacts": [asdict(a) for a in merged.values()]},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out)
    os.chmod(out, stat.S_IRUSR | stat.S_IWUSR)
    return out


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
