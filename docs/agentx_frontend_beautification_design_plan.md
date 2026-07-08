# AgentX 前端美化与研究体验改造指导文档

日期：2026-07-06
状态：设计与实施指导
适用范围：`frontend/` 下的 AgentX Research Workspace 前端
不包含：后端契约重写、QA Agent 重构、搜索 provider 重构、Tavily 接入、营销首页

## 1. 核心判断

AgentX 的前端不应该被美化成普通 RAGFlow 式知识库产品，也不应该做成通用聊天 UI。

AgentX 的真正产品形态应该是：

```text
深度研究运行控制台 + 证据链审计工作台 + 报告验证检查器
```

它要展示的是一条可追溯链路：

```text
Plan -> DAG Task -> Source Discovery -> Document -> Chunk -> Claim -> Citation -> Verification -> Report
```

因此，美化目标不是“更花”，而是让用户更快看懂：

- 研究为什么这样规划
- DAG 每个任务做了什么
- 搜索发现了哪些候选来源
- 本次运行真正摄取了哪些证据
- chunk 如何支持 claim
- citation 是否能回溯到 source/chunk
- red-blue verifier 发现了什么
- repair run 到底修复了什么

## 2. 当前前端现实

当前前端技术栈：

```text
React 19
Vite 8
Tailwind CSS 4
lucide-react
React Router
TanStack Query
Vitest
Playwright
```

当前核心页面：

```text
WorkspaceLayout
ResearchFlowPage
ResearchRunListPage
ResearchRunDetailPage
ReportListPage
ReportVersionPage
SourcePanelPage
VerificationListPage
VerificationDetailPage
WorkspaceQAPage
WorkspaceHistoryPage
WorkspaceSettingsPage
PlanCoveragePage
```

当前最重要的改造入口是：

```text
frontend/src/pages/ResearchRunDetailPage.tsx
```

原因：

- 后端深度研究能力主要都汇聚到 run detail read model
- coverage、DAG、source、evidence、verification、repair 都围绕 run 展开
- demo 用户最需要在这里理解 AgentX 和普通 RAG 的差异

### 2.1 RAGFlow 的启发与边界

RAGFlow 对 AgentX 有参考价值，但不能直接照搬。

可借鉴的部分：

- 数据集/文档处理过程的可视化反馈：上传、解析、chunk、索引、失败原因要可见。
- 表格密度和批量操作：source、document、chunk 这类高频对象适合紧凑表格，而不是大卡片堆叠。
- 状态驱动的微动效：进度、处理中、失败、完成要通过轻量状态变化表达。
- 右侧详情抽屉：用户在列表里点击对象后，不应丢失当前位置。
- 文档预览和 chunk 预览：证据文本要能直接检查，不要只展示 ID。

不能照搬的部分：

- RAGFlow 的核心产品是 dataset / knowledge base / chat app，AgentX 的核心产品是 research run / evidence graph / verifier。
- AgentX 不能把搜索发现的网页全部自动做成长期资料库，否则会污染 Workspace Sources。
- AgentX 的关键对象不是单一 document，而是 `coverage -> task -> source -> chunk -> claim -> citation -> verification` 链路。
- AgentX 的 UI 不能只优化上传和聊天入口，必须优先优化运行审计和证据追溯。
- AgentX 不应该用“看起来像实时”的假步骤掩盖后端没有返回的 trace。

结论：

```text
借鉴 RAGFlow 的高密度工作台、状态反馈、抽屉交互和文档预览；
不照搬 RAGFlow 的知识库中心模型。
AgentX 的中心对象必须是 Research Run。
```

### 2.2 页面优先级

| 优先级 | 页面 | 原因 | 改造深度 |
| --- | --- | --- | --- |
| P0 | ResearchRunDetailPage | AgentX 深度研究能力的总入口 | 深拆组件、重做信息架构 |
| P0 | ReportVersionPage | 报告可信度和 citation 回溯入口 | 增强证据检查器 |
| P0 | SourcePanelPage | source 概念最容易混乱 | 明确 Workspace Sources 边界 |
| P1 | VerificationDetailPage | Red-Blue verifier 价值展示 | 审计化展示 |
| P1 | ResearchFlowPage | 启动配置和运行状态 | 分组表单和状态条 |
| P1 | ResearchRunListPage | 运行历史检索 | 增强筛选和摘要 |
| P2 | WorkspaceHistoryPage | 系统行为回放 | 统一 timeline |
| P2 | WorkspaceSettingsPage | 模型和配置入口 | 降低配置噪音 |
| P2 | WorkspaceQAPage | 后续 QA 能力入口 | 暂不作为本轮重点 |
| P3 | PlanCoveragePage | 高级规划工具 | 降级为专家入口 |

