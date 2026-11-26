# PRODUCT_CAPABILITY_MAP · store-publisher 产品功能全景盘点（只读审计）

**日期：** 2026-11-26
**审计基线：** HEAD `ab8de8c` + 未提交 WIP 3 文件（web.py / family/cli.py / credential-collector.html，原样保留）+ 未跟踪 docs/STORE_PUBLISHER_RESCUE_PLAN.md。
**取证方式：** 全部结论以当前仓库源码/配置/测试实测为准，不照抄历史报告；`pytest tests/ -q` 实测 32 passed。无证据处标「待验证」。
**状态口径（七级）：** 未设计 → 已设计未实施 → 已实现未集成 → 已集成未完整验证 → 已模块验收 → 已端到端验收 → 已真实市场实弹验证。

---

## 1. 产品功能全景图

```mermaid
flowchart TB
    subgraph P["store-publisher 产品八大功能域"]
        D1[①应用与市场管理]
        D2[②凭证与账号管理]
        D3[③构建产物管理]
        D4[④发布任务管理]
        D5[⑤发布前检查与执行]
        D6[⑥发布结果与台账]
        D7[⑦审核与拒绝原因]
        D8[⑧看板与自动化]
    end
    D2 --> D1 & D5 & D7
    D1 --> D4
    D3 --> D4
    D4 --> D5 --> D6 --> D7
    D8 -.承载.-> D1 & D4 & D6 & D7
```

一句话现状：**「查询与诊断」半边已实弹可用；「发布与结果」半边机制齐备但家族业务从未跑过一发（连 dry-run 历史都没有——config/ 下无 tasks_history.json）；「登记层」（registry/artifacts）建成未接入。**

## 2. 八大功能域清单与总状态

| # | 功能域 | 总状态 | 一句话 |
|---|---|---|---|
| ① | 应用与市场管理 | **已真实实弹（旧体系）/ 已实现未集成（新体系）** | catalog.json 单包模型在驱动一切；registry 九实体无人消费 |
| ② | 凭证与账号管理 | **已真实实弹（凭证链）/ 部分 WIP 带缺陷** | 七店凭证→doctor 全绿实弹；collector 在线诊断未提交且有 bug；看板登录未启用 |
| ③ | 构建产物管理 | **已模块验收（扫描）/ 已实现未集成（台账）** | APK 内部解析实弹过；artifacts.json 无消费方；ASC 构建列表实弹 |
| ④ | 发布任务管理 | **已集成未完整验证（旧体系）/ 已设计未实施（新体系）** | web 多店并行任务机制完整，但家族零执行记录；ReleaseTask/Item 零驱动 |
| ⑤ | 发布前检查与执行 | **已模块验收（各项分散）** | 包名一致性/并发拦截/权限/dry-run 都在；guard 未进发布入口 |
| ⑥ | 发布结果与台账 | **已集成未完整验证（历史）/ 未实施（台账回写）** | tasks_history 机制在、数据空；build-log.jsonl 回写零实现 |
| ⑦ | 审核与拒绝原因 | **已真实实弹（状态查询）/ 已设计未实施（事件流）** | 八店 query_status 实弹；ReviewEvent 零写入方；拒绝原因各店能力参差 |
| ⑧ | 看板与自动化 | **已真实实弹（看板）/ 已设计未实施（MCP/Skill）** | 看板在跑（127.0.0.1:8090）；定时上架/飞书/分享图机制在但未配置未用；MCP 零代码 |

## 3. 各功能域详档

### ① 应用与市场管理

**A. 功能目标**：一个产品（示例应用）× 两个平台（Android/iOS）× 七个市场应用的登记、关联与展示；用户能新增应用、维护包名与各店 App ID。

**B. 组成模块**

