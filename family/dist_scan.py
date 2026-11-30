# -*- coding: utf-8 -*-
"""家族仓 dist/android 产物扫描：包名 / versionCode / ABI 清单。

ABI 检测与 hub qq.py 的口径一致（lib/ 下子目录即 ABI），
yyb 双 ABI 守卫依赖这里的结果：含 armeabi-v7a 的包在应用宝须走 apk32 兼容槽位。
"""
from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Dict, List

from app_store.apk_meta import parse_build

_ABI_32 = {"armeabi", "armeabi-v7a", "x86", "mips"}
_ABI_64 = {"arm64-v8a", "x86_64", "mips64", "mips64r2"}


def apk_abis(path: str) -> List[str]:
    found = set()
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.startswith("lib/"):
                parts = name.split("/")
                if len(parts) >= 3 and parts[2]:
                    found.add(parts[1])
    return sorted(found)


def abi_kind(abis: List[str]) -> str:
    """arm64-only / 32+64 双架构 / 其他。"""
    s = set(abis)
    if s and s.issubset(_ABI_64):
        return "arm64-only"
    if s & _ABI_32:
        return "dual-abi" if s & _ABI_64 else "32bit-only"
    return "no-native-lib"


def apk_manifest_channel(path: str) -> str:
    """从 APK manifest meta-data 读真实渠道标识（CHANNEL），无则返回空串。

    渠道包由 manifestPlaceholders 注入（构建期写入），比文件名可靠——
    文件可改名，manifest 改不了（2026-11-27 上传认包链路拍板：解析真实元数据）。
    """
    try:
        import logging
        logging.getLogger("androguard").setLevel(logging.ERROR)
        from androguard.core.apk import APK
        apk = APK(path)
        ns = "{http://schemas.android.com/apk/res/android}"
        for md in apk.get_android_manifest_xml().iter("meta-data"):
            if md.get(ns + "name") == "CHANNEL":
                return (md.get(ns + "value") or "").strip().lower()
    except Exception:  # noqa: BLE001
        return ""
    return ""


def hap_manifest_info(path: str) -> Dict:
    """解析 HAP（鸿蒙安装包，实为 zip）元信息：bundleName / versionCode / versionName。

    优先读 pack.info（summary.app 节，打包器生成的权威摘要），
    兜底 module.json（编译后的模块清单，字段同义）。
    非法 HAP（非 zip / 缺两处清单）抛 ValueError——与 parse_apk 的硬阻断口径一致。
    """
    import json as _json
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "pack.info" in names:
                info = _json.loads(z.read("pack.info").decode("utf-8"))
                app = ((info.get("summary") or {}).get("app")) or {}
                ver = app.get("version") or {}
                if app.get("bundleName"):
                    return {"package": app["bundleName"],
                            "version_name": str(ver.get("name") or ""),
                            "version_code": int(ver.get("code") or 0)}
            if "module.json" in names:
                mod = _json.loads(z.read("module.json").decode("utf-8"))
                app = mod.get("app") or {}
                if app.get("bundleName"):
                    return {"package": app["bundleName"],
                            "version_name": str(app.get("versionName") or ""),
                            "version_code": int(app.get("versionCode") or 0)}
    except zipfile.BadZipFile:
        raise ValueError(f"非法 HAP（不是 zip 包）: {path}")
    except (KeyError, ValueError, _json.JSONDecodeError) as e:
        raise ValueError(f"HAP 清单解析失败: {path}（{e}）")
    raise ValueError(f"非法 HAP（缺 pack.info/module.json 或 bundleName）: {path}")


def scan_dir(dist_dir: str) -> List[Dict]:
    """扫描目录下全部 .apk，返回元信息列表（按文件名排序）。"""
    d = Path(dist_dir).expanduser()
    if not d.is_dir():
        raise FileNotFoundError(f"产物目录不存在: {d}")
    rows: List[Dict] = []
    for apk in sorted(d.glob("*.apk")):
        meta = parse_build(str(apk))
        abis = apk_abis(str(apk))
        rows.append({
            "file": apk.name,
            "path": str(apk),
            "package": meta.get("package_name") or meta.get("package") or "",
            "version_name": meta.get("version_name") or "",
            "version_code": int(meta.get("version_code") or 0),
            "abis": abis,
            "abi_kind": abi_kind(abis),
            "size_mb": round(apk.stat().st_size / 1024 / 1024, 1),
        })
    return rows
