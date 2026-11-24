# CREDENTIAL_COLLECTOR_SPEC · 引导页面步骤/交互/校验/安全规则

> **文档性质**：credential-collector 页面（`tools/credential-collector.html`）的实现规格单源。字段定义以 [CREDENTIAL_FIELD_MAPPING.md](CREDENTIAL_FIELD_MAPPING.md) 为准（本文件不重复字段表）。
> **状态**：待审核（审核通过后才编码——开发约束五.2）

## 一、开发约束（固化，编码时逐条对照）

1. 页面必须是单文件 HTML，零依赖，断网可用（`tools/credential-collector.html`）。
2. 不引入后端服务、数据库、服务器。
3. 不允许页面直接执行本地 CLI 或调用 MCP。
4. 通过生成 `.env` 与现有 `family sync-credentials` 交接。
5. 复用现有 store-publisher 和 family 的全部既有能力，不重写凭证转换/市场适配/发布逻辑。
6. 所有表单字段以 CREDENTIAL_FIELD_MAPPING.md 为单源，禁止猜测环境变量名与 JSON 字段。
7. 不得为适配页面修改现有程序接口；不得重构 store-publisher/family。
8. 禁止外部 CDN、远程脚本、任何网络请求。
9. 不用 localStorage 持久化明文凭证。
10. 生成配置前必须用户主动确认；真实凭证/Token 严禁入 Gitee；`.env` 与 `credentials.json` 保持 gitignore。
11. 页面错误信息与"复制验证命令"中不得输出明文凭证。

## 二、信息架构

```
tools/credential-collector.html（单文件）
├─ 顶部：全局进度（n/6）+ 导出按钮
├─ 总览：六店卡片网格（状态色，点击进入）
├─ 单店面板：同构四步（①开通指引 → ②填写 → ③自检 → ④完成）
└─ 导出抽屉：.env 预览（打码）→ 下载/复制 → 合并写回指引
```

## 三、单店四步规格

### ① 开通指引
- 每店拆成**有顺序的子步骤**（2-4 个），每子步骤：官方入口链接按钮 + 一句操作描述
- **图片指导**：每子步骤可挂截图（字段 `img: "guide-images/xxx.png"`，相对页面路径；截已存于 `tools/guide-images/`，页面在 `tools/` 下故相对路径 `guide-images/`）。渲染：缩略图点击放大（纯 CSS/JS 弹层，无外部库）；图片随 tools/ 目录整体拷贝
- 危险按钮警示统一样式（红色虚线框）：该店「重置/更新」类按钮警告（小米重置私钥/vivo 更新凭证——点击使旧凭证立即失效）
- 子步骤清单按 CREDENTIAL_FIELD_MAPPING.md 各店「前置子步骤」节逐字实现（含 📷 图片引用一一对应）
- 教训框（⚠️ 样式）：该店实弹教训原文（映射表各店教训行），常显不折叠

### ② 填写表单
- 字段分组渲染：每组=该店一个凭证体系（六店各一组；小米含 cer 路径共 3 字段）
- 校验时机：input 即时 + blur 复核 + 进入③前整组复验
- 校验规则 = 映射表「格式校验」列正则；错误文案模板：「格式应为 XX（例：12345678…），你输入的是 YY 类型——<该店教训一句>」
- placeholder 用脱敏假值（映射表样例截断），**禁止放任何真实凭证**
- secret 类字段（映射表 secret=true 语义，即所有 *_SECRET/*_KEY/*_PASSWORD 值）input type=password + 显隐切换
- **小米 cer 字段特例**（映射表 §二.3）：文件选择器（`<input type=file accept=".cer,.pem">`）→ JS 读文件内容校验 PEM 头（`-----BEGIN CERTIFICATE-----`）→ ✅ 后展示「保存路径」输入框（默认预填 `~/.store-publisher/xiaomi-dev.api.public.cer`）；页面不保存文件本体，只记录用户将放置的路径

### ③ 自检清单
- 每店 2-4 条，内容=映射表教训框条目改写为问句（「我确认复制的是 API 凭证页的 19 位 client_id，不是常规页/应用详情页的 8 位 App ID」）
- 全部勾选才能进入④；返回②可改

### ④ 完成
- 状态标绿 + 进度落盘（见 §五持久化）
- 「复制本店验证命令」：只含 store 名与待验证动作描述，**不含任何凭证值**
- 返回总览

## 四、总览与导出

### 总览卡片
- 状态机：`未开始(灰) → 进行中(蓝：有输入但未完成) → 待确认(黄：填完但③未勾完) → 完成(绿)`
- 卡片显示：店名 / 已填字段数÷总字段数 / 断点续填（点卡片回到上次步骤）

### 导出（用户主动确认后）
- 前置条件：≥1 店绿；存在黄店时弹确认「以下店未完成自检：…」
- 预览：.env 文本，值打码（前 4 后 4 字符，中间 `…`），点击单值揭示
- **合并写回语义**（映射文档 §三）：下载完整 .env 或复制文本；若 `~/.store-publisher/.env` 已存在，页面展示「合并指引」——按 KEY 逐行替换对应值、其余行（注释/额外 KEY）原样保留。页面不直接写文件系统（file:// 无权限），由用户粘贴/替换或配合 AI 执行
- 导出成功提示三连：`family sync-credentials` → `appstore validate --credentials config/credentials.json` → `family status`

### 导入（回流）
- 「导入 .env」：粘贴或选择文件 → 按 KEY 解析回填表单（进度自动推进到对应状态）
- 解析规则同 `family/env_bridge.py: load_env`（`#` 注释、`KEY=VALUE`、strip）

## 五、持久化与安全

| 数据 | 存储 | 理由 |
|---|---|---|
| 进度状态、已勾自检项、公开标识 | localStorage | 断点续填 |
| 凭证字段值 | **sessionStorage** | 关浏览器即清；刷新保留 |
| 持久凭证 | 只在导出的 .env（用户落盘到 `~/.store-publisher/`） | .env 是持久层，页面是编辑器 |

- 页面顶部常驻提示：「凭证仅存本页会话，关闭浏览器即清——请及时导出 .env」
- 零网络请求：无 CDN、无字体、无统计（file:// 协议离线自证）
- 错误提示脱敏：任何校验失败信息只引用字段 label，不回显值

## 六、数据驱动结构（STORES 常量骨架）

```javascript
const STORES = [{
  id: "oppo",                 // 映射表 §二.4
  name: "OPPO 开放平台",
  guide: { url: "...", steps: ["管理中心 → 我的API", "创建服务端应用", "复制 client_id + secret"],
           lessons: ["8位数字是 app_id 不是凭证…"] },
  fields: [ /* key/label/envKey/jsonPath/pattern/secret/placeholder——逐字段对应映射表 */ ],
  checks: [ /* 自检问句 */ ],
}]
```

新增店铺=在 STORES 加一段 + 映射表加节，两处同步（映射表先行）。

## 七、验收口径（概要，细则见 CREDENTIAL_COLLECTOR_TEST.md）

字段匹配、.env 可被 `family sync-credentials` 消费、不破坏其他市场配置、敏感信息不入 Gitee、现有 publish 链路零影响、离线可运行。