## 3. 设计原则

### 3.1 做什么

- 用更清楚的信息架构组织深度研究过程
- 用一致的 panel、tab、badge、table、drawer 组件降低视觉噪音
- 用图和关系视图表达 source/chunk/claim/citation 的链路
- 用状态和进度反馈展示研究运行的真实过程
- 用可点击的证据抽屉减少页面跳转
- 用紧凑专业的设计展示高密度信息

### 3.2 不做什么

- 不做营销 landing page
- 不做大面积渐变背景
- 不做装饰性 orb、粒子、无意义动画
- 不把所有东西都做成大卡片
- 不用单一紫色、蓝紫色、深蓝灰、米色、棕橙色主题覆盖全站
- 不为了美化隐藏证据链细节
- 不强行把 AgentX 改成普通知识库 QA 产品
- 不为了图形化一次性引入复杂大框架

## 4. 视觉基调

推荐风格：

```text
专业
克制
高密度
可审计
偏工程控制台
偏研究工作台
```

基础规则：

- 背景使用浅中性色
- 面板使用白底、细边框、轻阴影
- 圆角控制在 6-8px
- 页面标题保持克制，不使用 hero 级字体
- 表格、列表、badge、tabs 要统一密度
- 状态色只表达语义，不做装饰

状态色建议：

```text
success: completed, covered, verified, supported
warning: partial, stale, insufficient, needs_review
danger: failed, contradicted, blocked
info: running, discovered, processing
neutral: skipped, not_applicable, archived
```

### 4.1 设计 Token 建议

先使用 Tailwind class 落地，不必引入完整主题系统。核心是统一规则。

```text
page background: gray-50 / zinc-50
panel background: white
panel border: gray-200
panel shadow: shadow-sm only
primary text: gray-950
secondary text: gray-600
muted text: gray-500
divider: gray-200
focus ring: blue-500/30
radius: rounded-lg, max 8px
compact radius: rounded-md
```

布局密度：

```text
page padding desktop: 24px
page padding mobile: 16px
panel padding: 16px
toolbar height: 40px
input height: 36-40px
icon button: 32-36px
table row: 44-52px
badge height: 20-24px
```

字体层级：

```text
page title: text-2xl font-semibold
section title: text-sm/text-base font-semibold
metric value: text-xl font-semibold
body: text-sm
table: text-xs/text-sm
metadata: text-xs
```

注意：

- 不使用 viewport width 动态缩放字体。
- 不使用负 letter spacing。
- 不用大面积单色主题覆盖全站。
- 颜色必须服务于状态、层级和可读性。

## 5. 信息架构目标

Run Detail 页面应重构为研究检查器，而不是一页堆满 JSON 和表格。

目标结构：

```text
ResearchRunDetail
├── RunHeader
├── RunHealthSummary
├── RunInspectorTabs
├── OverviewPanel
├── PlanPanel
├── DagPanel
├── DiscoveryPanel
├── RunSourcesPanel
├── EvidenceGraphPanel
├── ClaimsPanel
├── CitationsPanel
├── VerificationPanel
├── RepairPanel
├── ArtifactsPanel
├── EvidenceDrawer
└── ProcessLogDrawer
```

推荐 tab：

```text
Overview
Plan
DAG
Discovery
Run Sources
Evidence Graph
Claims
Citations
Verification
Repair
Artifacts
Events
```

每个 tab 只回答一个主要问题：

| Tab | 需要回答的问题 |
| --- | --- |
| Overview | 这次 run 健康吗，完整吗，值得信任吗？ |
| Plan | 系统原计划研究哪些 coverage？ |
| DAG | 研究如何被拆成任务并执行？ |
| Discovery | 搜索阶段发现了哪些候选来源，为什么采纳或拒绝？ |
| Run Sources | 本次运行真正摄取并进入 evidence.db 的来源是什么？ |
| Evidence Graph | source、chunk、task、claim、citation 如何连接？ |
| Claims | 哪些 claim 被支持、证据不足或存在矛盾？ |
| Citations | 报告 citation 是否能解析到真实证据？ |
| Verification | red-blue verifier 的审计结论是什么？ |
| Repair | child run 或 rerun 修复了什么？ |
| Artifacts | 该 profile 需要的 artifacts 是否存在？ |
| Events | 运行过程事件和日志是什么？ |

