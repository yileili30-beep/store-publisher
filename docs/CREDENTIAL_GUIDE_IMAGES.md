# CREDENTIAL_GUIDE_IMAGES · 凭证引导图片资产索引

> **文档性质**：`tools/assets/credential-guide/` 全部图片资产的唯一索引。页面（credential-collector.html）引用图片、FIELD_MAPPING 步骤挂图，均以本表为单源。
> **命名规则**：`<市场缩写>-<两位序号>-<用途>.png`；市场缩写 HW/HONOR/MI/OPPO/VIVO/YYB；序号按操作顺序递增；文件名禁止使用 Image.png 等无意义名称。
> **脱敏要求**：入仓前必须打码真实密钥/Token/userID/账号名/主体名等敏感信息；新图入仓先过本表"标注说明"核对脱敏点。
> **变更纪律**（任务书 §七）：先更新图片文件 → 更新本索引 → 更新 FIELD_MAPPING 步骤引用 → 更新 SPEC → 更新 TEST。不得反向。

## 索引表

| 图片编号 | 市场 | 步骤 | 文件名 | 操作说明 | 标注说明（脱敏点/突出位） | 来源 | 更新日期 |
|---|---|---|---|---|---|---|---|
| HW-01 | 华为 | S2 进入 API 凭证页 | `hw-01-api-credentials.png` | HarmonyOS 开发者中心 → 顶部「开发者管理」→ 左侧「凭证」（ID、证书和 Profile 组下）→ 顶部「开发者级凭证」tab → 页面下方「API客户端凭证」区块（⚠️ 非上方「服务账号凭证」） | 红框：开发者管理 / 凭证 / 开发者级凭证 / API客户端凭证；账号名、凭证名称、凭证ID、密钥、创建时间已打码 | 官方管理中心截图（用户实操） | 2026-11-24 |
| HW-02 | 华为 | S3 创建 API 客户端凭证 | `hw-02-create-client-admin.png` | 「创建API客户端凭证」表单：凭证名称自定义 + **角色勾选「管理员」** → 右上「确认」 | 红框：开发者级凭证 tab / 角色列「管理员」；左侧栏与账号信息已打码 | 官方管理中心截图（用户实操） | 2026-11-24 |
| HONOR-01 | 荣耀 | S2 申请凭证并复制 | `honor-01-apply-credential.png` | 管理中心 → 左侧「开放能力」→「凭证」→「API密钥」tab → 右上「申请凭证」→ **同一列表 Client_id 与密钥两列并列**，分别复制 | 红框：开放能力/凭证菜单、右上「申请凭证」按钮、「密钥」列复制按钮；密钥值、业务范围、时间已打码 | 官方管理中心截图（用户实操） | 2026-11-24 |
| MI-01 | 小米 | S2-S3 获取公钥/私钥 | `mi-01-auto-publish-keys.png` | 管理中心 →「自动发布接口」页：「获取公钥」下载 cer 保存；「获取私钥」区复制私钥串；**「重置私钥」勿点**（红 X 标注） | 红框：自动发布接口菜单项/获取公钥/获取私钥；红 X：重置私钥按钮；公钥文件名、私钥串、左侧菜单名已打码；页面注释三条规则可见（未获取=登录密码/已获取=私钥串/重置以最新为准） | 官方管理中心截图（用户实操） | 2026-11-24 |
| OPPO-01 | OPPO | S1 进入我的API | `oppo-01-my-api-entry.png` | 管理中心首页 →「应用分发」tab →「API接入」区块 →「我的API」卡片点入 | 红框：管理中心首页/应用分发/我的API卡片+箭头；顶栏账号、卡片内容已打码 | 官方管理中心截图（用户实操） | 2026-11-24 |
| OPPO-02 | OPPO | S2 复制 client_id/secret | `oppo-02-server-app-dialog.png` | 「我的API」→ 面包屑「API服务 → 服务端应用 → <产品下拉>」→ 弹窗切「服务端应用」tab → 列表复制 client_id / client_secret；没有则左下「新建应用+」 | 红框：产品下拉（示例应用）/「服务端应用」tab/「新建应用+」；名称、client_id、client_secret、客户端应用列已打码 | 官方管理中心截图（用户实操） | 2026-11-24 |
| VIVO-01 | vivo | S2 复制 access_key/secret | `vivo-01-api-management.png` | 管理中心 →「账号管理」→「api管理」→「您已获得api接口能力」页复制 access_key / access_secret；**「更新」=重置凭证勿随手点** | 红框：api管理菜单/access_key+access_secret 显示区；key/secret 值已打码；「更新」按钮可见 | 官方管理中心截图（用户实操） | 2026-11-24 |
| YYB-01 | 应用宝 | S3 确认 app_id | `yyb-01-app-id.png` | 应用详情「首页」tab 顶部条：App ID（纯数字）/ App Key / 包名 / 最新版本 | 红框：App ID + App Key 条；App ID/Key 值、包名、站内信、账号已打码 | 官方管理中心截图（用户实操） | 2026-11-24 |
| YYB-02 | 应用宝 | S2 复制 UserID | `yyb-02-userid-menu.png` | 平台任意页右上角**头像悬停菜单**：「UserID」旁点**复制**；「账户管理」为 S1 入口 | 红框：UserID / 账户管理；OpenID/UserID 值、账号名已打码 | 官方管理中心截图（用户实操） | 2026-11-24 |
| YYB-03 | 应用宝 | S1 开通 API 发布接口 | `yyb-03-api-publish-secret.png` | 头像菜单 →「账户管理」→ 左侧菜单「**API发布接口**」→「API接口申请」页面下方复制 **access_secret**；页面文案实锤「只需申请一次，账号下所有应用都具备调用接口权限」 | 红框：左侧「API发布接口」菜单/页面下方 access_secret；secret 值已打码 | 官方管理中心截图（用户实操） | 2026-11-24 |

## 使用规则

1. 页面引用路径（HTML 位于 `tools/credential-collector.html`）：`assets/credential-guide/<文件名>`（相对路径，file:// 下可用）
2. 文档引用路径（本文档与 FIELD_MAPPING 位于 `docs/`）：`../tools/assets/credential-guide/<文件名>`
3. 新增图片：截图打码 → 按命名规则落文件 → 本表加行 → FIELD_MAPPING 对应步骤挂 📷 → SPEC/TEST 涉及处同步
4. 页面渲染要求：缩略图 + 点击放大（纯 CSS/JS）；**图片缺失/加载失败时该子步骤显示"图片暂缺：请参照文字步骤"提示，不阻塞流程**
| APPLE-01 | Apple | S2 进入 ASC API 页 | `apple-01-integration-tab.png` | App Store Connect →「用户和访问」→「集成」→「App Store Connect API」→「团队密钥」tab →「生成 API 密钥」 | 红框：用户和访问/集成/ASC API/团队密钥/生成按钮；账号名已打码 | 官方管理中心截图（用户实操） | 2026-11-26 |
