# store-publisher 数据模型设计

**版本：** V1.0-Draft
**日期：** 2026-11-26
**设计目标：** 支持多产品、Android + iOS、多市场、多构建产物和独立发布任务。
**命名决议（2026-11-26）：** 应用宝 store_id 统一为 **`qq`**（跟随上游 models.py 枚举/registry/适配器），弃用 `yyb`。命名对照见文末。

---

## 1. 核心实体关系

```mermaid
erDiagram
    PRODUCT ||--o{ PLATFORM_APP : contains
    PLATFORM_APP ||--o{ STORE_APP : publishes_to
    STORE ||--o{ STORE_APP : provides
    CREDENTIAL_ACCOUNT ||--o{ STORE_APP : authorizes
    PLATFORM_APP ||--o{ ARTIFACT : owns
    RELEASE_TASK ||--|{ RELEASE_ITEM : contains
    STORE_APP ||--o{ RELEASE_ITEM : target
    ARTIFACT ||--o{ RELEASE_ITEM : selected_for
    RELEASE_ITEM ||--o{ REVIEW_EVENT : records
    RELEASE_ITEM ||--o{ PUBLISH_EVENT : records

    PRODUCT {
        string product_id PK
        string name
        string description
        string status
    }
    PLATFORM_APP {
        string platform_app_id PK
        string product_id FK
        string platform
        string package_identifier
        string version_policy
    }
    STORE {
        string store_id PK
        string platform
        string name
    }
    STORE_APP {
        string store_app_id PK
        string platform_app_id FK
        string store_id FK
        string external_app_id
        string credential_account_id FK
    }
    CREDENTIAL_ACCOUNT {
        string credential_account_id PK
        string store_id FK
        string credential_scope
        string credential_reference
        string status
    }
    ARTIFACT {
        string artifact_id PK
        string platform_app_id FK
        string artifact_type
        string version
        string build_number
        string file_path
        string channel
    }
    RELEASE_TASK {
        string task_id PK
        string product_id FK
        string task_name
        string status
        datetime created_at
    }
    RELEASE_ITEM {
        string release_item_id PK
        string task_id FK
        string store_app_id FK
        string artifact_id FK
        string status
        string remote_status
    }
    REVIEW_EVENT {
        string review_event_id PK
        string release_item_id FK
        string status
        string reason
        string reason_source
        string raw_state
        datetime occurred_at
    }
    PUBLISH_EVENT {
        string publish_event_id PK
        string release_item_id FK
        string action
        string result
        datetime occurred_at
    }
```

这是目标逻辑模型，不代表当前仓库已经存在这些数据库表。
（2026-11-26 Phase 0-A 审计补充：REVIEW_EVENT 增加 `reason_source`（api|manual）与 `raw_state` 字段——hub 现状归一化后丢弃原始串（apple.py:332），违反 REV-003，模型层必须补回。）

## 2. 实体定义

### 2.1 Product：产品
业务意义上的一个 App（如 示例应用 / 示例应用）。字段：product_id/name/description/status。Product 不直接存储 Android 包名或 iOS Bundle ID。

### 2.2 PlatformApp：平台应用
一个产品多个平台应用。platform=android 时 package_identifier=包名；platform=ios 时=Bundle ID。**Bundle ID 与 ASC App ID 是不同概念，不能混用**（ASC 数字 ID 属 StoreApp.external_app_id）。

### 2.3 Store：统一市场注册表

| store_id | 平台 | 市场 | 命名出处 |
|---|---|---|---|
| huawei | Android | 华为 | hub/通用 |
| honor | Android | 荣耀 | hub/通用 |
| xiaomi | Android | 小米 | hub/通用 |
| oppo | Android | OPPO | hub/通用 |
| vivo | Android | vivo | hub/通用 |
| **qq** | Android | **腾讯应用宝** | **hub 上游枚举 models.py:24（本决议沿用）** |
| apple | iOS | Apple App Store | hub/通用 |