## 6. 页面级改造方案

### 6.1 WorkspaceLayout

目标：让工作区导航更像研究控制台。

建议：

- 保留左侧导航
- 图标继续使用 `lucide-react`
- nav active 状态统一使用深色背景
- workspace id 需要可复制或至少完整查看
- 移动端导航保持横向滚动或折叠

不建议：

- 不做复杂二级菜单
- 不把所有高级能力塞进左侧导航
- 不新增装饰性 branding 区块

### 6.2 ResearchFlowPage

目标：让用户能清楚启动一次深度研究。

应该突出：

- research question
- depth/profile/review/source scope/model route
- uploaded sources 是否参与
- run config 是否会触发 verified/full 能力
- 当前 session 状态

可优化：

- 用分组表单替代长表单
- 用 status strip 展示运行阶段
- 用 process timeline 展示正在发生的事情
- 对高成本配置给出明确但不打扰的提示

### 6.3 ResearchRunListPage

目标：让用户快速找到 run，并判断哪次 run 值得打开。

列表应显示：

```text
status
profile
question/title
created_at
duration
sources/chunks/claims/citations
verification status
report status
parent/child relation
```

筛选建议：

```text
status
profile
has report
has verification
root/child
failed/stale
```

### 6.4 ResearchRunDetailPage

这是第一优先级。

顶部 summary 应包括：

```text
Run title/question
Status
RAG profile
Depth
Review mode
Source scope
Started/finished
Duration
Root/child relation
Open report
Open research flow
Rerun/repair actions
```

核心 metric strip：

```text
Coverage items
DAG tasks
Run sources
Chunks
Claims
Citations
Graph edges
Verifier findings
Artifacts
```

健康摘要：

```text
Artifact Contract: pass / warning / fail / not_applicable
Evidence Graph: connected / partial / missing
Coverage: complete / partial / missing
Source Lifecycle: live / rebuilt / mixed
Report Baseline: fresh / stale / missing
Repair: not_needed / available / child_exists
```

注意：

- Overview 不应该显示所有 raw artifacts
- raw JSON 应放在 Artifacts 或调试区域
- 用户第一眼要看到“这次研究是否可信”

### 6.5 ReportVersionPage

目标：报告阅读和证据追溯并重。

建议布局：

```text
左侧：报告正文
右侧：证据 / citation / claim inspector
底部或抽屉：follow-up / verifier / report lineage
```

必须改进的点：

- citation marker 可点击
- 点击 citation 后打开证据抽屉
- 报告版本需要显示 source/chunk/claim 绑定状态
- stale report 要明确提示

### 6.6 SourcePanelPage

目标：只管理长期 workspace sources，不混淆 run evidence。

建议明确区分：

```text
Workspace Sources: 用户确认保存的长期资料库
Run Sources: 某次研究运行的临时证据来源
Discovered Sources: 搜索阶段发现的候选来源
```

SourcePanelPage 只承担 Workspace Sources 管理职责：

- upload
- delete
- metadata
- ingestion status
- chunks
- usage history
- trusted reusable source 标记

不要把一次 deep run 中所有网页自动塞进这里。

### 6.7 Verification Pages

目标：像审计报告，不像 JSON dump。

列表页显示：

```text
verification run
root run
status
claims checked
supported
insufficient
contradicted
active search used
iterative retrieval used
created_at
```

详情页显示：

```text
summary
per-claim audit
red finding
blue response
final status
evidence used
suggested repair
raw artifact fallback
```

## 7. 三层 Source 生命周期设计

前端必须把 source 分成三层，不要继续混成一个概念。

### 7.1 Discovered Sources

搜索阶段发现的候选来源。

来源包括：

```text
web search result
direct fetch URL
active search 新链接
iterative retrieval 扩展链接
workspace source 命中
memory 命中
```

显示字段：

```text
query
provider/source route
rank/score
title
domain
snippet
triggered by task/claim/coverage
fetch status
decision
decision reason
```

### 7.2 Run Evidence Sources

本次 run 已经摄取、解析、chunk，并用于证据链的来源。

显示字段：

```text
document id
title
domain
origin
source family
chunk count
used by tasks
used by coverage
used by claims
citation count
quality score
retrieval route
parse status
external/workspace
promotion status
```

### 7.3 Workspace Sources

用户确认保存、长期可复用、可管理的资料库。

来源进入规则：

