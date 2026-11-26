# CREDENTIAL_FIELD_MAPPING · 页面字段与现有程序字段映射

> **文档性质**：credential-collector 页面开发的**字段单源**。页面表单字段的 key、校验规则、导出目标，必须逐行依据本表，禁止凭经验新增/改名。图片资产索引见 [CREDENTIAL_GUIDE_IMAGES.md](CREDENTIAL_GUIDE_IMAGES.md)（编号/脱敏/使用规则单源）。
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

- **前置子步骤（有顺序，2026-11-24 人工确认的最新管理中心流程）**：
  1. 前提：应用已在 AGC 控制台创建（家族已建，跳过）——展示「本 App app_id=<DEMO-HUAWEI-APPID>（示例，实际值见 family/apps.py）」
  2. 进入**开发者管理** → 左侧找到 **API 凭证**（「凭证」，ID、证书和 Profile 组下）→ 选择**开发者凭证**（「开发者级凭证」tab）→ 新建下方的 **API 客户端凭证**（⚠️ 非上方「服务账号凭证」）
     📷 HW-01 ![华为凭证页](../tools/assets/credential-guide/hw-01-api-credentials.png)
  3. 表单：选择**管理员**身份；凭证名称**自定义命名** → 确认
     📷 HW-02 ![创建API客户端凭证](../tools/assets/credential-guide/hw-02-create-client-admin.png)
  4. 复制「**凭证ID**」（=client_id，19 位数字）和「**密钥**」（=client_secret，64 hex）
- **正确/错误入口对比（页面必展示）**：
  - ✅ 正确：开发者管理 → API 凭证 → 开发者级凭证 → **API客户端凭证**
  - ❌ 错误：「常规」页的 OAuth2.0 client_id——该值即 App ID 本身，用错凭证调发布 API **403**（实弹：旧凭证 1234567… 即此坑）
  - （背景注记：上游文档称此凭证类型为 project_client_id——文档术语，非后台页面按钮名）
- **多 App 口径**：凭证是开发者账号级，全家族共用一对；每个 App 在 `huawei.apps` 下一条（app_id 不同）
- **鸿蒙预留（本页不实现，记录口径）**：Harmony 条目须 `"app_kind": "harmony"` + 独立 client_id/secret（CREDENTIALS_GUIDE 原文）

### 2. 荣耀（honor）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `honor_client_id` | `HONOR_CLIENT_ID` | `honor.apps.<pkg>.client_id` | honor.py:72 | `^[0-9a-f]{32}$` |
| `honor_client_secret` | `HONOR_CLIENT_SECRET` | `honor.apps.<pkg>.client_secret` | honor.py:73 | `^[0-9a-f]{32}$` |

- **前置子步骤（2026-11-24 用户实操细化+截图）**：
  1. HONOR Developers 管理中心 → 左侧「**开放能力**」→「**凭证**」→「**API密钥**」tab
  2. 点右上「**申请凭证**」→ **同一列表页 Client_id 与密钥两列并列显示**，分别复制（后台称呼就是「Client_id」「密钥」；Client_id=32 位小写 hex，密钥=32 位字母数字大小写混合）
     📷 HONOR-01 ![荣耀申请凭证](../tools/assets/credential-guide/honor-01-apply-credential.png)
- 教训框：文档站已迁 developer.honor.com（旧 hihonor 域名 301）

### 3. 小米（xiaomi）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `xiaomi_email` | `XIAOMI_USERNAME` | `xiaomi.apps.<pkg>.email` | xiaomi.py:76 | 邮箱格式 |
| `xiaomi_private_key` | `XIAOMI_PRIVATE_KEY` | `xiaomi.apps.<pkg>.password` | xiaomi.py:76 | `^[a-z0-9]{40,64}$`（实测 50 位） |
| `xiaomi_public_key_path` | `XIAOMI_PUBLIC_CER` | `xiaomi.apps.<pkg>.public_key` | xiaomi.py:76→`_cert_path` | 本地路径存在性提示（页面不校验文件系统） |

