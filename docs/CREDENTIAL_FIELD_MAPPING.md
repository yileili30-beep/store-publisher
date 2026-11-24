# CREDENTIAL_FIELD_MAPPING · 页面字段与现有程序字段映射

> **文档性质**：credential-collector 页面开发的**字段单源**。页面表单字段的 key、校验规则、导出目标，必须逐行依据本表，禁止凭经验新增/改名。
> **反向依据**（2026-11-24 只读检查）：
> - 数据流：页面表单 → `.env`（KEY=VALUE）→ `family/env_bridge.py: build_credentials()` → `config/credentials.json` → `app_store/stores/<店>.py` 消费
> - 源码消费点：`oppo.py:31-32`、`honor.py:72-73`、`vivo.py:43-44,50-54`、`xiaomi.py:70-76`、`qq.py:44-61`、`huawei.py`（apps.apps 映射）
> - 结构口径：`docs/CREDENTIALS_GUIDE.md`（上游）+ `family/env_bridge.py`（家族桥接）+ `~/.store-publisher/.env` 实文件
> - 实弹验证：2026-11-24 六店连通全通（见示例应用仓 docs/plan/2026-11-24-多渠道自动提审开源方案.md §九）

## 一、总览：收集/不收集边界

| 类别 | 内容 | 页面处理 |
|---|---|---|
| **收集**（进 .env） | 六店 API 凭证共 13 个字段 | 表单收集+校验 |
| **展示不收集**（进 credentials.json 但来自 `family/apps.py`） | huawei/oppo/qq 的 app_id 等公开应用标识 | 只读展示「已从注册表注入」 |
| **不收集不进链路** | YYB_OPENID、YYB_APP_KEY、OPPO 备用凭证对、vivo MCP token、GITEE_ACCESS_TOKEN | 不出现在表单（文档尾部备忘） |

## 二、逐店映射表

### 1. 华为（huawei）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `huawei_client_id` | `HUAWEI_CLIENT_ID` | `huawei.apps.<pkg>.client_id` | huawei.py | `^\d{19}$` |
| `huawei_client_secret` | `HUAWEI_CLIENT_SECRET` | `huawei.apps.<pkg>.client_secret` | huawei.py | `^[0-9a-fA-F]{64}$` |

- **前置子步骤（有顺序）**：
  1. 前提：应用已在 AGC 控制台创建（家族已建，跳过）——展示「本 App app_id=123456789（注册表注入）」
  2. AGC → 用户与访问 → **API 凭证** → 新建 **API 客户端（project_client_id 类型）**
  3. 复制 19 位 client_id + 64 位 secret
- **教训框（必勾选）**：⚠️ 「常规」页的 OAuth2.0 client_id = App ID 本身，调发布 API 必 403（实弹：旧凭证 1234567… 即此坑）
- **多 App 口径**：凭证是开发者账号级，全家族共用一对；每个 App 在 `huawei.apps` 下一条（app_id 不同）
- **鸿蒙预留（本页不实现，记录口径）**：Harmony 条目须 `"app_kind": "harmony"` + 独立 client_id/secret（CREDENTIALS_GUIDE 原文）

### 2. 荣耀（honor）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `honor_client_id` | `HONOR_CLIENT_ID` | `honor.apps.<pkg>.client_id` | honor.py:72 | `^[0-9a-f]{32}$` |
| `honor_client_secret` | `HONOR_CLIENT_SECRET` | `honor.apps.<pkg>.client_secret` | honor.py:73 | `^[0-9a-f]{32}$` |

- **前置子步骤**：管理中心 → 开放能力 → 凭证 → 申请「API 密钥」→ 记录 client_id + 密钥（两值均 32 位小写 hex）
- 教训框：文档站已迁 developer.honor.com（旧 hihonor 域名 301）

### 3. 小米（xiaomi）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `xiaomi_email` | `XIAOMI_USERNAME` | `xiaomi.apps.<pkg>.email` | xiaomi.py:76 | 邮箱格式 |
| `xiaomi_private_key` | `XIAOMI_PRIVATE_KEY` | `xiaomi.apps.<pkg>.password` | xiaomi.py:76 | `^[a-z0-9]{48}$` |
| `xiaomi_public_key_path` | `XIAOMI_PUBLIC_CER` | `xiaomi.apps.<pkg>.public_key` | xiaomi.py:76→`_cert_path` | 本地路径存在性提示（页面不校验文件系统） |

- ⚠️ **三处 KEY 名 ≠ JSON 字段名**（本店是映射陷阱高发区）：`XIAOMI_USERNAME→email`、`XIAOMI_PRIVATE_KEY→password`、`XIAOMI_PUBLIC_CER→public_key`
- **前置子步骤**：
  1. 管理中心申请开通「自动发布接口」（分配密钥对）
  2. 下载 X509 公钥证书 .cer → 建议存放 `~/.store-publisher/xiaomi-dev.api.public.cer`（现值）
  3. 记录账号邮箱 + 私钥串（48 位小写字母数字；语义=SIG 加密的 password，CREDENTIALS_GUIDE：「账号密码或私钥」）
- 教训框：公钥 cer 是小米侧 RSA 公钥（公开材料），但按 `*.cer` gitignore 惯例存仓外

### 4. OPPO（oppo）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `oppo_client_id` | `OPPO_CLIENT_ID` | `oppo.apps.<pkg>.client_id` | oppo.py:31 | `^\d{19}$` |
| `oppo_client_secret` | `OPPO_CLIENT_SECRET` | `oppo.apps.<pkg>.client_secret` | oppo.py:32 | `^[0-9a-fA-F]{64}$` |