```text
用户手动上传
用户从 Run Sources 手动 promote
promote all cited
promote verified
promote official/academic
```

默认规则：

```text
网络搜索结果默认只进入 Run Evidence Sources，不自动污染 Workspace Sources。
```

## 8. Evidence Graph 设计

Evidence Graph 是 AgentX 前端最重要的 demo 面。

目标路径：

```text
source -> document -> chunk -> task -> coverage -> claim -> citation -> report
```

节点类型：

```text
source
document
chunk
task
coverage
claim
citation
verification finding
repair child run
```

交互：

- 点击 source，高亮它支持的 chunk/claim/citation
- 点击 chunk，打开 Evidence Drawer
- 点击 claim，显示支持、反驳、证据不足
- 点击 citation，显示报告上下文和解析结果
- 点击 verification finding，跳到对应 claim

筛选：

```text
only cited
only verified
only contradictions
only selected writer evidence
coverage id
task id
source origin
claim status
```

技术建议：

- 第一阶段不要马上引入图依赖，先把 graph data 映射和列表关系做好
- 真正做交互图时优先考虑 `@xyflow/react`
- 节点很多时要限制默认展示，只显示 selected path 或 cited path

## 9. Evidence Drawer 设计

Evidence Drawer 应作为全局证据检查器。

打开入口：

```text
Run Sources
Evidence Graph
Claims
Citations
DAG Tasks
Verification Findings
Report citation marker
```

内容结构：

```text
Source metadata
Document metadata
Chunk text
Used by tasks
Used by coverage
Used by claims
Used by citations
Verifier status
Promotion action
Raw refs fallback
```

设计要求：

- 抽屉不应该只是 raw JSON
- chunk text 必须可读
- claim/citation 关系必须可点击
- 当前页上下文不能丢失

## 10. 动态效果设计

动态效果只用于状态理解，不用于装饰。

允许：

- loading skeleton
- drawer slide-in
- timeline event fade-in
- graph hover highlight
- status badge transition
- running 状态轻微 pulse
- 新增事件行短暂高亮

禁止：

- 背景粒子
- 大面积渐变动画
- 无意义 bounce
- 导致布局跳动的动画
- 遮挡表格或证据文本的动画

## 11. 组件建设顺序

第一批共享组件：

```text
Button
IconButton
StatusBadge
MetricCard
SectionCard
Toolbar
InspectorTabs
DataTable
FilterBar
EmptyState
LoadingSkeleton
Drawer
TimelineItem
RelationChip
```

已存在或应复用的文件：

```text
frontend/src/shared/ui/LoadingState.tsx
frontend/src/shared/ui/EmptyState.tsx
frontend/src/shared/ui/ErrorState.tsx
frontend/src/shared/ui/PageHeader.tsx
frontend/src/shared/ui/AuditPanel.tsx
frontend/src/shared/ui/ProcessStatus.tsx
frontend/src/shared/ui/Primitives.tsx
frontend/src/widgets/EvidenceDrawer/EvidenceDrawer.tsx
```

规则：

- 优先扩展 `shared/ui`
- 不要在每个页面复制按钮、badge、panel class
- 页面组件只负责编排，不负责发明视觉系统
- table/list 的空态、错误态、加载态统一

### 11.1 共享组件行为规范

`ActionButton` / `IconButton`：

- 只承载明确动作。
- destructive 动作必须有确认态。
- loading 时禁用重复点击。
- 图标优先使用 `lucide-react`。
- 图标按钮必须有 `aria-label` 或 tooltip。

`SectionCard`：

- 只用于一个明确的信息区块。
- 不要 card 套 card。
- header 区域包含 title、description、action slot。
- body 内部允许 table、list、metric grid、empty state。

`MetricCard`：

- 只展示少量关键数字。
- 数字必须有语义标签。
- unknown / unavailable 不能显示成 0，除非后端明确返回 0。
- metric 颜色只表示状态，不表示装饰。

`InspectorTabs`：

- tab 数量多时允许横向滚动。
- 当前 tab 状态必须可见。
- 不要在 tab label 里塞长句。
- 每个 tab 只解决一个主题。

`EvidenceDrawer`：

- 抽屉宽度应适合读 chunk 文本。
- 打开后不丢失当前页面筛选和滚动上下文。
- 支持从 source、chunk、claim、citation、verification finding 多入口打开。
- 缺失字段要显示 unavailable，不要静默消失。

`DataTable`：

