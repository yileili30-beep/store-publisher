# -*- coding: utf-8 -*-
"""家族命令入口：sync-credentials / status / scan / guard。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict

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
    result = run_guard(creds, app["package"], code, args.stores,
                       allow_unverified=getattr(args, "allow_unverified", False))
    print(result["message"])
    for store, row in sorted(result["rows"].items()):
        tag = f"⚠️ {row['error']}" if "error" in row else f"线上={row['live_codes']} 审核中={row['reviewing']}"
        print(f"  {store:8s} {tag}")
    if args.json:
        _json_out(result)
    return 0 if result["ok"] else 2


def doctor_results(app_key: str, creds: Dict) -> Dict:
    """doctor 核心（供 CLI 与看板 /api/doctor 共用）：只读 query_status 九态归类。"""
    app = get_app(app_key)
    pkg = app["package"]
    stores = SIX_STORES + (["apple"] if creds.get("apple") else [])
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def diagnose(store: str):
        try:
            adapter = get_adapter(store, creds)
            problems = adapter.check()
            if problems:
                return store, {"status": "not_supported", "detail": "；".join(problems)}
            st = adapter.query_status(pkg)
            return store, {"status": "verified", "detail": f"线上={st.live_version_codes or '-'} 审核中={st.reviewing_version_names or '-'}"}
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            low = msg.lower()
            if any(k in low for k in ("401", "token", "unauthorized", "签名", "认证", "secret")):
                status = "auth_failed"
            elif any(k in low for k in ("403", "forbidden", "权限", "permission")):
                status = "permission_denied"
            elif any(k in msg for k in ("处理中", "请勿重复", "限流")) or any(k in low for k in ("busy", "rate limit", "frequent")):
                status = "store_busy"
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
    verified = sum(1 for r in results.values() if r["status"] == "verified")
    return {"app": pkg, "verified": verified, "total": len(stores),
            "all_passed": verified == len(stores), "results": results}


DOCTOR_HISTORY_PATH = Path(__file__).resolve().parent.parent / "config" / "doctor-history.jsonl"


def doctor_and_record(app_key: str, creds: Dict, source: str = "cli") -> Dict:
    """doctor 诊断 + 结果落盘 config/doctor-history.jsonl（域2：诊断记录可追溯）。

    CLI 与看板 /api/family/doctor 共用；落盘失败不阻塞诊断。
    """
    from datetime import datetime
    result = doctor_results(app_key, creds)
    row = {"time": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "app": app_key,
           "source": source, "verified": result.get("verified"),
           "total": result.get("total"), "all_passed": result.get("all_passed"),
           "summary": {st: r.get("status") for st, r in (result.get("results") or {}).items()}}
    try:
        DOCTOR_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(DOCTOR_HISTORY_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return result


def doctor_history(limit: int = 50) -> list:
    """读诊断历史（新→旧）。"""
    if not DOCTOR_HISTORY_PATH.is_file():
        return []
    rows = []
    for line in DOCTOR_HISTORY_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows[::-1][:limit]


def cmd_doctor(args) -> int:
    import json as _json
    try:
        creds = load_credentials(str(CREDENTIALS_PATH))
    except Exception as e:  # noqa: BLE001
        print(f"❌ 凭证未配置（先跑 family sync-credentials）：{e}")
        return 1
    result = doctor_and_record(args.app, creds, source="cli")
    ok, total = result["verified"], result["total"]
    if args.json:
        print(_json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["all_passed"] else 2
    LABEL = {"verified": "✅ 认证通过", "auth_failed": "❌ 认证失败", "permission_denied": "⚠️ 权限不足",
             "app_not_found": "⚠️ 应用未关联", "network_error": "🌐 暂时无法验证", "failed": "❌ 失败",
             "store_busy": "⏳ 商店限流/处理中（稍后重试）", "not_supported": "⚪ 暂不支持自动验证", "not_ready": "⚪ 凭证未配置"}
    app = get_app(args.app)
    print(f"【{app['name']}】{result['app']} 凭证诊断（只读验证，零发布风险）：")
    for store, row in result["results"].items():
        print(f"  {store:8s} {LABEL.get(row['status'], row['status'])}  {row['detail']}")
    print(f"\n结论：{ok}/{total} 认证通过。格式符合≠凭证可用——本命令才是真实可用性验证。")
    return 0 if result["all_passed"] else 2


def cmd_migrate(args) -> int:
    """Phase 1：旧 catalog+apps.py → registry.json 迁移（dry-run 默认，--apply 才写盘）。"""
    import json as _json
    from .migration import migrate
    result = migrate(dry_run=not args.apply)
    if args.json:
        print(_json.dumps(result, ensure_ascii=False, indent=2))
    else:
        mode = "DRY-RUN（未写盘，--apply 才写入）" if result["dry_run"] else "已写入"
        print(f"迁移预览（{mode}）：")
        print(f"  products={result['products']} platform_apps={result['platform_apps']} "
              f"store_apps={result['store_apps']} credential_accounts={result['credential_accounts']}")
        for line in result["store_app 详情"]:
            print(f"  - {line}")
        if result.get("backup"):
            print(f"  备份: {result['backup']}")
    return 0


def cmd_artifacts(args) -> int:
    """Phase 3a：构建产物扫描/持久化/映射建议（ART-001~005）。"""
    import json as _json
    from pathlib import Path as _P
    from .apps import get_app
    from .artifacts import (scan_to_artifacts, load_artifacts, save_artifacts,
                            ARTIFACTS_PATH, mapping_suggestions)
    app = get_app(args.app)
    pa_id = f"{app['product_id'] if 'product_id' in app else args.app}-android"
    if args.action == "scan":
        if not args.dist:
            print("❌ scan 需要 --dist <产物目录>"); return 1
        items = scan_to_artifacts(args.dist, args.app, pa_id)
        sug = mapping_suggestions(items)
        if not args.apply:
            print(f"DRY-RUN（未写盘，--apply 持久化到 {ARTIFACTS_PATH}）：")
        else:
            save_artifacts(items)
            print(f"✅ 已写入 {ARTIFACTS_PATH}")
        for a in items:
            s = sug[a.artifact_id]
            print(f"  {s['file']:46s} v{a.version}({a.build_number}) {a.abi:9s} → {s['store_id']} {s['note']}")
        unmatched = sum(1 for v in sug.values() if v['store_id'] == '(unmatched)')
        if unmatched: print(f"  ⚠️ {unmatched} 个产物渠道未识别（文件名需含 -huawei/-yyb 等标识）")
        return 0
    items = load_artifacts(ARTIFACTS_PATH)
    if args.json:
        print(_json.dumps([a.__dict__ if hasattr(a, '__dict__') else a for a in items] if items and not hasattr(items[0], 'to_dict') else [vars(a) for a in items], ensure_ascii=False, indent=2, default=str))
        return 0
    sug = mapping_suggestions(items)
    print(f"构建产物（{ARTIFACTS_PATH}，{len(items)} 条）：")
    for a in items:
        s = sug[a.artifact_id]
        print(f"  {s['file']:46s} {a.version}({a.build_number}) {a.abi:9s} → {s['store_id']}")
    return 0


def cmd_builds(args) -> int:
    """iOS ASC 已上传构建列表（只读；需 Apple 凭证；ART-006）。"""
    import json as _json
    app = get_app(args.app)
    try:
        creds = load_credentials(str(CREDENTIALS_PATH))
        ad = get_adapter("apple", creds)
    except Exception as e:  # noqa: BLE001
        print(f"❌ {e}"); return 1
    builds = ad.list_builds(app["package"])
    rows = builds[: args.limit] if isinstance(builds, list) else builds
    if args.json:
        print(_json.dumps(rows if isinstance(rows, list) else [dict(r) for r in rows], ensure_ascii=False, indent=2, default=str))
        return 0
    print(f"【{app['name']}】ASC 构建（最近 {len(rows)} 条）：")
    for b in rows:
        if isinstance(b, dict):
            print(f"  {b.get('version_name','?')}({b.get('build_number','?')}) 状态={b.get('processing_state','?')} build_id={b.get('build_id','?')[:12]}… 上传={b.get('uploaded_date','?')[:10]}")
        else:
            print("  -", b)
    return 0


def cmd_release(args) -> int:
    """最小真实发布闭环：create 建任务 / submit 受控提审 / status 三证链回查 / list 任务列表。"""
    import json as _json
    from .model import load_registry
    from .artifacts import load_artifacts
    from .release import (ReleaseError, app_key_for_task, create_task, discard_task,
                          list_tasks, pick_store_artifacts, query_task_status,
                          submit_task)
    try:
        reg = load_registry()
    except FileNotFoundError as e:
        print(f"❌ {e}")
        return 1
    if args.action == "discard":
        if not args.task:
            print("❌ discard 需要 --task")
            return 1
        try:
            out = discard_task(reg, args.task)
        except ReleaseError as e:
            print(f"❌ {e}")
            return 1
        print(f"✅ 任务已废弃：{out['task_id']}"
              f"（移除子项 {out['removed_items']}、事件 {out['removed_events']}）")
        return 0
    if args.action == "list":
        rows = list_tasks(reg)
        if args.json:
            print(_json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        if not rows:
            print("（无发布任务）")
            return 0
        for r in rows:
            print(f"{r['task_id']}  [{r['status']}]  {r['name']}  {r['created_at']}")
            for it in r["items"]:
                print(f"    └ {it['store']}: {it['status']}"
                      + (f"（远端 {it['remote']}）" if it['remote'] else ""))
        return 0
    # App 身份：create 必须显式 --app；submit/status 缺省从任务推导（防传错 app 拿错台账对账）
    app_key = args.app
    if not app_key:
        if args.action == "create":
            print("❌ create 需要 --app 指定应用")
            return 1
        if not args.task:
            print(f"❌ {args.action} 需要 --task（或 --app 显式指定应用）")
            return 1
        try:
            app_key = app_key_for_task(reg, args.task)
        except ReleaseError as e:
            print(f"❌ {e}")
            return 1
    app = get_app(app_key)
    try:
        creds = load_credentials(str(CREDENTIALS_PATH))
    except Exception as e:  # noqa: BLE001
        print(f"❌ 凭证未配置（先跑 family sync-credentials）：{e}")
        return 1

    if args.action == "create":
        from .artifacts import ARTIFACTS_PATH, harmony_package_of
        # 安卓包名 + 鸿蒙包名（HAP/.app 的 package_identifier 是 <pkg>.huawei）
        arts_all = [a for a in load_artifacts(ARTIFACTS_PATH)
                    if a.package_identifier in {app["package"], harmony_package_of(app)}]
        try:
            store_arts = pick_store_artifacts(arts_all, list(args.store), args.artifact_id)
        except ReleaseError as e:
            print(f"❌ {e}")
            return 1
        task, items, recons = create_task(reg, app_key, app, store_arts,
                                          app.get("repo", ""), allow_no_ledger=args.no_ledger)
        print(f"✅ 任务已创建：{task.task_id}（{len(items)} 个市场）")
        for (store, art), recon in zip(store_arts, recons):
            print(f"  {store:8s} 产物 {art.artifact_id}（{recon['reason']}）")
        print(f"  下一步：family release submit --task {task.task_id} --notes \"更新说明\"（先 --dry-run 验证）")
        return 0
    if args.action == "submit":
        out = submit_task(reg, args.task, creds, app, dry_run=args.dry_run,
                          allow_unverified=args.allow_unverified,
                          allow_no_ledger=args.no_ledger, notes=args.notes or "")
        tag = "DRY-RUN " if out["dry_run"] else ""
        for r in out["results"]:
            print(f"{tag}{'✅' if r.get('ok') else '❌'} [{r['store']}] {r['message']}"
                  + (f"（单号 {r['remote_reference']}）" if r.get("remote_reference") else ""))
            print(f"  守卫：{r['guard']}")
            if r.get("ledger_writeback"):
                print(f"  台账回写：store_status=已提审（{r['ledger_writeback']}）")
        if out["skipped_submitted"]:
            print(f"  ⏭ 已提交跳过（防重复）：{', '.join(out['skipped_submitted'])}")
        if not out["dry_run"]:
            print(f"  任务状态：{out['task_status']}")
        return 0 if out["ok"] else 2
    if args.action == "status":
        out = query_task_status(reg, args.task, creds, repo=app.get("repo", ""))
        if args.json:
            print(_json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        print(f"任务 {out['task_id']}：父状态={out['task_status']}")
        for row in out["stores"]:
            print(f"  [{row['store']}] {row['item_status']}｜审核 {row['raw_state']}"
                  f"（归一化 {row['normalized']}）{('——' + row['reason']) if row['reason'] else ''}")
            ev = row["evidence"]
            print(f"    三证链：①单号 {ev['1_submit_ref'][:56]}")
            print(f"            ②审核 {ev['2_review_state']}")
            print(f"            ③上架 {ev['3_code_live']}")
            if not row["event_recorded"]:
                print("    （今日同状态已记录，ReviewEvent 未重复落盘）")
        return 0
    return 0  # 不可达：action 已由 argparse choices 限定


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="family", description="家族适配层：凭证桥接/产物扫描/版本守卫")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sync-credentials", help=".env → config/credentials.json")
    s.set_defaults(func=cmd_sync_credentials)

    s = sub.add_parser("status", help="聚合六店线上/审核中版本")
    s.add_argument("--app", default="demo-app")
    s.add_argument("--stores", nargs="*", default=None)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("scan", help="扫描 dist 产物目录")
    s.add_argument("--dist", required=True)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_scan)

    s = sub.add_parser("guard", help="versionCode 全渠道守卫（提审前必过；查询失败的店按不通过处理）")
    s.add_argument("--apk", required=True)
    s.add_argument("--app", default="demo-app")
    s.add_argument("--stores", nargs="*", default=None)
    s.add_argument("--allow-unverified", action="store_true",
                   help="人工豁免：查询失败的店不参与比对（输出留痕，慎用）")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_guard)

    s = sub.add_parser("doctor", help="L3 凭证真实可用性诊断（六店只读验证，零发布风险）")
    s.add_argument("--app", default="demo-app")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_doctor)

    ap = sub.add_parser("artifacts", help="构建产物扫描/列表/映射建议（Phase 3a）")
    ap.add_argument("action", choices=["scan", "list"], help="scan=扫描目录并持久化（dry-run 默认）；list=列产物与映射建议")
    ap.add_argument("--dist", default=None, help="产物目录（scan 必填）")
    ap.add_argument("--apply", action="store_true", help="scan 时实际写入 artifacts.json（默认预览）")
    ap.add_argument("--app", default="demo-app")
    ap.add_argument("--json", action="store_true")
    ap.set_defaults(func=cmd_artifacts)

    b = sub.add_parser("builds", help="iOS ASC 已上传构建列表（只读，需 Apple 凭证）")
    b.add_argument("--app", default="demo-app")
    b.add_argument("--limit", type=int, default=10)
    b.add_argument("--json", action="store_true")
    b.set_defaults(func=cmd_builds)

    s = sub.add_parser("migrate-catalog", help="Phase 1：catalog.json+注册表 → registry.json（默认 dry-run）")
    s.add_argument("--apply", action="store_true", help="实际写入 registry.json（默认仅预览）")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_migrate)

    r = sub.add_parser("release", help="发布闭环：create/submit/status/list（单店或多店，守卫只查所选市场）")
    r.add_argument("action", choices=["create", "submit", "status", "list", "discard"])
    r.add_argument("--task", default="", help="任务 ID（submit/status 必填）")
    r.add_argument("--app", default=None,
                   help="family 注册表 key；create 必填，submit/status 缺省从任务推导")
    r.add_argument("--store", nargs="+", default=["honor"],
                   help="目标市场，可多选：--store honor 或 --store honor xiaomi vivo")
    r.add_argument("--artifact-id", default="", help="指定产物（缺省自动选该店渠道最新包）")
    r.add_argument("--notes", default="", help="更新说明（submit 时传）")
    r.add_argument("--dry-run", action="store_true", help="submit 仅验证，零落盘零提交")
    r.add_argument("--allow-unverified", action="store_true", help="guard 人工豁免（查询失败的店不参与比对，留痕）")
    r.add_argument("--no-ledger", action="store_true", help="台账缺失/无行时人工豁免（sha256 不一致不可豁免）")
    r.add_argument("--json", action="store_true")
    r.set_defaults(func=cmd_release)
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
