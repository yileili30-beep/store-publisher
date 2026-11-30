# -*- coding: utf-8 -*-
"""最小真实发布闭环（2026-11-26 拍板：荣耀首发 / 受控真实提审）。

业务链路（每步落盘，三证链可回查）：
  create  选产物建任务：artifact 登记核验（sha256 对账 build-log）+ 落 ReleaseTask/Item/PublishEvent(precheck)
  submit  受控提审：重复提交硬阻断 → sha256 复核 → guard 强制前置（fail-closed）
          → 适配器 publish → PublishEvent(submit) → 台账回写 store_status=已提审
  status  状态回查：query_status → ReviewEvent 落盘（去重）→ 三证链判定（单号/审核态/线上 code 翻转）

设计约束：
- 父任务状态 = derive_task_status(子任务) 纯函数（D-1 拍板：单一出处，禁止各处私算）
- 台账（各仓 build-log.jsonl）是「包」的账；registry 是「次」的账；桥 = sha256 + store_status 回写
- 真实凭证零落盘；事件/结果只记商店返回文本与单号
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app_store.models import AuditState, Release
from app_store.registry import get_adapter

from .guard import guard as run_guard
from .model import (
    Artifact, PublishEvent, ReleaseItem, ReleaseTask, Registry, ReviewEvent,
    load_registry, save_registry,
)

# ---- 状态口径（D-1：父=子的纯函数） ----

ITEM_OK = {"submitted", "published"}          # 子任务成功终态（提审受理/已上架）
ITEM_BAD = {"submit_failed", "failed", "cancelled"}
ITEM_OPEN = {"ready", "running"}

# AuditState → ReviewEvent 归一化状态（原始状态另存 raw_state，双保留）
STATE_NORMALIZE = {
    AuditState.DRAFT.value: "not_submitted",
    AuditState.SUBMITTED.value: "processing",
    AuditState.REVIEWING.value: "in_review",
    AuditState.PENDING.value: "approved",
    AuditState.REJECTED.value: "rejected",
    AuditState.PUBLISHED.value: "published",
    AuditState.UNKNOWN.value: "unknown",
}


def derive_task_status(items: List[ReleaseItem]) -> str:
    """父任务状态推导（D-1 唯一实现处）：任何时刻可从头重算，禁止独立赋值。"""
    if not items:
        return "draft"
    states = [i.status for i in items]
    if all(s == "ready" for s in states):
        return "ready"
    if any(s in ITEM_OPEN for s in states):
        # 已有子任务出结果、还有没跑完的 → running
        return "running"
    ok = sum(1 for s in states if s in ITEM_OK)
    bad = sum(1 for s in states if s in ITEM_BAD)
    if ok and bad:
        return "partially_succeeded"
    if ok:
        return "succeeded"
    return "failed"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class ReleaseError(ValueError):
    pass


# ---- 台账（build-log.jsonl）对账与回写 ----

def _ledger_path(repo: str) -> Path:
    return Path(os.path.expanduser(repo)) / "build-log.jsonl"


def _ledger_rows(repo: str) -> List[Dict]:
    p = _ledger_path(repo)
    if not p.is_file():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def _match_ledger_row(rows: List[Dict], art: Artifact) -> Optional[Dict]:
    """按 渠道+版本+code 匹配台账行；多行（重打包）优先产物文件名一致，其次最新时间。"""
    expect_platform = ("harmony" if art.artifact_type == "hap"
                       else "ios" if art.artifact_type == "asc_build" else "android")
    cands = [r for r in rows
             if r.get("platform") == expect_platform
             and r.get("channel") == art.channel
             and r.get("version") == art.version
             and str(r.get("code")) == str(art.build_number)]
    if not cands:
        return None
    fname = Path(art.file_path).name
    named = [r for r in cands if Path(r.get("artifact", "")).name == fname]
    pick = named or cands
    return sorted(pick, key=lambda r: r.get("time", ""))[-1]


def reconcile_artifact(art: Artifact, repo: str, allow_no_ledger: bool = False) -> Dict[str, Any]:
    """产物可信度对账：文件存在 → sha256 计算 → 台账行比对。

    硬阻断（不可豁免）：文件不存在 / 台账 sha256 与文件不一致（包被换过）。
    可豁免（--no-ledger，事件留痕）：台账文件缺失 / 台账无匹配行。
    asc_build（TestFlight 远端产物）无本地文件：验 remote_build_id 非空即过（2026-11-30 P2）。
    """
    if art.artifact_type == "asc_build":
        if not art.remote_build_id:
            return {"ok": False, "hard": True, "sha256": "",
                    "reason": "asc_build 缺 remote_build_id（远端构建引用丢失）"}
        return {"ok": True, "hard": False, "sha256": "",
                "reason": "远端 TestFlight 构建（免本地对账）"}
    if not art.file_path or not os.path.isfile(art.file_path):
        return {"ok": False, "hard": True, "sha256": "",
                "reason": f"产物文件不存在: {art.file_path}"}
    sha = _sha256(art.file_path)
    rows = _ledger_rows(repo)
    if not rows:
        ok = allow_no_ledger
        return {"ok": ok, "hard": not ok, "sha256": sha,
                "reason": f"台账缺失（{ _ledger_path(repo) }）" + ("，已豁免" if ok else "，--no-ledger 可豁免")}
    row = _match_ledger_row(rows, art)
    if row is None:
        ok = allow_no_ledger
        return {"ok": ok, "hard": not ok, "sha256": sha,
                "reason": f"台账无匹配行（{art.channel}/{art.version}+{art.build_number}）" + ("，已豁免" if ok else "，--no-ledger 可豁免")}
    if row.get("sha256") and row["sha256"] != sha:
        return {"ok": False, "hard": True, "sha256": sha, "ledger_row": row,
                "reason": f"sha256 不一致：文件 {sha[:12]}… ≠ 台账 {row['sha256'][:12]}…（包被替换过，禁止发布）"}
    return {"ok": True, "hard": False, "sha256": sha, "ledger_row": row, "reason": "台账对账通过"}


def writeback_store_status(repo: str, art: Artifact, status: str) -> str:
    """发布结果回写台账 store_status（幂等：已是目标值则跳过）。返回 updated/noop/no_ledger/no_row。

    platform 按产物类型分轨（2026-11-30 P3：android/harmony/ios 各记各的账）；
    asc_build（TestFlight 远端态）file_path 为空，用 remote_build_id 定位台账行。
    """
    p = _ledger_path(repo)
    if not p.is_file():
        return "no_ledger"
    expect_platform = ("harmony" if art.artifact_type == "hap"
                       else "ios" if art.artifact_type == "asc_build" else "android")
    lines = p.read_text(encoding="utf-8").splitlines()
    rows = []
    for line in lines:
        line_s = line.strip()
        rows.append(json.loads(line_s) if line_s else None)
    fname = (Path(art.file_path).name if art.file_path
             else f"testflight:{art.remote_build_id}")
    best_idx, best_time = -1, ""
    for i, r in enumerate(rows):
        if not r or r.get("platform") != expect_platform:
            continue
        if not (r.get("channel") == art.channel and r.get("version") == art.version
                and str(r.get("code")) == str(art.build_number)):
            continue
        if Path(r.get("artifact", "")).name == fname:
            best_idx = i
            break
        if r.get("time", "") >= best_time:
            best_idx, best_time = i, r.get("time", "")
    if best_idx < 0:
        return "no_row"
    if rows[best_idx].get("store_status") == status:
        return "noop"
    rows[best_idx]["store_status"] = status
    out = "\n".join(json.dumps(r, ensure_ascii=False) if r is not None else lines[i]
                    for i, r in enumerate(rows)) + "\n"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(out, encoding="utf-8")
    os.replace(tmp, p)
    return "updated"


# ---- 任务操作 ----

def _find_task(reg: Registry, task_id: str) -> Tuple[ReleaseTask, List[ReleaseItem]]:
    task = next((t for t in reg.release_tasks if t.task_id == task_id), None)
    if not task:
        raise ReleaseError(f"任务不存在: {task_id}")
    items = [i for i in reg.release_items if i.task_id == task_id]
    return task, items


def _artifact_from_reg(reg: Registry, artifact_id: str) -> Artifact:
    art = next((a for a in reg.artifacts if a.artifact_id == artifact_id), None)
    if not art:
        raise ReleaseError(f"registry 无产物: {artifact_id}（先 family artifacts scan --apply）")
    return art


def _event(reg: Registry, item_id: str, action: str, result: str) -> None:
    reg.publish_events.append(PublishEvent(
        publish_event_id=f"pe-{datetime.now().strftime('%Y%m%d%H%M%S%f')}-{action}",
        release_item_id=item_id, action=action, result=result[:300], occurred_at=_now()))


def pick_store_artifacts(arts_all: List[Artifact], stores: List[str],
                         artifact_id: str = "") -> List[Tuple[str, Artifact]]:
    """为每个目标市场挑选产物（CLI 与看板共用，单一出处）。

    缺省规则：渠道映射到该店的产物中取 build_number 最大者；
    artifact_id 显式指定时仅支持单市场。
    """
    from .artifacts import store_for_channel
    out: List[Tuple[str, Artifact]] = []
    for store in stores:
        if artifact_id:
            if len(stores) > 1:
                raise ReleaseError("artifact_id 仅支持单市场（多市场请按渠道自动匹配）")
            picked = [a for a in arts_all if a.artifact_id == artifact_id]
        else:
            cands = [a for a in arts_all if store_for_channel(a.channel or None) == store]
            cands.sort(key=lambda a: int(a.build_number or 0), reverse=True)
            picked = cands[:1]
        if not picked:
            raise ReleaseError(f"{store} 无可选产物——先 artifacts scan --dist <目录> --apply")
        out.append((store, picked[0]))
    return out



def _store_of(item: ReleaseItem, task: ReleaseTask) -> str:
    """从 store_app_id 还原市场 ID：前缀是 product_id（带连字符的市场如
    huawei-harmony 用 rsplit("-",1) 会截成 harmony——2026-11-30 鸿蒙接入修复）。"""
    prefix = task.product_id + "-"
    return item.store_app_id[len(prefix):] if item.store_app_id.startswith(prefix) \
        else item.store_app_id

def app_key_for_task(reg: Registry, task_id: str) -> str:
    """从任务推导所属 App（task.product_id 即 family app_key）。

    submit/status 的 --app 缺省值陷阱修复（2026-11-27）：传错 app 会拿错仓的台账对账，
    任务自身已记录 product_id，应以任务为准。
    """
    task, _ = _find_task(reg, task_id)
    return task.product_id


def discard_task(reg: Registry, task_id: str) -> Dict[str, Any]:
    """废弃任务（连带子项与事件一并移除）。已有提审成功子项的任务不可废弃（历史须留痕）。"""
    task, items = _find_task(reg, task_id)
    done = [i for i in items if i.status in ITEM_OK]
    if done:
        raise ReleaseError(
            f"任务含已提审子项（{', '.join(i.store_app_id for i in done)}），历史须留痕，不可废弃")
    item_ids = {i.release_item_id for i in items}
    n_events = sum(1 for e in reg.publish_events if e.release_item_id in item_ids)
    n_events += sum(1 for e in reg.review_events if e.release_item_id in item_ids)
    reg.release_tasks = [t for t in reg.release_tasks if t.task_id != task_id]
    reg.release_items = [i for i in reg.release_items if i.task_id != task_id]
    reg.publish_events = [e for e in reg.publish_events if e.release_item_id not in item_ids]
    reg.review_events = [e for e in reg.review_events if e.release_item_id not in item_ids]
    save_registry(reg)
    return {"task_id": task_id, "removed_items": len(items), "removed_events": n_events}


def create_task(reg: Registry, app_key: str, app: Dict,
                store_artifacts: List[Tuple[str, Artifact]], repo: str,
                allow_no_ledger: bool = False) -> Tuple[ReleaseTask, List[ReleaseItem], List[Dict]]:
    """建任务（单店或多店）：全部产物先对账（任一硬阻断则整体不落盘，原子创建）
    → Task + N Item + N Artifact upsert 入 registry → 每 Item 一条 PublishEvent(precheck)。

    store_artifacts: [(store_id, Artifact), ...]——每市场指定各自产物（PUB-002）。
    """
    if not store_artifacts:
        raise ReleaseError("至少选择一个市场")
    # 先全量核验，后落任何记录（原子性：一店核验不过=任务不成立）
    recons: List[Dict] = []
    for store, art in store_artifacts:
        store_app_id = f"{app_key}-{store}"
        if not any(s.store_app_id == store_app_id for s in reg.store_apps):
            raise ReleaseError(f"registry 无市场应用 {store_app_id}（先补 family/apps.py 并 migrate-catalog --apply）")
        recon = reconcile_artifact(art, repo, allow_no_ledger=allow_no_ledger)
        if not recon["ok"]:
            raise ReleaseError(f"产物核验未过（{store}）：{recon['reason']}")
        recons.append(recon)

    now = datetime.now().strftime("%Y%m%d%H%M%S")
    stores_label = "+".join(s for s, _ in store_artifacts)
    first_art = store_artifacts[0][1]
    task = ReleaseTask(
        task_id=f"rt-{app_key}-{stores_label}-{now}", product_id=app_key,
        task_name=f"{app['name']} {first_art.version}+{first_art.build_number} → {stores_label}",
        status="ready", created_at=_now(), created_by="family-cli")
    items: List[ReleaseItem] = []
    for (store, art), recon in zip(store_artifacts, recons):
        reg.artifacts = [a for a in reg.artifacts if a.artifact_id != art.artifact_id] + [art]
        item = ReleaseItem(
            release_item_id=f"ri-{app_key}-{store}-{now}", task_id=task.task_id,
            store_app_id=f"{app_key}-{store}", artifact_id=art.artifact_id,
            status="ready", started_at=_now())
        reg.release_items.append(item)
        items.append(item)
        _event(reg, item.release_item_id, "precheck",
               f"{recon['reason']}；sha256={recon['sha256'][:16]}…")
    reg.release_tasks.append(task)
    task.status = derive_task_status(items)
    save_registry(reg)
    return task, items, recons


def submit_task(reg: Registry, task_id: str, creds: Dict, app: Dict,
                dry_run: bool = False,
                allow_unverified: bool = False, allow_no_ledger: bool = False,
                notes: str = "") -> Dict[str, Any]:
    """受控提审（单店或多店）：已提交子任务跳过（仅重试失败/待提审项），
    各市场独立成败互不拖累；版本守卫只查本任务选择的市场（2026-11-26 拍板）。
    dry_run 纯验证零落盘。"""
    task, items = _find_task(reg, task_id)
    pending = [i for i in items if i.status in ITEM_OPEN | {"submit_failed"}]
    skipped = [i for i in items if i.status in ITEM_OK]
    if not pending:
        raise ReleaseError(
            f"重复提交拦截：全部子任务已提交（{', '.join(i.status for i in items)}），无待提审项")
    repo = app.get("repo", "")

    # 提交前复核：每产物 sha256 对账（防 create 后包被替换）
    for item in pending:
        art = _artifact_from_reg(reg, item.artifact_id)
        recon = reconcile_artifact(art, repo, allow_no_ledger=allow_no_ledger)
        if not recon["ok"]:
            raise ReleaseError(
                f"提交前复核未过（{_store_of(item, task)}）：{recon['reason']}")

    # 版本守卫强制前置（fail-closed）：按「包名×code」分组各查一次；
    # 每组只查该包涉及的市场（鸿蒙包名 ≠ 安卓包名，混查必失败——2026-11-30 鸿蒙接入修复）
    def _pkg_of(item) -> str:
        return _artifact_from_reg(reg, item.artifact_id).package_identifier

    combos = sorted({(_pkg_of(i), int(_artifact_from_reg(reg, i.artifact_id).build_number))
                     for i in pending})
    guards: Dict[tuple, Dict] = {}
    for pkg, code in combos:
        stores_for_pkg = sorted({_store_of(i, task) for i in pending
                                 if _pkg_of(i) == pkg})
        g = run_guard(creds, pkg, code,
                      stores=stores_for_pkg, allow_unverified=allow_unverified)
        if not g["ok"]:
            raise ReleaseError(
                f"版本守卫拦截（{pkg} code {code}，范围 {'/'.join(stores_for_pkg)}）：{g['message']}")
        guards[(pkg, code)] = g

    results: List[Dict[str, Any]] = []
    for item in pending:
        store = _store_of(item, task)
        art = _artifact_from_reg(reg, item.artifact_id)
        g = guards[(art.package_identifier, int(art.build_number))]
        row: Dict[str, Any] = {"store": store, "artifact_id": art.artifact_id,
                               "guard": g["message"], "skipped": False}
        try:
            adapter = get_adapter(store, creds)
            problems = adapter.check()
            if problems:
                raise ReleaseError(f"凭证校验未过：{'；'.join(problems)}")
            # asc_build（TestFlight 远端产物）：把所选构建引用传给苹果适配器
            # （建版本→关联构建→送审全在 apple.publish 内，薄壳只带引用——2026-11-30 P2）
            meta: Dict[str, Any] = {}
            if art.artifact_type == "asc_build":
                meta["apple_build"] = {"build_id": art.remote_build_id,
                                       "build_number": art.build_number,
                                       "version_name": art.version}
            release = Release(
                package_name=art.package_identifier, version_name=art.version,
                version_code=int(art.build_number), apk_path=art.file_path,
                release_notes=notes or task.task_name, metadata=meta)
            res = adapter.publish(release, dry_run=dry_run)
            row.update(ok=bool(res.ok), message=res.message,
                       remote_reference=res.remote_reference, state=res.state.value)
            if not dry_run:
                item.started_at = item.started_at or _now()
                item.completed_at = _now()
                item.remote_status = res.state.value
                item.status = "submitted" if res.ok else "submit_failed"
                _event(reg, item.release_item_id, "submit",
                       f"{'OK' if res.ok else 'FAIL'} {res.message} ref={res.remote_reference}")
                if g["unverified"]:
                    _event(reg, item.release_item_id, "precheck",
                           f"guard 人工豁免（查询失败未参与比对）: {','.join(g['unverified'])}")
                if res.ok:
                    wb = writeback_store_status(repo, art, "已提审")
                    _event(reg, item.release_item_id, "ledger_writeback",
                           f"store_status=已提审 ({wb})")
                    row["ledger_writeback"] = wb
        except ReleaseError as e:
            row.update(ok=False, message=str(e), remote_reference="", state="")
            if not dry_run:
                item.completed_at = _now()
                item.status = "submit_failed"
                _event(reg, item.release_item_id, "submit", f"FAIL {e}")
        results.append(row)
    if not dry_run:
        task.status = derive_task_status(items)
        save_registry(reg)
    return {"task_id": task_id, "dry_run": dry_run, "task_status": task.status,
            "results": results,
            "skipped_submitted": [_store_of(i, task) for i in skipped],
            "ok": all(r.get("ok") for r in results) and bool(results)}


def query_task_status(reg: Registry, task_id: str, creds: Dict, repo: str = "") -> Dict[str, Any]:
    """状态回查（逐子任务）：ReviewEvent 落盘（去重键=item+raw_state+日期）+ 三证链判定。

    repo 非空时，检测到「线上已含本次构建」回写台账 store_status=已上架（2026-11-30 P3）；
    上架判定分平台：安卓/鸿蒙比 versionCode（数字），iOS 比 version_name（Apple 无数字 code）。
    """
    task, items = _find_task(reg, task_id)
    today = datetime.now().strftime("%Y-%m-%d")
    rows: List[Dict[str, Any]] = []
    for item in items:
        store = _store_of(item, task)
        art = _artifact_from_reg(reg, item.artifact_id)
        adapter = get_adapter(store, creds)
        st = adapter.query_status(art.package_identifier)

        raw = st.state.value
        dup = any(e.release_item_id == item.release_item_id and e.raw_state == raw
                  and e.occurred_at.startswith(today) for e in reg.review_events)
        reason = st.audit_note or st.review_message or (
            "市场接口未提供" if st.state == AuditState.REJECTED else "")
        if not dup:
            reg.review_events.append(ReviewEvent(
                review_event_id=f"re-{datetime.now().strftime('%Y%m%d%H%M%S%f')}",
                release_item_id=item.release_item_id,
                status=STATE_NORMALIZE.get(raw, "unknown"), reason=reason,
                reason_source="api", raw_state=raw, occurred_at=_now()))

        ref = next((e.result for e in reg.publish_events
                    if e.release_item_id == item.release_item_id and e.action == "submit"), "")
        # 上架判定：iOS 比版本名（asc_build），其余比 versionCode
        if art.artifact_type == "asc_build":
            code_live = art.version in (st.live_version_names or [])
            live_disp = f"线上: {st.live_version_names or '-'}"
        else:
            code_live = int(art.build_number) in (st.live_version_codes or [])
            live_disp = f"线上: {st.live_version_codes or '-'}"
        if code_live and item.status != "published":
            item.status = "published"
            if repo:
                wb = writeback_store_status(repo, art, "已上架")
                _event(reg, item.release_item_id, "ledger_writeback",
                       f"store_status=已上架 ({wb})")
        item.remote_status = raw
        rows.append({
            "store": store, "item_status": item.status, "raw_state": raw,
            "normalized": STATE_NORMALIZE.get(raw, "unknown"),
            "reason": reason, "event_recorded": not dup,
            "evidence": {
                "1_submit_ref": ref or "(无提审记录)",
                "2_review_state": st.audit_note or raw,
                "3_code_live": f"{'✅ 线上已含' if code_live else '未上架'} "
                               f"{art.build_number}（{live_disp}）",
            },
        })
    task.status = derive_task_status(items)
    save_registry(reg)
    return {"task_id": task_id, "task_status": task.status, "stores": rows}


def list_tasks(reg: Registry) -> List[Dict[str, Any]]:
    out = []
    for t in reg.release_tasks:
        items = [i for i in reg.release_items if i.task_id == t.task_id]
        out.append({
            "task_id": t.task_id, "name": t.task_name,
            "status": derive_task_status(items),  # 展示层也走派生函数（D-1）
            "created_at": t.created_at,
            "items": [{"id": i.release_item_id, "store": _store_of(i, t),
                       "status": i.status, "remote": i.remote_status} for i in items],
        })
    return out


def release_history(reg: Registry, product_id: str = "") -> List[Dict[str, Any]]:
    """发布记录（域6 发布可追溯）：任务+子项+事件流水（提审动作/审核状态变迁），按创建时间倒序。

    纯读零落盘：只翻 registry 三本账（release_tasks/release_items/publish_events+review_events），
    不实时查询商店——实时三证链走 query_task_status。
    """
    out: List[Dict[str, Any]] = []
    for t in sorted(reg.release_tasks, key=lambda x: x.created_at, reverse=True):
        if product_id and t.product_id != product_id:
            continue
        items = [i for i in reg.release_items if i.task_id == t.task_id]
        rows = []
        for i in items:
            pub = [{"action": e.action, "result": e.result, "time": e.occurred_at}
                   for e in reg.publish_events if e.release_item_id == i.release_item_id]
            rev = [{"status": e.status, "reason": e.reason, "raw": e.raw_state,
                    "time": e.occurred_at}
                   for e in reg.review_events if e.release_item_id == i.release_item_id]
            rows.append({"store": _store_of(i, t),
                         "status": i.status, "remote": i.remote_status,
                         "publish_events": pub, "review_events": rev})
        out.append({"task_id": t.task_id, "name": t.task_name, "app": t.product_id,
                    "status": derive_task_status(items),  # D-1 派生，与列表页一致
                    "created_at": t.created_at, "items": rows})
    return out
