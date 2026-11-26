# -*- coding: utf-8 -*-
"""家族命令入口：sync-credentials / status / scan / guard。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app_store.config import load_credentials
from app_store.registry import get_adapter

from .apps import get_app
from .env_bridge import CREDENTIALS_PATH, sync
from .guard import guard as run_guard, query_all, SIX_STORES
from .dist_scan import scan_dir


def _json_out(payload) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_sync_credentials(_args) -> int:
    out = sync()
    print(f"✅ 已生成 {out}（600 权限，gitignore 保护）")
    return 0


def cmd_status(args) -> int:
    app = get_app(args.app)
    creds = load_credentials(str(CREDENTIALS_PATH))
    rows = query_all(creds, app["package"], args.stores)
    print(f"【{app['name']}】{app['package']} 六店状态：")
    for store, row in rows.items():
        if "error" in row:
            print(f"  {store:8s} ⚠️  {row['error']}")
        else:
            live = ",".join(map(str, row["live_codes"])) or "-"
            reviewing = ",".join(row["reviewing"]) or "-"
            print(f"  {store:8s} 线上code={live:6s} 审核中={reviewing}")
    if args.json:
        _json_out(rows)
    return 0


def cmd_scan(args) -> int:
    rows = scan_dir(args.dist)
    print(f"扫描 {args.dist}（{len(rows)} 个包）：")
    for r in rows:
        print(f"  {r['file']:50s} {r['version_name']}({r['version_code']}) "
              f"{r['abi_kind']:12s} {r['size_mb']}MB")
    if args.json:
        _json_out(rows)
    return 0


def cmd_guard(args) -> int:
    app = get_app(args.app)
    from .dist_scan import apk_abis, abi_kind
    from app_store.apk_meta import parse_build
    meta = parse_build(args.apk)
    code = int(meta.get("version_code") or 0)
    abis = apk_abis(args.apk)
    kind = abi_kind(abis)
    print(f"包：{args.apk}\n  版本 {meta.get('version_name')}({code}) ABI={kind} {abis}")
    if args.apk and "yyb" not in Path(args.apk).name and kind == "dual-abi":
        print("  ⚠️ 提醒：双 ABI 包仅应用宝(yyb)渠道需要，其余渠道应为 arm64-only——确认没拿错包")
    creds = load_credentials(str(CREDENTIALS_PATH))
    result = run_guard(creds, app["package"], code, args.stores)
    print(result["message"])
    for store, row in sorted(result["rows"].items()):
        tag = f"⚠️ {row['error']}" if "error" in row else f"线上={row['live_codes']} 审核中={row['reviewing']}"
        print(f"  {store:8s} {tag}")
    if args.json:
        _json_out(result)
    return 0 if result["ok"] else 2


def cmd_doctor(args) -> int:
    """L3 真实凭证可用性诊断：逐店调用只读 query_status（零发布风险）。

    状态九态（docs/ROUND2_AUDIT.md §四）：verified 认证通过 / auth_failed 认证失败 /
    permission_denied 权限不足 / app_not_found 应用未关联 / network_error 暂时无法验证 /
    not_ready 凭证未配置 / not_supported 暂不支持自动验证 / failed 其他失败。
    """
    import json as _json
    app = get_app(args.app)
    pkg = app["package"]
    try:
        creds = load_credentials(str(CREDENTIALS_PATH))
    except Exception as e:  # noqa: BLE001
        print(f"❌ 凭证未配置（先跑 family sync-credentials）：{e}")
        return 1
    stores = SIX_STORES + (["apple"] if creds.get("apple") else [])   # FB-008：七店诊断
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def diagnose(store: str):
        try:
            adapter = get_adapter(store, creds)
            problems = adapter.check()
            if problems:
                return store, {"status": "not_supported", "detail": "；".join(problems)}
            st = adapter.query_status(pkg)   # 只读：认证+权限+应用关联一次验证
            return store, {"status": "verified", "detail": f"线上={st.live_version_codes or '-'} 审核中={st.reviewing_version_names or '-'}"}
        except Exception as e:  # noqa: BLE001 - 诊断要容错并归类
            msg = str(e)
            low = msg.lower()
            if any(k in low for k in ("401", "token", "unauthorized", "签名", "认证", "secret")):
                status = "auth_failed"
            elif any(k in low for k in ("403", "forbidden", "权限", "permission")):
                status = "permission_denied"
            elif any(k in msg for k in ("没有", "未找到", "不存在")) and any(k in low for k in ("apps", "app", "pkg")):
                status = "app_not_found"
            elif any(k in low for k in ("网络", "timeout", "connection", "超时")):
                status = "network_error"
            else:
                status = "failed"
            return store, {"status": status, "detail": msg[:160]}

    results = {}
    with ThreadPoolExecutor(max_workers=7) as ex:
        futs = [ex.submit(diagnose, s) for s in stores]
        for fut in as_completed(futs):
            store, row = fut.result()
            results[store] = row

    LABEL = {"verified": "✅ 认证通过", "auth_failed": "❌ 认证失败", "permission_denied": "⚠️ 权限不足",
             "app_not_found": "⚠️ 应用未关联", "network_error": "🌐 暂时无法验证", "failed": "❌ 失败",
             "not_supported": "⚪ 暂不支持自动验证", "not_ready": "⚪ 凭证未配置"}
    print(f"【{app['name']}】{pkg} 凭证诊断（只读验证，零发布风险）：")
    ok = 0
    for store in stores:
        row = results[store]
        label = LABEL.get(row["status"], row["status"])
        print(f"  {store:8s} {label}  {row['detail']}")
        ok += row["status"] == "verified"
    print(f"\n结论：{ok}/{len(stores)} 认证通过。格式符合≠凭证可用——本命令才是真实可用性验证。")
    if args.json:
        print(_json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if ok == len(SIX_STORES) else 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="family", description="家族适配层：凭证桥接/产物扫描/版本守卫")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sync-credentials", help=".env → config/credentials.json")
    s.set_defaults(func=cmd_sync_credentials)

    s = sub.add_parser("status", help="聚合六店线上/审核中版本")
    s.add_argument("--app", default="demoapp")
    s.add_argument("--stores", nargs="*", default=None)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("scan", help="扫描 dist 产物目录")
    s.add_argument("--dist", required=True)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_scan)

    s = sub.add_parser("guard", help="versionCode 全渠道守卫（提审前必过）")
    s.add_argument("--apk", required=True)
    s.add_argument("--app", default="demoapp")
    s.add_argument("--stores", nargs="*", default=None)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_guard)

    s = sub.add_parser("doctor", help="L3 凭证真实可用性诊断（六店只读验证，零发布风险）")
    s.add_argument("--app", default="demoapp")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_doctor)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Exception as e:  # noqa: BLE001
        print(f"❌ {type(e).__name__}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