| 层 | 组成 |
|---|---|
| 数据 | apps/catalog.json（旧·被消费·gitignored）/ config/registry.json（新·九实体·gitignored）/ family/apps.py FAMILY_APPS（家族公开标识硬编码） |
| 模块 | app_store/catalog.py（AppCatalog，237 行）/ family/model.py（Product/PlatformApp/StoreApp）/ family/migration.py |
| CLI | `appstore apps`、`family migrate-catalog` |
| Web | GET /api/apps、POST /api/apps/update、GET /api/app/icon |
| 测试 | tests/test_models.py、test_migration.py（含在 32 passed 内） |

**C. 实际业务流程（当前真实）**：人工编辑 catalog.json（或看板 /api/apps/update 写回）→ web/CLI 读 catalog 渲染应用卡片 → 发布时 catalog.to_release() 并入 Release。registry.json 由 `family migrate-catalog --apply` 一次性生成后**静止**（config/registry.json 实测：artifacts/tasks/items/events 全 0）。

**D. 状态**：旧体系=已真实实弹（看板在跑、11-24 六店 status 实弹走 catalog 包名）；新体系=已实现未集成。
**E. 证据**：catalog.py:1-10（"catalog.json 是唯一数据源"自述）；grep load_registry 仅 migration/tests；apps.py:11-29 仅 demoapp 一条。

### ② 凭证与账号管理

**A. 功能目标**：七店凭证的获取引导、格式校验、安全存储、真实可用性诊断；看板操作账号与权限（owner/publisher/viewer）。

**B. 组成模块**

| 层 | 组成 |
|---|---|
| 数据 | ~/.store-publisher/.env（仓外 600）→ config/credentials.json（gitignored）/ config/board.json（**不存在**，仅 example）/ config/login_log.jsonl |
| 模块 | family/env_bridge.py（.env→credentials.json 桥）/ app_store/config.py load_credentials / board_config.py（角色权限）/ tools/credential-collector.html |
| CLI | `family sync-credentials`、`family doctor` |
| Web | GET /collector、GET /api/doctor（**未提交 WIP**）、/api/login /api/users*、GET /api/validate |
| 测试 | tests/test_env_bridge.py |

**C. 实际业务流程**：collector 页面引导填凭证 → 导出 .env → `family sync-credentials` 生成 credentials.json → `family doctor` 七店并行只读 query_status 归九态（cli.py:79-142）→ 看板粘贴框或（WIP）在线按钮可视化。

**D. 状态**：凭证链=已真实实弹（doctor 七店 7/7，Apple JWT 实弹）；collector 在线诊断=已实现未集成且**带实锤 bug**（collector 传包名、web.py:1518 当 app_key 查表必 KeyError）；看板账号体系=已实现未启用（board.json 缺失→登录关闭，board_config.py:25 注释「users 非空=开启登录」）。
**E. 证据**：RESCUE_PLAN §1.3（bug 证据链）；doctor 实弹见方案 §九；login_log.jsonl 存在但 board.json 不存在（ls config/ 实测）。

### ③ 构建产物管理

**A. 功能目标**：Android APK 扫描解析（包名/版本/ABI/渠道）、多产物台账、产物↔市场映射；iOS 侧列出 ASC 已上传构建供选择。

**B. 组成模块**

| 层 | 组成 |
|---|---|
| 数据 | config/artifacts.json（6 条实数据·gitignored）/ builds/apk/（web 上传落盘区）/ catalog.json apk_build 字段 |
| 模块 | family/dist_scan.py（androguard+ABI lib/ 遍历）/ family/artifacts.py / app_store/apk_meta.py（256 行，APK+AAB 解析）/ apple.py list_builds |
| CLI | `family scan`、`family artifacts scan/list`、`family builds` |
| Web | POST /api/build/upload（multipart 落盘 builds/）、GET /api/apple/builds、GET /api/apk/meta、GET /api/files |
| 测试 | tests/test_artifacts.py |

**C. 实际业务流程（两条并存）**：新链=`family artifacts scan --dist <dir> --apply` → 渠道从文件名解析（artifacts.py:32-38，未匹配不猜）→ 写 artifacts.json → **止步**（无下游）。旧链=看板上传 APK → builds/ 落盘 → 路径填进发布表单/写回 catalog apk_build → 发布消费。