- 高密度对象优先用 table。
- 长 URL、长 ID、长标题必须换行或截断并可复制。
- 每行 key 必须是复合业务关系 key，不能只用 `document_id`。
- 空表必须说明是“无数据”“profile 不适用”还是“后端未返回”。

### 11.2 数据状态表达规范

前端状态必须区分以下情况：

| 状态 | UI 文案方向 | 不应怎么显示 |
| --- | --- | --- |
| `0` | 明确没有 | 不要显示 unknown |
| `null/undefined` | unknown / unavailable | 不要显示 0 |
| profile 不适用 | not applicable | 不要显示 failed |
| artifact 缺失但可回退 | warning / fallback | 不要显示 hard fail |
| verified full 必需 artifact 缺失 | failed | 不要降级成 warning |
| 后端还在处理 | processing / running | 不要假装完成 |
| API 报错 | error + retry | 不要只空白 |

这条规则对 AgentX 很重要，因为 Lite / Standard / Full / Verified Full 的 trace 完整性不同。UI 必须知道“不适用”和“失败”不是一回事。

### 11.3 设计走查清单

每做一个页面或 panel，都必须检查：

- 是否回答了一个清楚的问题。
- 是否混淆了 Discovered Sources、Run Sources、Workspace Sources。
- 是否把后端没有返回的数据伪装成已有数据。
- 是否把 warning 显示成 failure。
- 是否把 `unknown` 显示成 `0`。
- 是否有长文本溢出。
- 是否有重复 React key。
- 是否在移动端横向撑爆。
- 是否保留原有用户动作。
- 是否有对应 test 或手工验收记录。

## 12. 分阶段执行计划

### Phase 1: 视觉基础统一

目标：不改变数据、不改变 API，只改善一致性。

任务：

- 统一按钮、badge、panel、tab、metric card
- 统一页面 spacing
- 统一 loading/empty/error
- 修复移动端 overflow
- 修复长 ID、长 URL、长标题的换行
- 统一状态颜色

验收：

- `npm run typecheck` 通过
- `npm run test` 通过或说明失败原因
- Run Detail、Report Detail、Source Panel 不出现明显文本溢出
- 不引入 API contract 变化

### Phase 2: Run Detail 拆分

目标：把最大页面拆成可维护的 inspector panel。

建议拆分：

```text
RunHeader.tsx
RunOverviewPanel.tsx
RunLineagePanel.tsx
RunCoveragePanel.tsx
RunDagPanel.tsx
RunDiscoveryPanel.tsx
RunSourcesPanel.tsx
RunEvidenceGraphPanel.tsx
RunClaimsPanel.tsx
RunCitationsPanel.tsx
RunVerificationPanel.tsx
RunRepairPanel.tsx
RunArtifactsPanel.tsx
```

验收：

- 页面行为和拆分前一致
- tab 状态不丢
- rerun/promote/report generation 按钮仍可用
- DRB-69 的 run detail 可正常打开

### Phase 3: Source Lifecycle Workbench

目标：把 discovered/run/workspace 三层 source 讲清楚。

任务：

- Discovery table 增加 decision/status 解释
- Run Sources 增加 promote queue
- Source detail 增加 lifecycle strip
- Workspace Sources 明确只放长期资料

验收：

- 用户能看出“发现过”和“摄取过”的区别
- 用户能看出“run evidence”和“workspace source”的区别
- promote 操作不会误导用户以为所有网页都自动进资料库

### Phase 4: Evidence Graph 可视化

目标：形成 AgentX 最强展示页面。

任务：

- 定义 graph node/edge mapper
- 引入或封装 graph renderer
- 加 selected path 模式
- 接 Evidence Drawer
- 加过滤器

验收：

- DRB-69 graph 非空
- source -> chunk -> claim -> citation 可以跟踪
- 点击节点能打开对应详情
- 大量边不会把页面撑爆

### Phase 5: Verification 与 Repair 抛光

目标：让 verifier 和 rerun 的价值可见。

任务：

- verification summary cards
- per-claim audit rows
- red/blue/final status 清楚分层
- repair parent-child diff
- report freshness/staleness badge

验收：

- verified full 的严格链路清楚
- lite/standard profile 不被错误显示为失败
- child run 的新增 source/chunk/claim/citation 可解释

### Phase 6: 轻量动效

目标：提升状态感，不制造噪音。

任务：

- timeline fade-in
- drawer transition
- graph hover transition
- status transition
- skeleton loading

验收：

