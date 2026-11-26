# store-publisher 分阶段实施路线图

**版本：** V1.0-Draft
**日期：** 2026-11-26
**配套：** 需求基线 REQUIREMENTS_BASELINE_V1.0.md / 数据模型 MODEL_DESIGN_V1.0.md / 架构 ARCHITECTURE_V1.0.md

## 1. 实施原则
先梳理现状再改码；先定数据模型再扩页面；优先复用上游；不重写 Apple 与六店适配器；每批独立实施/测试/验收；高风险操作人工确认；每批实施前出修改计划；实施后回归与差异审查。

## 2. 实施批次

### Phase 0：审计补证与技术基线（✅ 2026-11-26 完成）
核实结论见 docs/MODEL_ROADMAP_AUDIT.md + Phase 0-A 补证报告（会话交付）：
- family status 未含 Apple（doctor 已含）——一行级扩展
- collector 页面零 Apple 段（文档层已备）；Apple 拒绝详情（AdA）未实现待验证
- 看板=HTTP 服务+文件读写、不调 CLI、共享 credentials/catalog、防呆范本可复用
- catalog 单包扁平模型；Apple 状态不持久化（查询即所得）
- 验证范围：API 认证+读取全实弹；上传/提交/真实审核未发生（待 1.9.2 窗口）

### Phase 1：核心数据模型与兼容层（P0，依赖 Phase 0）
设计 Product/PlatformApp/StoreApp/CredentialAccount 引用/Artifact/ReleaseTask/ReleaseItem/ReviewEvent/PublishEvent（MODEL_DESIGN_V1.0.md 九实体）；旧 catalog 兼容读取；迁移与回滚机制。
验收：能表达 Android+iOS 应用/一产品多市场/多构建产物/一任务多市场子任务；不破坏旧配置；有 JSON Schema 与样例；有迁移测试。

### Phase 2：凭证中心完善（P1，依赖 Phase 0）
六店引导填写完善+**Apple 三要素引导**+教程填写同页+格式检查+凭证同步+Doctor 可视化+状态分类+脱敏与日志安全检查。
验收：七平台字段与 CLI 映射一致；Apple 私钥不进浏览器持久化；不输出真实凭证；Doctor 区分认证失败/权限不足/网络异常；页面不直接调 CLI 或市场 API。

### Phase 3：构建产物与市场映射（P1，依赖 Phase 1）
Android 扫描/渠道自动识别/包名版本校验/ABI/多产物列表/市场映射/iOS ASC Build 列表/Build 关联。
验收：一应用多 APK/AAB；不同市场不同产物；产物复用；应用宝双 ABI 可表达；iOS Build 无需本地 IPA；错误映射不进正式发布。

### Phase 4：统一发布中心（P1，依赖 Phase 1、3）
创建任务/选市场/选产物/按市场更新说明/预检/人工确认/各市场独立执行/结果持久化/失败与重试保护。
验收：一任务多市场；独立成败；单失败不丢其他结果；未确认不执行；重试前查远端状态；原六店发布命令保持兼容。

### Phase 5：审核中心与发布历史（P1，依赖 Phase 4）
统一状态展示（原始+归一化双保留）/审核事件持久化/拒绝原因记录（含 reason_source）/审核历史/重提记录/历史详情/市场状态查询策略。
验收：状态可区分；原始+归一化同留；不支持查询的市场不显示虚假实时状态；拒绝原因带来源标识；查询失败≠审核失败。

### Phase 6：AI 自动化接入（P2，依赖 CLI 协议稳定）
CLI --json 统一/退出码语义统一/family_describe 自描述/MCP 工具设计/Skill 工作流/安装更新卸载机制/发布审批纪律/AI 操作日志。
验收：AI 先自发现再调用；参数来自机器可读 Schema；发布前必须预检；高风险人工确认；日志不泄露凭证；不自动修改用户 AI 工具目录。

### Phase 7：测试与工程质量体系（P0-P1 贯穿，与各阶段同步）
建 tests/：凭证映射/JSON Schema/CLI 参数/适配器 Mock/发布状态机/数据迁移/安全测试/CI 基础流程。
验收：核心逻辑有自动化测试；大部分回归无需真实凭证；发布相关测试不误触真实接口；CI 能跑测试与基础静态检查。

## 3. 优先级建议
Phase 0=P0（已完成）/Phase 1=P0/Phase 2-5=P1/Phase 6=P2/Phase 7=P0-P1 贯穿全程。

## 4. 暂不纳入本轮
Flutter iOS 自动构建/Xcode Archive 自动化/IPA 自动导出/签名与 Profile 自动管理/IPA 自动上传/通用构建机/云端 CI/CD。未来可建独立 ios-build 模块经明确接口提供 ASC Build。

## 5. 每批 AI Coding 实施规范
只读分析→输出方案与修改清单→说明上游改动/兼容性/安全影响→**等负责人批准**→分批修改→测试→Git diff 审查→验收报告。禁止未经批准跨阶段扩展。