**D. 状态**：APK 解析扫描=已真实实弹（11-24 六包）；artifacts.json=已实现未集成；渠道识别=已模块验收但仅文件名级（PHASE3B_AUDIT 核查 1；sha256/内部渠道字段 grep 零命中）；ASC 构建列表=已真实实弹（family builds 返回 1.9.1(5) 等）；web 上传=已集成未完整验证（机制在，家族未用过——builds/apk/ 内仅 1 个 11-26 测试包）。
**E. 证据**：artifacts.py 全文（无 sha256）；PHASE3B_AUDIT 核查 1-2；config/artifacts.json 实测 6 条。

### ④ 发布任务管理

**A. 功能目标**：创建一个发布任务（选应用/市场/产物/更新说明）→ 多市场并行执行、独立成败 → 任务全程可视、可停止、可追溯。

**B. 组成模块**

| 层 | 组成 |
|---|---|
| 数据 | _TASKS（内存，web.py:399）/ config/tasks_history.json（**不存在=从未有任务跑完落盘**）/ registry.json release_tasks/release_items（空） |
| 模块 | web.py _api_publish（:2500±）/ _publish_worker（:646-849）/ models.py Release/SubmitResult / family/model.py ReleaseTask/ReleaseItem |
| CLI | `appstore publish`（--platform/--all/--dry-run/--json） |
| Web | POST /api/publish、GET /api/tasks*、POST /api/tasks/stop /clear、POST /api/release-now |
| 适配器 | 八店 publish()（apple 为选构建提审模式，不消费 apk_path） |
| 测试 | 无任务流测试（tests/ 四文件均不覆盖 web 任务） |

**C. 实际业务流程（旧体系，机制完整）**：看板表单 → _api_publish 同步校验（权限/query_only/并发拦截/包名一致性 parse_build）→ _new_task → 后台线程 _publish_worker：解析目标平台 → catalog 回落包路径 → 每平台独立 deepcopy Release → 上传信号量（默认 2 路，board.json 可调）→ adapter.publish → 逐店结果/错误分记 → 汇总状态（done/部分失败/失败/killed）→ 飞书通知线程 + tasks_history 落盘。

**D. 状态**：旧任务机制=已集成未完整验证（代码完整、上游作者实战过，但**本仓家族业务零执行**：tasks_history.json 不存在，1.9.1 六店为手动提审）；ReleaseTask/ReleaseItem=已设计未实施（dataclass+validate+测试之外零引用，grep 实测）。
**E. 证据**：web.py:646-849；ls config/ 无 tasks_history.json；grep ReleaseTask 仅 model.py/tests。

### ⑤ 发布前检查与执行

**A. 功能目标**：提审前把住三道闸——版本号不撞车（guard）、包没拿错（包名/ABI/渠道校验）、人不越权（登录/应用授权）。

**B. 组成模块**：family/guard.py（query_all 并行六店+online_max+guard）/ web.py _api_publish 内联校验段 / xiaomi.py:168-178 同版本预检 / qq.py ABI 槽位选择（:207-215）/ board_config 角色权限 / `family guard` CLI。
**C. 实际业务流程**：当前=用户**自觉**先跑 `family guard --apk <包>`（exit 0/2），再去 web/CLI 发布；发布入口自身只做包名一致性、并发、权限校验，**不调 guard**（grep guard web.py 零命中）。
**D. 状态**：guard=已真实实弹（11-24 拦截 exit=2）但未进发布流=已实现未集成；包名一致性/并发拦截=已集成未完整验证（无执行记录）；xiaomi 预检=已集成未完整验证；上传信号量=已集成未完整验证。
**E. 证据**：guard.py 全文；web.py:2531-2548 并发拦截；RESCUE_PLAN 断点 B6。

### ⑥ 发布结果与台账