- 无 layout shift
- 无遮挡
- 移动端可用
- 动效可关闭或足够克制

### Phase 7: 跨页面一致性收尾

目标：避免 Run Detail 变好看，但其他页面仍像不同产品。

任务：

- ResearchRunListPage 使用同一套 status badge、metric、filter bar。
- ReportVersionPage 使用同一套 citation/evidence drawer。
- SourcePanelPage 使用同一套 lifecycle strip 和 ingestion status。
- VerificationListPage 与 VerificationDetailPage 使用同一套 audit summary。
- WorkspaceHistoryPage 使用统一 timeline item。
- WorkspaceSettingsPage 保持表单密度和按钮规范一致。

验收：

- 用户在不同页面看到同类对象时，字段名称和状态含义一致。
- 同一个 run/report/source/verification 的链接能互相跳转。
- 视觉风格不割裂。

### Phase 8: Demo polish

目标：让真实演示路径稳定、清楚、可解释。

固定 demo 路径：

```text
Research Flow -> Run Detail -> Evidence Graph -> Report -> Verification -> Sources
```

需要准备：

- 一个真实 DRB-69 run。
- 一个可打开的 report version。
- 至少一个 citation 能回溯到 source/chunk。
- 至少一个 source lifecycle 例子能说明 discovered/run/workspace 的区别。
- 如果 verified trace 不完整，UI 要解释是 profile/数据原因，而不是显示假通过。

验收：

- 演示者不需要打开 raw JSON 也能讲清楚 AgentX 的研究链路。
- 用户能在 3 分钟内理解“AgentX 比普通 RAG 多了什么”。
- 所有关键链接可点击，页面无明显报错。

## 13. 真实验收清单

每个阶段至少验证：

```text
npm run typecheck
npm run test
打开 workspace 首页
打开 Research Flow
打开 DRB-69 Run Detail
打开 DRB-69 Report Version
打开 Sources
打开 Verifier
检查移动端宽度
检查长 URL/长 ID/长标题
检查 loading/empty/error
```

建议使用 DRB-69 作为固定真实样例：

```text
workspace: 019f1690-3b6b-75fd-8e7d-3025a9b1f73f
run: 019f302f-b5a9-7f28-969a-b5d21b43abf2
```

真实页面路径：

```text
http://127.0.0.1:5173/workspaces/019f1690-3b6b-75fd-8e7d-3025a9b1f73f/runs/019f302f-b5a9-7f28-969a-b5d21b43abf2
```

注意：

- 只做视觉验收时，不要跑会创建新 run 的 E2E
- 涉及 rerun、verification、promote、delete 的测试必须确认副作用
- 对真实 DB 的修改要单独记录

## 14. 风险与边界

### 14.1 最大风险

- 把美化做成纯装饰，反而看不懂研究链路
- Run Detail 越改越大，没有拆分
- Source 概念继续混乱
- Verified Full、Lite、Standard 的验收状态被 UI 错误解释
- graph 默认展示太多节点，导致不可读
- 前端把后端不存在的实时能力伪装成已接入

### 14.2 处理原则

- 数据契约不清楚时，先显示 “unknown / unavailable / not applicable”
- 不把 warning 渲染成 failure
- 不把非 verified profile 缺少 active search trace 渲染成错误
- 不用假数据填充 demo
- 不让 UI 暗示没有完成的后端能力

## 15. 推荐第一步

第一步只做两件事：

```text
1. 建立 shared UI primitives
2. 拆分 ResearchRunDetailPage 的顶部 summary、tabs、metric、lineage、overview
```

不要第一步就做：

```text
graph 大改
动画系统
主题系统
大规模重写所有页面
QA 页面重构
后端 API 变更
```

第一步完成后的标准：

- 页面看起来更统一
- 信息层级更清楚
- 行为完全不变
- 测试通过
- 后续能继续拆 panel

## 16. 最终完成标准

前端美化完成，不是指颜色变好看，而是满足：

- 用户能在 Run Detail 看懂一次深度研究全过程
- 用户能区分 Discovered Sources、Run Sources、Workspace Sources
- 用户能从 report citation 回溯到 chunk/source
- 用户能从 claim 看到 supporting/contradicting/insufficient evidence
- 用户能理解 verifier 的 red-blue 审计结果
- 用户能理解 repair run 相比 parent run 改了什么
- 页面在真实 DRB-69 数据下可用、清楚、无明显溢出
- 没有引入假能力、假状态、假实时反馈

这才是 AgentX 前端应该达到的美化目标。