- ⚠️ **三处 KEY 名 ≠ JSON 字段名**（本店是映射陷阱高发区）：`XIAOMI_USERNAME→email`、`XIAOMI_PRIVATE_KEY→password`、`XIAOMI_PUBLIC_CER→public_key`
- **前置子步骤（2026-11-24 用户实操细化+截图）**：
  1. 管理中心 →「**自动发布接口**」页（应用服务组下）
  2. 「**获取公钥**」区：**下载 X509 公钥证书 .cer** → 按约定放入 `~/.store-publisher/xiaomi-dev.api.public.cer`（现值）
  3. 「**获取私钥**」区：复制私钥串（40-64 位小写字母数字，实测 50 位；语义=SIG 加密的 password；规则页注释：未获取私钥时接口 password=登录密码，已获取后=私钥字符串）
     📷 MI-01 ![小米自动发布接口页](../tools/assets/credential-guide/mi-01-auto-publish-keys.png)
  4. 记录小米账号邮箱（=XIAOMI_USERNAME）
- ⚠️ **危险按钮警示**：「重置私钥」**不要点**——重置后旧私钥立即失效、以最新为准（影响已配置链路），页面红框标注
- **页面收集交互（cer 字段特例）**：
  - 选择 `.cer` 文件（非文本输入路径）：检查扩展名/空文件/基本内容（PEM 头）→ 展示文件名、大小与检查结果
  - 展示约定目标路径 `~/.store-publisher/xiaomi-dev.api.public.cer`
  - ⚠️ **浏览器能力边界（页面必须明示）**：浏览器不能把用户选择的文件复制到指定目录，也不能可靠获取所选文件的绝对路径——**须由用户自行将证书放入约定位置并确认路径**
  - 不得仅凭文件名认定"证书已安装"；用户确认放置后才算证书步骤完成
  - `.env` 最终仍输出现有程序要求的 `XIAOMI_PUBLIC_CER`（`~` 路径合法：消费点 `xiaomi.py:82` 用 `expanduser`+`isfile` 校验存在性）
- 教训框：公钥 cer 是小米侧 RSA 公钥（公开材料），按 `*.cer` gitignore 惯例存仓外

### 4. OPPO（oppo）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `oppo_client_id` | `OPPO_CLIENT_ID` | `oppo.apps.<pkg>.client_id` | oppo.py:31 | `^\d{19}$` |
| `oppo_client_secret` | `OPPO_CLIENT_SECRET` | `oppo.apps.<pkg>.client_secret` | oppo.py:32 | `^[0-9a-fA-F]{64}$` |

- **前置子步骤（2026-11-24 人工确认流程+截图）**：
  1. 进入**管理中心** →「应用分发」tab →「API接入」区块 →「**我的API**」点入
     📷 OPPO-01 ![OPPO我的API入口](../tools/assets/credential-guide/oppo-01-my-api-entry.png)
  2. 点击左上角「**服务端应用**」（面包屑「API服务 → 服务端应用 → <产品下拉>」）→ 弹窗切「服务端应用」tab
     📷 OPPO-02 ![OPPO服务端应用弹窗](../tools/assets/credential-guide/oppo-02-server-app-dialog.png)
  3. **查看是否已有服务端应用**：没有则「新建应用+」，有则直接进详情
  4. 复制 **client_id / client_secret**（本市场后台称呼就叫这两个名字）
- ⚠️ **归属认知（2026-11-24 修正）**：服务端应用**挂在具体产品（App）下创建**（截图面包屑显示产品下拉）——凭证疑似**应用级**而非账号级；现存两对（1234…/1234…）可能分别属示例应用/示例应用，**归属待人工确认**（实测两对查示例应用包名均 errno=0，可能因"客户端应用"关联列同时勾了两个 App）
- 错误提醒：⚠️ 8 位纯数字是应用 app_id 不是本次发布 API 凭证——官方报错原文「Client Id应该包含19个字符」，正确 client_id 必须满足本表 `^\d{19}$` 格式；若创建入口不可见，可能需企业主体认证（**以平台实际显示为准，未经官方文档证实不作绝对结论**）
- ~~备用对建议吊销~~（旧说法作废）：两对均不可吊销，归属确认后再定页面表单是否按 App 分列