**A. 功能目标**：每次发布的结果（成功/失败/原因/单号）持久可查；回写各 App 仓 build-log.jsonl 供版本台账（build_record.py 体系）消费。

**B. 组成模块**：web.py tasks_history 持久化+启动加载+防呆（:59-498，拒收 dry_run/空覆盖）/ 飞书通知 _notify_feishu_publish（feishu_bot.py 1298 行，含电子表格写入）/ **build-log.jsonl 回写：无模块**。
**C. 实际业务流程**：任务结束 → _update 收尾 → 历史落盘 + 飞书线程。台账回写环节**不存在**（grep build-log/build_record 全仓零命中，RESCUE_PLAN R6 已证需求在重编号时丢失）。
**D. 状态**：历史持久化=已集成未完整验证（机制完整含 2026-10-23 防呆事故修复注释，但数据为空）；飞书通知=已实现未启用（board.json 缺失）；台账回写=已设计未实施（原方案 §四.2 第 4 条 → 无基线编号 → 零代码）。
**E. 证据**：web.py:460-498；board_config.py:25；RESCUE_PLAN §2.4。

### ⑦ 审核与拒绝原因

**A. 功能目标**：各店审核状态统一查询展示（原始状态保留）、拒绝原因可追溯（API 拉取/人工补录/来源标识）、审核历史可回看。

**B. 组成模块**：八适配器 query_status / models.py StoreStatus+AuditState 七态 / web /api/status / `family status`（六店）/ `family doctor`（七店）/ honor.py:388 auditMessage / vivo subCode 拦截（vivo.py:113-117）/ ReviewEvent（仅定义）。
**C. 实际业务流程**：`family status --app demoapp` 或看板状态页 → 并行 query_status → 展示线上 code/审核中版本。**查询即所得，无任何持久化**；拒绝原因无统一入口（honor 有字段、qq 只有状态 2 无原因、Apple AdA 未调用、华为方式待验证、vivo 驳回详情在仓外官方 MCP）。
**D. 状态**：状态查询=已真实实弹（11-24 六店聚合）；family status 含 Apple=已实现未集成（doctor 已七店、status 仍六店，cli.py:33）；ReviewEvent 事件流=已设计未实施；拒绝原因矩阵=部分实现（honor✅/其余参差，Apple AdA 待验证）。
**E. 证据**：guard.py:16 SIX_STORES；apple.py:211 query_status；RESCUE_PLAN B9/B10。

### ⑧ 看板与自动化

**A. 功能目标**：Web 单页看板承载全部人工操作；定时上架/立即上架；飞书机器人通知；AI 通过 CLI/MCP/Skill 接入。

**B. 组成模块**：web.py（2724 行 HTTP 服务）+ templates/index.html（766 行单页+弹窗：登录/用户管理/发布历史/Bundle 弹窗，showLogin:175 / showUserModal:216 / showHistoryModal:687）/ share_image.py（分享图 300 行）/ 定时上架 online_time 全链（web.py:705→适配器；应用宝定时推断 :1029-1117）/ release-now（华为/Google/Apple 三家，:2097±）/ feishu_bot.py / AI 侧：--json+退出码（cli.py:183-194、family 各命令）/ MCP+Skill：**无代码**。
**C. 实际业务流程**：`appstore web` 起服务 → 浏览器操作全部功能；doctor 结果粘贴框（已提交）/在线按钮（WIP）。AI 当前只能人肉调 CLI 读 --json。
**D. 状态**：看板本体=已真实实弹（在跑）；定时上架/release-now/分享图=已集成未完整验证（家族零使用）；飞书=已实现未启用；AI-003（JSON/退出码）=已模块验收；AI-001 describe/AI-002 Skill/AI-004 MCP=已设计未实施。
**E. 证据**：web.py 端点表（:1516-1689）；STATION_NOTES.md:44（skill 设计意图）；grep mcp 零命中。

## 4. 系统数据流与调用关系（真实态）