### 2.4 StoreApp：市场应用关联
store_app_id / platform_app_id / store_id / **external_app_id**（市场侧应用 ID：华为应用 ID、荣耀应用 ID、Apple ASC 数字 App ID 等）/ credential_account_id / status。Bundle ID 属 PlatformApp，不混入本实体。

### 2.5 CredentialAccount：凭证账户
按市场和账户作用域管理：账号级凭证 / 应用级配置引用 / 凭证文件路径 / 状态 / 最近诊断时间。Apple：Issuer ID+Key ID+.p8 路径+授权范围。**数据模型只存凭证引用和元数据，不将私钥内容存入业务配置；同一 Apple API Key 授权多 App，不复制密钥。**

### 2.6 Artifact：构建产物
Android：APK/AAB（本地 file_path+version+build_number+channel+abi）。iOS：ASC Build 引用（remote_build_id+处理状态，可无本地文件）。本轮不管理 IPA 自动构建与上传。

### 2.7 ReleaseTask：发布任务
一次业务发布（如 示例应用 1.9.2 多市场发布）。task_id/product_id/task_name/created_at/created_by/status。**任务不直接绑定单个 APK。**

### 2.8 ReleaseItem：市场发布子任务
每目标市场独立记录：release_item_id/task_id/store_app_id/artifact_id/status/remote_status/started_at/completed_at。例：华为=APK A、小米=APK B、Apple=ASC Build 123456。一个市场失败不丢其他市场结果。

### 2.9 ReviewEvent：审核事件
记录：原始市场状态（raw_state）/归一化状态/审核原因（reason）/**reason_source（api|manual——无法读取原因的市场明确记"市场接口未提供"，不伪造）**/安全摘要/发生时间。不要求所有市场字段一致。

### 2.10 PublishEvent：发布操作事件
预检/人工确认/提交/结果/重试/查询/取消。用于审计、排查与防重复提交。

## 3. 发布状态设计

### 3.1 内部任务状态
draft / prechecking / ready / awaiting_approval / running / partially_succeeded / succeeded / failed / cancelled。

### 3.2 市场原始状态
每市场保留原始状态（Apple 十态≠安卓四态）。归一化通用分类：not_submitted/processing/waiting_for_review/in_review/approved/rejected/published/failed/unknown——**仅用于看板展示，原始状态必须保留**。

### 3.3 幂等和重复提交
发布执行前：检查 ReleaseItem 当前状态 → 查询远端状态（支持时）→ 检查同版本已有提交 → 生成操作记录 → 人工确认后执行。禁止失败后无条件重试。

## 4. 数据存储策略
本轮不引入数据库服务器。本地文件持久化：现有 catalog 兼容读取；新业务配置用版本化 JSON Schema；发布任务/历史独立 JSON 文件；真实凭证走 .env↔credentials.json 桥接；私钥只存路径引用；敏感文件 gitignore+权限控制。未来文件存储不够再评估 SQLite。

## 5. 数据迁移原则
先读旧数据→建旧到新映射→新旧并行读取→迁移前备份→检查与回滚方案→不覆盖用户配置→不删旧历史→未验证不批量改写 catalog.json。

---

## 附：应用宝命名对照表（2026-11-26 决议）

| 来源 | store_id | 说明 |
|---|---|---|
| **hub 上游代码**（models.py:24/registry/qq.py/credentials.json） | **`qq`** | ✅ **本仓统一采用**（枚举值改动破坏面大，且映射已在 env_bridge 固化） |
| 本仓 `.env` 自研层 | `YYB_*` 前缀 | 保留（env_bridge.py:89-90 是唯一映射点：YYB_USER_ID→creds["qq"].user_id） |
| apkgo | `tencent` | 外部项目口径（PolyForm 非商业，仅参考） |
| apkpub-cli | 无应用宝渠道 | channels 输出仅五店（实测） |
| 行业习惯 | `yyb` | 应用宝拼音缩写；本仓文档自 V1.0-Draft 起弃用，避免与代码层两套 ID |

决议：程序内部（模型/代码/credentials.json）统一 `qq`；`YYB_` 仅存在于 env KEY 前缀（桥接层私有命名）；对外文档显示"腾讯应用宝"。