### 5. vivo（vivo）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `vivo_access_key` | `VIVO_ACCESS_KEY` | `vivo.apps.<pkg>.access_key` | vivo.py:43,50-54 | `^[a-z0-9]{12,40}$` |
| `vivo_access_secret` | `VIVO_ACCESS_SECRET` | `vivo.apps.<pkg>.access_secret` | vivo.py:44 | `^[a-z0-9]{32}$` |

- **两套凭证（页面明确区分展示）**：
  - 官方 MCP：Bearer Token（`~/.claude.json`，**页面不收集**）
  - REST 发布：Access Key + Access Secret（**页面只收集这两个**）
- **前置子步骤（2026-11-24 用户实操细化+截图）**：
  1. vivo 开放平台 → 右上「**管理中心**」→ 左侧「**账号管理**」→「**api管理**」
  2. 开通后页面直接显示「您已获得api接口能力」→ 复制 **access_key / access_secret**
     📷 VIVO-01 ![vivo api管理页](../tools/assets/credential-guide/vivo-01-api-management.png)
- ⚠️ **危险按钮警示**：「更新」= 重置凭证，点击后旧 key/secret 立即失效——已配置链路会断，不要随手点
- 教训框：⚠️ 两套凭证互不通用（实弹：MCP token 查询通、REST 需另行开通）；示例应用 MCP 侧 objectId=<DEMO-VIVO-OBJID>（示例，实际值见 family/apps.py）
- 展示不收集：MCP 侧示例应用 objectId 见 family/apps.py 之 stores.vivo.object_id（DEMO-VIVO-OBJID 为示例，供 MCP 查询用）

### 6. 应用宝（qq）——⚠️ 结构特例

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `yyb_user_id` | `YYB_USER_ID` | `qq.user_id`（**顶层**） | qq.py:48 | `^\d{10,25}$` |
| `yyb_access_secret` | `YYB_ACCESS_SECRET` | `qq.access_secret`（**顶层**） | qq.py:49 | `^[0-9a-f]{32}$` |

- ⚠️ **唯一非 `apps.<pkg>` 内嵌结构**：user_id/access_secret 是账号级**顶层字段**（全 App 共用一份）；包名→app_id 映射在 `qq.apps`，**值为纯字符串**（非对象，qq.py:61 `apps.get(pkg) or credentials.get("app_id")`）
- qq 的 app_id **不在页面收集**：来自 `family/apps.py → env_bridge`（示例应用=<DEMO-YYB-APPID>（示例，实际值见 family/apps.py））
- **前置子步骤（2026-11-24 用户实操细化+三图，图用途已与用户确认）**：
  1. **主账号**登录管理中心，申请开通 **API 发布接口**：头像菜单 →「**账户管理**」→ 左侧菜单「**API发布接口**」→「API接口申请」页面下方复制 **access_secret**（32 hex，页面字段名就叫 access_secret）
     📷 YYB-03 ![应用宝API发布接口 access_secret](../tools/assets/credential-guide/yyb-03-api-publish-secret.png)（头像菜单入口：📷 YYB-02 ![头像菜单](../tools/assets/credential-guide/yyb-02-userid-menu.png)）
  2. 获取 **user_id**：同一头像菜单点「UserID」旁**复制**按钮 → 即 YYB_USER_ID（长数字）
  3. 在**安卓应用管理**中确认 **app_id**：应用详情「首页」tab 顶部条（纯数字）→ 注册表展示项（**不进 .env**）
     📷 YYB-01 ![应用宝首页 App ID](../tools/assets/credential-guide/yyb-01-app-id.png)