```mermaid
flowchart LR
    ENV[~/.store-publisher/.env] -->|sync| CRED[credentials.json]
    CAT[catalog.json] --> WEB[web.py] & CLI[appstore CLI]
    CRED --> WEB & CLI & FAM[family CLI]
    WEB -->|adapter.publish/query| ADP[八适配器] --> MKT[(七市场+Google)]
    CLI --> ADP
    FAM -->|query_status only| ADP
    WEB --> HIST[(tasks_history.json<br/>不存在=零执行)]
    FAM -->|scan| ART[(artifacts.json)] -->|❌无下游| X1(( ))
    MIG[migrate-catalog] --> REG[(registry.json)] -->|❌无下游| X2(( ))
    WEB -.->|❌不调| GUARD[family guard]
    WEB -.->|❌零回写| BLOG[(各仓 build-log.jsonl)]
```

## 5. 功能连接状态矩阵

| # | 连接 | 状态 | 证据 |
|---|---|---|---|
| C1 | registry.json ← 应用管理/看板/发布/状态消费 | **未连接** | grep load_registry 仅 migration/tests |
| C2 | artifacts.json → 发布任务/适配器执行 | **未连接** | grep artifact_id 在 app_store/ 零命中 |
| C3 | Artifact ↔ StoreApp 可信映射 | **部分连接** | 仅 channel 同名「建议」（artifacts.py:95-107）；无 sha256/内部渠道/一致性校验（PHASE3B 核查 5 两处缺口未修） |
| C4 | guard → 真实发布入口自动执行 | **未连接** | web.py/cli.py publish 均不调 guard |
| C5 | ReleaseTask/ReleaseItem 驱动业务 | **未连接** | 零引用（model.py/tests 除外） |
| C6 | PublishEvent/ReviewEvent 写入方/读取方 | **未连接** | 双方皆无 |
| C7 | 发布结果 → 各仓 build-log.jsonl | **未连接** | grep 零命中；需求无编号（丢失） |
| C8 | CLI/Web/collector 数据与规则一致 | **部分连接** | 凭证链三方同源（env_bridge）✅；但 collector 在线诊断传包名 vs web 收 app_key（未提交 WIP bug）；collector 硬编码包名×7 vs catalog 动态 |
| C9 | catalog ↔ registry 双体系 | **部分连接** | migration 单向一次性迁移；之后各自漂移，无同步机制 |
| C10 | family 查询层 ↔ 适配器 | **已连接** | 同走 registry.get_adapter，实弹过 |

## 6. 七市场链路完整性矩阵（家族范围：六店+Apple；Google 为上游附带能力，不在基线范围）

| 市场 | 凭证 | 产物 | 发布 | 审核状态 | 拒绝原因 |
|---|---|---|---|---|---|
| 华为 | ✅实弹 | ✅APK 扫描 | ⚠️机制在未实弹（含 Harmony 版本选择 list_harmony_versions） | ✅实弹 | ❓待验证（获取方式未证实） |
| 荣耀 | ✅实弹 | ✅ | ⚠️同上 | ✅实弹 | ✅auditMessage 字段（honor.py:388） |
| 小米 | ✅实弹 | ✅ | ⚠️同上+同版本预检 | ✅实弹 | ❌无字段（基线已注明） |
| OPPO | ✅实弹 | ✅ | ⚠️同上 | ✅实弹 | ❓待验证 |
| vivo | ✅实弹 | ✅ | ⚠️同上 | ✅实弹 | 🟡仓外官方 MCP query-reject-detail（方案验收 A2 指定路径） |
| 应用宝 | ✅实弹 | ✅双 ABI 识别 | ⚠️机制在未实弹（apk32/apk64 槽位逻辑 qq.py:207-215） | ✅实弹（定时推断补丁 :1029） | ❌状态 2 无原因字段（qq.py:258） |
| Apple | ✅JWT 实弹 | ✅ASC 构建列表实弹 | ⚠️选构建提审机制在（web.py:716-718）未实弹 | ✅实弹（doctor 含） | 🟡REJECTED 状态有、AdA 详情未调用（待验证） |