- **前置子步骤（有顺序）**：
  1. 管理中心 → 我的API → **创建服务端应用**
  2. 详情页复制 19 位 client_id + secret
- 教训框：⚠️ 8 位数字（如 12345678）是应用 app_id 不是凭证——官方报错原文「Client Id应该包含19个字符」；个人开发者无创建入口时需企业主体
- 备用对（OPPO_CLIENT_ID_BACKUP 等）**不收集**——账号级一对即够，多对反增泄露面

### 5. vivo（vivo）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `vivo_access_key` | `VIVO_ACCESS_KEY` | `vivo.apps.<pkg>.access_key` | vivo.py:43,50-54 | `^[a-z0-9]{12,40}$` |
| `vivo_access_secret` | `VIVO_ACCESS_SECRET` | `vivo.apps.<pkg>.access_secret` | vivo.py:44 | `^[a-z0-9]{32}$` |

- **前置子步骤**：dev.vivo.com.cn → 账号管理 → API管理 → 立即开通 → 记录 access_key + access_secret
- 教训框：⚠️ vivo 官方 MCP 的 Bearer token 与 REST access_key/secret 是**两套凭证**，互不通用（实弹：MCP token 查询通、REST 需另行开通）
- 展示不收集：MCP 侧示例应用 objectId=123456（family/apps.py 之 stores.vivo.object_id，供 MCP 查询用）

### 6. 应用宝（qq）——⚠️ 结构特例

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `yyb_user_id` | `YYB_USER_ID` | `qq.user_id`（**顶层**） | qq.py:48 | `^\d{10,25}$` |
| `yyb_access_secret` | `YYB_ACCESS_SECRET` | `qq.access_secret`（**顶层**） | qq.py:49 | `^[0-9a-f]{32}$` |

- ⚠️ **唯一非 `apps.<pkg>` 内嵌结构**：user_id/access_secret 是账号级**顶层字段**（全 App 共用一份）；包名→app_id 映射在 `qq.apps`，**值为纯字符串**（非对象，qq.py:61 `apps.get(pkg) or credentials.get("app_id")`）
- qq 的 app_id **不在页面收集**：来自 `family/apps.py → env_bridge`（示例应用=1234567890）
- **前置子步骤（有顺序）**：
  1. **主账号**登录管理中心 → 账户管理 → API发布接口 → 申请开通（仅主账号可调，qq.py 适配器注释原文）
  2. 记录 user_id（长数字）+ access_secret（32 hex）
  3. 应用首页 → 安卓应用管理 → 记录数字 app_id（展示项，注册表已存）
- 教训框：⚠️ app_id（纯数字）≠ openid（32 位大写 hex）≠ app_key（SDK 用）——三个概念实弹混淆过

## 三、导出 .env 结构契约

页面导出必须与 `~/.store-publisher/.env` 现有结构逐字节兼容（`family/env_bridge.py: load_env` 解析：`#` 注释行、`KEY=VALUE`、strip 空白）：

```dotenv
# 华为 AGC（账号级，全 App 共用）
HUAWEI_CLIENT_ID=<19位数字>
HUAWEI_CLIENT_SECRET=<64hex>
# 荣耀
HONOR_CLIENT_ID=<32hex>
HONOR_CLIENT_SECRET=<32hex>
# 小米
XIAOMI_USERNAME=<email>
XIAOMI_PRIVATE_KEY=<48位小写alnum>
XIAOMI_PUBLIC_CER=<绝对路径>
# OPPO
OPPO_CLIENT_ID=<19位数字>
OPPO_CLIENT_SECRET=<64hex>
# 应用宝（主账号）
YYB_USER_ID=<数字>
YYB_ACCESS_SECRET=<32hex>
# vivo REST
VIVO_ACCESS_KEY=<alnum>
VIVO_ACCESS_SECRET=<32hex>
```

- 导出**合并语义**：若已有 .env，导出动作=页面当前值覆盖对应 KEY、其余行原样保留（增量更新，不整文件重写丢失注释与额外 KEY）
- 导出后动作提示：`family sync-credentials`（.env → credentials.json）→ `appstore validate`（上游校验命令）→ `family status`（六店连通）

## 四、不收集字段备忘（存在于现环境，页面明确不出现）

| 项 | 位置 | 不收集原因 |
|---|---|---|
| YYB_OPENID / YYB_APP_KEY | .env 备用 | 非 API 链路材料（openid 混淆过、appkey 为 SDK 用） |
| OPPO_CLIENT_ID_BACKUP / SECRET_BACKUP | .env 备用 | 账号级一对够用，建议后台吊销备用对 |
| vivo MCP Bearer token | `~/.claude.json` | MCP 通道凭证，非本链路；到期 2027-01-19 另行维护 |
| GITEE_ACCESS_TOKEN | .env | 仓库操作凭证，非商店发布链路 |
| huawei/oppo/qq/vivo/honor 各 app_id/objectId | family/apps.py | 公开标识，注册表单源，页面只读展示 |

## 五、变更纪律

新增/修改任何字段：先改本表（附消费点行号证据）→ 再动 `env_bridge.py` → 最后改页面 STORES 配置。顺序不可反。页面 STORES 常量与本表不一致时，以本表为准并视为页面 bug。