- **账号级官方实锤**（yyb-03 页面「优势」文案原文）：「只需申请一次，账号下所有应用都具备调用接口权限」——主账号申请一次全家族 App 共用
- **五概念区分（页面分列展示）**：`user_id`（账号 ID，进 .env）／`access_secret`（API 密钥，进 .env）／`app_id`（应用条目 ID，注册表不收集）／`openid`（32 位大写 hex，不收集）／`app_key`（SDK 用，不收集）
- **三图分工**：YYB-01=App ID 条／YYB-02=头像菜单（UserID 复制+账户管理入口）／YYB-03=API发布接口页（access_secret）——对应关系已与用户确认，页面不得另行解读

### 7. Apple App Store Connect（apple，FB-008 补录 2026-11-26）

| 页面字段 key | .env KEY | credentials.json 路径 | 消费点 | 格式校验 |
|---|---|---|---|---|
| `apple_issuer_id` | `APPLE_ISSUER_ID` | `apple.api_key.issuer_id` | apple.py（fastlane 底层 ES256 JWT） | UUID 格式（ASC 集成页顶部） |
| `apple_key_id` | `APPLE_KEY_ID` | `apple.api_key.key_id` | 同上 | 10 位大写字母数字（如 ZPRTFGF23P） |
| `apple_p8_path` | `APPLE_P8_PATH` | `apple.api_key.private_key_path` | 同上（`~` 展开） | 本地 .p8 路径，文件须存在 |
| `apple_app_id` | —（注册表 `stores.apple.app_id`） | `apple.apps.<pkg>`（数字 ID） | apple.py（查询/提审定位 App） | 纯数字（ASC App 页面 URL 的 id） |

- **前置子步骤（2026-11-26 用户实操+截图）**：
  1. 前提：**Account Holder 或 Admin 角色**；上架前须在 ASC 先建好 App（**API 不能新建 App**——与六安卓店结论同构）
  2. App Store Connect →「**用户和访问**」→「**集成**」→ 左侧「**App Store Connect API**」→ 选「**团队密钥**」tab
     📷 APPLE-01 ![ASC 集成页](../tools/assets/credential-guide/apple-01-integration-tab.png)
  3. 点「**生成 API 密钥**」→ 访问权限选「**App Manager**」或 Admin → 记下页面顶部的 **Issuer ID** + 该行的 **密钥 ID（Key ID）** → 点「下载 API 密钥」得 `.p8` 文件
  4. ⚠️ **.p8 只能下载一次**——立即存入 `~/.store-publisher/AuthKey_<KeyID>.p8`（本机已存：`AuthKey_ZPRTFGF23P.p8`）
- **多 App 口径**：ASC API Key 为**账号级**（issuer/key/p8 三件顶层共用），每个 App 在 `apple.apps` 下一条数字 ID 映射——与安卓六店同构
- **密钥不会过期**（页面原文），最多同时 50 个有效密钥；泄露即吊销重发
- env_bridge 宽松构建：`APPLE_KEY_ID` 缺席时跳过 apple 段（配置中途不影响安卓六店）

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
| OPPO_CLIENT_ID_BACKUP / SECRET_BACKUP | .env 备用 | **归属待确认**（服务端应用按产品创建，两对可能各属示例应用/示例应用）——确认前页面不收集、不吊销 |
| vivo MCP Bearer token | `~/.claude.json` | MCP 通道凭证，非本链路；到期 2027-01-19 另行维护 |
| GITEE_ACCESS_TOKEN | .env | 仓库操作凭证，非商店发布链路 |
| huawei/oppo/qq/vivo/honor 各 app_id/objectId | family/apps.py | 公开标识，注册表单源，页面只读展示 |

## 五、变更纪律

新增/修改任何字段：先改本表（附消费点行号证据）→ 再动 `env_bridge.py` → 最后改页面 STORES 配置。顺序不可反。页面 STORES 常量与本表不一致时，以本表为准并视为页面 bug。