「⚠️机制在未实弹」= 适配器 publish 代码完整（上游实战遗产），但家族业务从未执行过一发真实上传/提审。

## 7. 四态清单

**已完成（实弹/端到端）**：七店凭证链+doctor 诊断；APK 扫描解析（含双 ABI）；versionCode guard（CLI 侧）；六店状态聚合；ASC 构建列表；看板本体运行；collector 引导页（已提交部分）；数据模型+迁移+32 测试（地基级）。

**已实现未集成**：registry 九实体；artifacts.json 持久层；guard→发布入口；family status 的 Apple 段（doctor 有 status 无）；collector 在线诊断（另有 bug）；Release 结果→ReleaseItem 落盘。

**未实施**：台账回写（M1）；MCP/Skill/describe（R7/R8/AI-001/002/004）；ReviewEvent/PublishEvent 事件流；拒绝原因统一入口+人工补录；按市场更新说明（PUB-008）；看板登录/飞书实配（board.json）；多 App 接入；3b-1 可信度字段；3b-2 选择器；Gitee 转公开。

**待验证**：华为/OPPO 拒绝原因获取方式；Apple AdA 接口；web 上传→catalog 写回链路细节；「外人 clone 跑通 doctor」（原方案 A6 后半）；未提交 WIP 是否已推 Gitee。

## 8. 当前最重要的业务断点（按业务伤害排序）

1. **发布主链路家族零执行**——产品存在的理由（自动提审）从未发生过一次；所有「已完成」都在发布动作的外围。达成路径唯一：1.9.2 窗口实弹。
2. **登记层双孤岛**（C1/C2）——Phase 1/3a 的全部产出对业务零贡献，且 catalog↔registry 已开始双源漂移（C9）。
3. **guard 不进发布入口**（C4）——「全渠道最大+1」铁律靠人自觉，恰是本工具要消灭的人肉环节。
4. **台账回写需求丢失**（C7）——原方案四条家族适配之一，无编号无代码，发版台账仍全人工。
5. **WIP 悬置带 bug**——在线诊断必然失败 + 家族包名硬编码入已跟踪文件（Gitee 转公开阻塞）。

## 9. 功能间前置依赖

```
凭证链(②) ──前置──> 一切市场交互
catalog(①旧) ──前置──> 发布(④⑤) 、状态(⑦)
APK扫描(③) ──前置──> guard(⑤)、artifacts(③)
3b-1 可信度 ──前置──> 3b-2 选择器 ──前置──> 发布用 artifact_id(④)
发布执行(④⑤) ──前置──> 结果落盘(⑥) ──前置──> 台账回写(⑥)、审核事件(⑦)
ReleaseItem(④新) ──前置──> ReviewEvent/PublishEvent 挂载(⑦)
board.json 配置 ──前置──> 登录鉴权、飞书通知(⑧)
WIP 修复提交 ──前置──> 一切新批次的干净基线
```

## 10. 需负责人决策事项

1. Phase 2.5 收尾批授权（WIP bug 修复+脱敏+提交）——一切后续的前置。
2. Phase 3b 两待确认项（libapp.so 渠道检索优先级；3b-1/3b-2 分批节奏）。
3. 台账回写补编号 PUB-009 并明确并入 Phase 4。
4. ReleaseTask/Item 存储形态（registry.json vs 独立 tasks JSON）。
5. 1.9.2 实弹窗口挂在哪个发版节奏（A1/A4 验收唯一路径）。
6. **产品范围确认**：Google Play 适配器（1161 行，上游最完整）保留闲置还是明确剔除出产品叙事？基线写「Android 六店+Apple」，看板/文档仍带 Google 入口。
7. 看板登录与飞书是否启用（board.json 实配）——单人本机使用可无限期推迟，但转公开/多人前必须决策。

---

*只读审计，未修改任何源码/配置/数据，未执行副作用操作，WIP 原样保留。证据可按文中 file:line 复核。*
