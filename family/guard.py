# -*- coding: utf-8 -*-
"""versionCode 全渠道守卫。

家族铁律：发版 versionCode = 全渠道线上最大 + 1（机器判新旧，商店机审强卡；
11-09 +9 / 11-16 +2 两次返工实锤收敛）。本守卫在提审前聚合六店线上版本，
本地包 code ≤ 线上最大即拦截。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List

from app_store.registry import get_adapter

# 六店查询顺序（仅展示用）
SIX_STORES = ["huawei", "honor", "xiaomi", "oppo", "vivo", "qq"]


def query_all(credentials: Dict[str, Any], package: str,
              stores: List[str] = None, timeout: int = 60) -> Dict[str, dict]:
    """并行聚合各店线上/审核中版本。单店失败不拖垮全局（记录 error）。"""
    stores = stores or SIX_STORES
    out: Dict[str, dict] = {}

    def one(store: str) -> tuple:
        try:
            st = get_adapter(store, credentials).query_status(package)
            return store, {
                "live_codes": list(st.live_version_codes),
                "live_names": list(st.live_version_names),
                "reviewing": list(st.reviewing_version_names),
                "summary": st.summary,
            }
        except Exception as e:  # noqa: BLE001 - 守卫要容错单店故障
            return store, {"error": f"{type(e).__name__}: {e}"}

    with ThreadPoolExecutor(max_workers=len(stores)) as ex:
        futs = [ex.submit(one, s) for s in stores]
        for f in as_completed(futs, timeout=timeout):
            store, row = f.result()
            out[store] = row
    return out


def online_max_code(rows: Dict[str, dict]) -> int:
    codes: List[int] = []
    for row in rows.values():
        codes.extend(c for c in row.get("live_codes", []) if isinstance(c, int))
    return max(codes) if codes else 0


def guard(credentials: Dict[str, Any], package: str, local_code: int,
          stores: List[str] = None, allow_unverified: bool = False) -> Dict[str, Any]:
    """返回 {ok, online_max, expected_min, rows, unverified, message}。

    fail-closed 口径（2026-11-26 修复）：查询失败的店不再静默跳过——
    其线上版本未知，守卫按不通过处理，防止 online_max 被拉低错误放行。
    人工确认后可 allow_unverified=True 豁免（CLI --allow-unverified，输出留痕）。
    """
    rows = query_all(credentials, package, stores)
    unverified = sorted(s for s, row in rows.items() if "error" in row)
    max_code = online_max_code(rows)
    code_ok = local_code > max_code
    ok = code_ok and (not unverified or allow_unverified)
    if not code_ok:
        message = (f"❌ 拦截：本地 {local_code} ≤ 线上最大 {max_code}，"
                   f"发版 code 至少 {max_code + 1}（全渠道最大+1 铁律）")
    elif unverified and not allow_unverified:
        message = (f"❌ 拦截：{', '.join(unverified)} 状态查询失败，线上最大版本无法确认——"
                   f"守卫按不通过处理（fail-closed，防静默放行）。"
                   f"修复查询后重试，或人工核实后加 --allow-unverified 豁免")
    else:
        message = f"✅ 通过：本地 {local_code} > 线上最大 {max_code}"
        if unverified:
            message += f"（⚠️ 人工豁免：{', '.join(unverified)} 查询失败未参与比对）"
    return {
        "ok": ok,
        "online_max": max_code,
        "expected_min": max_code + 1,
        "local_code": local_code,
        "unverified": unverified,
        "rows": rows,
        "message": message,
    }
