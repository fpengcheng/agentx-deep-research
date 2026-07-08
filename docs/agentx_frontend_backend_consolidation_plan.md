# AgentX 前后端整合与去冗余改造指导文档

Status: implementation guide
Date: 2026-07-05
Scope: AgentX deep research backend + Research Workspace frontend

## 0. 文档目的

本文档不是“把所有后端接口都接到前端”的清单。

本文档的目标是给 AgentX 深度研究系统制定一套可执行的前后端整合方案：

- 保留一个清晰的用户主流程：`Research -> Run -> Report -> Verification / Follow-up`。
- 把真正有价值的后端能力接到正确的前端位置。
- 移除或降级重复入口，避免 `Research`、`Plans`、`Guided Research`、`Run Detail` 互相抢职责。
- 明确哪些能力应接入，哪些应隐藏为高级/内部工具，哪些可以后续删除。
- 给出文件级改造路径、接口契约、验收标准和停止条件。

核心原则：

> 前端不应该暴露所有后端端点；前端应该暴露完整但不冗余的研究工作流。

## 1. 当前系统判断

### 1.1 后端已经具备的 AgentX 深度研究能力

当前后端已经不是原始 `open_deep_research` 示例，而是 AgentX v2 分支。核心能力包括：

- Research Flow session 编排。
- Coverage planning。
- DAG planning。
- DAG task execution。
- Full-text RAG ingestion。
- Run-scoped `evidence.db`。
- Claim-bound writer context。
- Red-Blue verifier。
- Active search / iterative retrieval trace。
- Targeted coverage rerun。
- Targeted task rerun。
- Run lineage / children。
- Report versioning。
- Report materialization。
- Report verification。
- Workspace Source Library。
- Run source promotion。
- QA / follow-up context。
- Model route resolution。

### 1.2 前端已经接上的主流程

当前前端已经接上了 AgentX 的主流程：

- `ResearchFlowPage`
  - 输入研究问题。
  - 配置 depth / review / source / model。
  - 生成并确认 coverage。
  - 生成并确认 DAG。
  - 启动 run。
  - 进入 report。
- `ResearchRunDetailPage`
  - 展示 run 状态、coverage、tasks、events、artifacts。
  - 展示 audit、discovery、run sources、evidence map。
  - 支持 run source promotion。
- `ReportVersionPage`
  - 展示 report 内容。
  - 展示 citation map / verifier summary。
  - 支持 follow-up QA。
- `SourcePanelPage`
  - 支持 workspace source 上传、URL、text 添加和摄取状态查看。
- `VerificationListPage` / `VerificationDetailPage`
  - 展示 verifier run 和 audit artifacts。

结论：

> AgentX 主链路已经不是“后端没接前端”，而是“主链路已接，但修复、审计、模型诊断、报告控制和高级入口整理还不完整”。

## 2. 当前主要矛盾

### 2.1 `Research` 和 `Plans` 重复

`Research` 已经使用底层 research-control 服务完成 plan / coverage / snapshot / run 的完整链路。

`Plans` 是更底层的手工控制台：

- plan version。
- coverage version。
- snapshot compilation。
- snapshot-to-run。

如果 `Plans` 和 `Research` 同时作为顶级入口出现，用户会不知道哪个才是标准入口。

决策：

- `Research` 是唯一普通新建研究入口。
- `Plans` 降级为 `Advanced Planning`。
- 不再从 `Runs` 页面通过 latest snapshot 启动 run。
- 不新增普通 UI 入口去做 Plan/Coverage LLM draft 生成。

### 2.2 `Guided Research` 和 `Research Flow` 重复

`GuidedResearchPage` 早期承担“向导式研究”的角色，但现在 `ResearchFlowPage` 已经覆盖：

- 问题输入。
- 配置。
- coverage review。
- DAG review。
- run。
- report。

决策：

- `ResearchFlowPage` 保留为主入口。
- `GuidedResearchPage` 暂时隐藏或仅保留兼容路由。
- 后续若没有明确差异化产品定位，应删除。

### 2.3 `Report` 和 `Run` 的修复职责混杂

报告页现在有 targeted coverage rerun 入口，但 rerun 本质上是 run 级修复动作。

决策：

- `Run Detail` 是修复中心。
- `Report Detail` 可以提示 coverage gap，但应链接到对应 run 的 Repair tab。
- Report 页负责 materialize、verify、evidence review、follow-up。

### 2.4 Source 概念混杂

网络搜索结果不应默认进入 Workspace Source Library。合理生命周期是：

```text
Discovered Sources
  -> Run Evidence Sources
  -> Report Citations / Claim Evidence
  -> Save to Workspace
```

决策：

- Candidate source、run evidence source、workspace source 三层分开。
- Run Detail 展示本次 run 的发现和证据。
- Source Library 只保存用户确认或策略 promotion 后的长期资料。

## 3. 目标信息架构

主导航只保留：

- `Research`
- `Sources`
- `QA`
- `Runs`
- `Reports`
- `Verifier`
- `History`
- `Settings`

高级/隐藏入口：

- `/advanced/plans`
- legacy `/plans`
- `guided-research/:sessionId`
- snapshot tooling
- manual snapshot-to-run

页面职责：

| 页面 | 职责 |
|---|---|
| Research | 唯一普通研究启动入口 |
| Runs | run 列表和 run 详情入口，不启动新研究 |
| Run Detail | 运行状态、任务、证据、来源、修复、contract、artifacts |
| Reports | report version 列表 |
| Report Detail | report 内容、materialize、verification、report evidence、follow-up |
| Sources | 长期 workspace sources 管理 |
| Verifier | verifier run 列表和详情 |
| Settings | workspace defaults、model matrix、model diagnostics |
| Advanced Planning | 手工 plan/coverage/snapshot 调试 |

## 4. 改造总原则

### 4.1 接入原则

后端能力只有满足以下条件才接入普通 UI：

- 对用户完成研究有直接价值。
- 能解释清楚动作作用域。
- 不和已有主流程重复。
- 有明确失败状态。
- 有可验证的 UI 结果。

### 4.2 不接入原则

以下能力不应作为普通 UI 暴露：

- 第二套 LLM plan draft。
- 第二套 LLM coverage draft。
- 手动 snapshot-to-run。
- 低层兼容 endpoint。
- 没有用户语义的原始 artifact 列表作为顶级页。

### 4.3 删除/降级原则

可以删除或降级的不是“后端能力”，而是重复的“前端入口”：

- 后端 research-control service 保留，因为 Research Flow 依赖它们。
- 前端 `Plans` 主导航删除。
- `Plans` 页面保留为 advanced。
- `Runs` 页面删除 snapshot start run。
- Report 页不承担 run repair 主入口。

## 5. 阶段实施计划

## Phase 1: 去掉重复可见入口

目标：

让普通用户只看到一个新建深度研究入口：`Research`。

前端改造：

- `frontend/src/app/layout/WorkspaceLayout.tsx`
  - 删除 `Plans` 主导航项。
  - 不增加 `Guided Research` 主导航项。
- `frontend/src/app/router.tsx`
  - 保留 `/workspaces/:workspaceId/advanced/plans`。
  - 可暂时保留 `/workspaces/:workspaceId/plans` 作为兼容隐藏路由。
  - 保留 `guided-research/:sessionId` 兼容路由，但不从主导航进入。
- `frontend/src/pages/ResearchRunListPage.tsx`
  - 删除 snapshot-based `Start Research Run`。
  - 提供 `New Research` 链接到 `/workspaces/:workspaceId/research`。
- `frontend/src/pages/PlanCoveragePage.tsx`
  - 改标题为 `Advanced Planning`。
  - 明确说明该页用于手工 planning / debugging，不是普通研究入口。

验收：

- 主导航不出现 `Plans`。
- `Runs` 页面不能从 latest snapshot 启动研究。
- 新建研究只能从 `Research` 进入。
- `/advanced/plans` 仍可访问。

## Phase 2: Run Detail 增加 Repair 中心

目标：

把 coverage rerun、task rerun、children、lineage 放到同一个 run 级修复入口。

后端接口：

```text
GET  /api/workspaces/{workspace_id}/research-runs/{run_id}/rerun-options
GET  /api/workspaces/{workspace_id}/research-runs/{run_id}/children
GET  /api/workspaces/{workspace_id}/research-runs/{run_id}/lineage
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/coverage-reruns
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/task-reruns
```

前端改造：

- `frontend/src/features/research-runs/api.ts`
  - 新增 `useRunRerunOptions`。
  - 新增 `useRunChildren`。
  - 新增 `useRunLineage`。
  - `lineage` 对 root run 404 应软失败，不阻断页面。
- `frontend/src/features/research-runs/mutations.ts`
  - 新增 `useCreateCoverageRerun`。
  - 新增 `useCreateTaskRerun`。
  - 成功后 invalidate run list/detail/children。
- `frontend/src/pages/ResearchRunDetailPage.tsx`
  - 新增 `Repair` tab。
  - 展示可 rerun 的 coverage ids。
  - 展示可 rerun 的 task ids。
  - 支持选择多个 coverage 后创建 coverage rerun。
  - 支持 row-level task rerun。
  - 展示 child runs，点击进入 child run detail。
  - child run 展示 parent/root lineage。

UI 语义：

- Coverage rerun: 重新跑某些 coverage gaps。
- Task rerun: 重新跑某些 DAG task。
- Children: 当前 run 派生出的修复 run。
- Lineage: 当前 run 的 root / parent / children 关系。

验收：

- 可以从 Run Detail 创建 coverage rerun。
- 可以从 Run Detail 创建 task rerun。
- rerun 成功后跳转或链接到 child run。
- root run 没有 lineage 不报错。
- child run 可以看到 parent/root。

## Phase 3: Run Detail 增加 Contract 与 Artifact Detail

目标：

让一个完成的 deep run 可审计、可解释、可复现。

后端接口：

```text
GET /api/model-routes/run/{run_id}
GET /api/workspaces/{workspace_id}/research-runs/{run_id}/artifacts/{artifact_id}
GET /api/workspaces/{workspace_id}/ui/research-runs/{run_id}/audit-artifacts/{artifact_key}
```

前端改造：

- `frontend/src/features/model-routes/api.ts`
  - 新增 `useRunModelRoutes(runId)`。
- `frontend/src/features/research-runs/api.ts`
  - 新增 `useRunArtifactDetail(workspaceId, runId, artifactId)`。
- `frontend/src/pages/ResearchRunDetailPage.tsx`
  - 新增 `Contract` tab。
  - Artifact 表格行可点击打开 detail drawer。
  - Audit artifact 提供 raw JSON open/download。

Contract tab 应展示：

- `rag_profile`
- depth
- review mode
- source scope
- red-blue mode
- active search / iterative retrieval 是否启用
- resolved model matrix
- route health/status
- run manifest / canonical effective config 链接

Artifact drawer 应展示：

- artifact id
- artifact type
- storage path
- content json
- content text
- created at
- missing/unavailable 状态

验收：

- DRB-69 verified/full run 可看到 resolved model routes。
- 用户能打开 run manifest / canonical effective config。
- artifact detail 能显示真实内容或明确 unavailable。
- 页面不因 artifact 缺失崩溃。

## Phase 4: Report Detail 增加 Report Controls

目标：

Report 页负责报告版本控制、物化、验证和报告级证据查看。

后端接口：

```text
POST /api/workspaces/{workspace_id}/report-versions/{report_version_id}/materialize
POST /api/workspaces/{workspace_id}/report-versions/{report_version_id}/verifications
GET  /api/workspaces/{workspace_id}/report-versions/{report_version_id}/coverage
GET  /api/workspaces/{workspace_id}/report-versions/{report_version_id}/evidence
```

前端改造：

- `frontend/src/features/reports/api.ts`
  - 新增 `useReportCoverage`。
  - 新增 `useReportEvidence`。
- `frontend/src/features/reports/mutations.ts`
  - 新增 `useMaterializeReportVersion`。
  - 新增 `useCreateReportVerification`。
- `frontend/src/pages/ReportVersionPage.tsx`
  - 如果 report queued / failed / final content 缺失，显示 `Materialize Report`。
  - 如果 report complete，显示 `Run Verification`。
  - verification mode 默认 `deterministic_lite`，高级选择可后续加。
  - 增加 report-level evidence section/drawer。
  - targeted rerun 改为链接到 Run Detail Repair，不作为 Report 页主动作。

验收：

- 可以从 Report Detail materialize queued/failed report。
- 可以从 Report Detail 创建 verification run。
- verification 出现在 Verifier 列表和详情。
- report-level evidence 能打开。
- Report 页不重复 Run Detail 的全部 evidence/source 面板。

## Phase 5: Settings 增加 Model Diagnostics

目标：

让用户在运行前确认 model matrix 可用，在运行后解释真实使用的模型。

后端接口：

```text
POST /api/models/test
POST /api/models/test-all
POST /api/model-routes/resolve
```

前端改造：

- `frontend/src/features/model-routes/api.ts`
  - 保留 `useModelRouteDefaults`。
  - 新增 resolve/test/test-all mutations。
- `frontend/src/pages/WorkspaceSettingsPage.tsx`
  - 增加 `Model Diagnostics` 区块。
  - 支持 resolve preview。
  - 支持单 route test。
  - 支持 test all。
  - 不在页面加载时自动测试。

验收：

- 用户可 preview 当前设置会解析到哪些模型。
- 用户可测试单个 route。
- 用户可 test all。
- 错误清晰展示，不会保存无效设置。

## Phase 6: Sources 增加 Delete

目标：

完成 Workspace Source Library 的基本管理闭环。

后端接口：

```text
DELETE /api/workspaces/{workspace_id}/sources/{workspace_source_id}
```

前端改造：

- `frontend/src/features/sources/mutations.ts`
  - 新增 `useDeleteWorkspaceSource`。
- `frontend/src/pages/SourcePanelPage.tsx`
  - Source detail 或 row action 增加 delete。
  - 删除前 confirmation。
  - confirmation 中展示 source name、status、chunk count。
  - 删除后刷新 source list。

验收：

- 用户能删除 workspace source。
- 删除后 Source Library 不再显示 active source。
- 历史 run evidence 不受影响。

## Phase 7: Advanced Plans 收束

目标：

保留底层 planning 工具，但不干扰普通研究流程。

改造：

- `PlanCoveragePage` 页面名固定为 `Advanced Planning`。
- 页面说明该页用于：
  - manual plan。
  - manual coverage。
  - snapshot compilation。
  - debugging lower-level research-control artifacts。
- 不新增 Plan/Coverage LLM draft 普通按钮。
- 不新增 manual snapshot-to-run 主按钮。
- 若保留相关操作，必须标注为 Advanced / Debug。

验收：

- 主导航没有 `Plans`。
- advanced route 可用。
- Research Flow 仍是默认路径。

## Phase 8: 清理与弃用

目标：

减少长期维护成本。

清理项：

- 删除未使用 placeholder page。
- 前端不再调用非 workspace-scoped compatibility endpoints。
- 标注 legacy guided research。
- 移除不再使用的 hooks/imports。
- 更新 README 或 docs 指向新的主流程。

验收：

- `rg` 确认前端不调用旧兼容 endpoint。
- `npm run typecheck` 通过。
- 相关前端测试通过。
- 主导航没有重复实验入口。

## 6. 不建议继续接的功能

### 6.1 Plan/Coverage LLM draft 普通 UI

不建议作为普通按钮接入。

原因：

- Research Flow 已经生成 coverage 和 DAG。
- 用户已经能修改和确认。
- 再在 Plans 中加一套 LLM draft，会造成“两个入口都能生成计划”的产品矛盾。

合理位置：

- future Planning Library。
- advanced/manual debugging。
- 不作为普通 deep research 路径。

### 6.2 Manual snapshot-to-run

不建议作为普通入口。

原因：

- 它绕过 research session 语义。
- 用户难理解 snapshot 与 run 的关系。
- Research Flow 已经负责从 confirmed DAG 启动 run。

合理位置：

- Advanced Planning。
- Debug only。

### 6.3 QA run management

暂不作为主线功能。

原因：

- QA 是后续追问能力，不是深度研究主流程。
- 当前用户价值在 report follow-up 和 workspace QA，而非管理 QA run 本身。

## 7. 推荐删除/隐藏清单

| 项目 | 处理 | 理由 |
|---|---|---|
| 主导航 Plans | 删除 | 与 Research 竞争入口 |
| Runs 页 snapshot start run | 删除 | 绕过 session 主流程 |
| Guided Research 主入口 | 隐藏 | 与 Research Flow 重复 |
| Report 页 run repair 主按钮 | 改为链接到 Run Repair | 修复属于 run 级动作 |
| Plan/Coverage LLM draft 普通按钮 | 不接 | 重复 Research Flow |
| Manual snapshot-to-run 普通按钮 | 不接 | 语义过低层 |
| 非 workspace-scoped endpoint 前端调用 | 逐步清理 | 契约不统一 |

## 8. 推荐保留/增强清单

| 项目 | 处理 | 理由 |
|---|---|---|
| Research Flow | 保留并作为唯一主入口 | 覆盖完整研究启动链路 |
| Run Detail | 增强 | 是运行审计和修复中心 |
| Report Detail | 增强 | 是报告控制和验证中心 |
| Source Lifecycle panels | 保留增强 | 解释 discovered/run/workspace source |
| Verifier pages | 保留 | 承载 Red-Blue / deterministic verification |
| Settings model matrix | 增强 | 需要运行前诊断 |
| Advanced Planning | 保留隐藏 | debug 和手工控制仍有价值 |

## 9. 文件级任务索引

### 9.1 前端路由与导航

- `frontend/src/app/layout/WorkspaceLayout.tsx`
  - 主导航权威定义。
- `frontend/src/app/router.tsx`
  - primary/advanced/legacy route 权威定义。

### 9.2 Research 主流程

- `frontend/src/pages/ResearchFlowPage.tsx`
  - 不重构。
  - 只保留为主研究入口。
  - 如果存在 targeted rerun recovery panel，应链接到 run repair 或保持为失败恢复辅助。

### 9.3 Run Detail

- `frontend/src/pages/ResearchRunDetailPage.tsx`
  - 新增 `Repair` tab。
  - 新增 `Contract` tab。
  - Artifact detail drawer。
  - Audit raw artifact open/download。
- `frontend/src/features/research-runs/api.ts`
  - run detail。
  - rerun options。
  - children。
  - lineage。
  - artifact detail。
- `frontend/src/features/research-runs/mutations.ts`
  - coverage rerun。
  - task rerun。
  - source promotion 保留。

### 9.4 Report Detail

- `frontend/src/pages/ReportVersionPage.tsx`
  - materialize。
  - create verification。
  - report coverage/evidence。
  - rerun 动作改为跳转 Run Repair。
- `frontend/src/features/reports/api.ts`
  - report detail。
  - report coverage。
  - report evidence。
- `frontend/src/features/reports/mutations.ts`
  - create report version。
  - materialize。
  - create verification。

### 9.5 Model Routes

- `frontend/src/features/model-routes/api.ts`
  - defaults。
  - run routes。
  - resolve。
  - test。
  - test-all。
- `frontend/src/pages/WorkspaceSettingsPage.tsx`
  - Model Diagnostics UI。

### 9.6 Sources

- `frontend/src/pages/SourcePanelPage.tsx`
  - source list。
  - source detail。
  - delete action。
  - promotion lineage 保留。
- `frontend/src/features/sources/mutations.ts`
  - delete workspace source。

## 10. API 契约要求

### 10.1 所有新增前端调用必须 workspace-scoped

优先使用：

```text
/api/workspaces/{workspace_id}/...
```

例外：

```text
/api/model-routes/run/{run_id}
/api/models/test
/api/models/test-all
/api/model-routes/resolve
```

原因：

- model route 是 app-level/model-level contract。
- 其他业务对象必须保留 workspace 边界。

### 10.2 root lineage 不能作为硬依赖

Root run 可能没有 lineage record。

前端规则：

- root run: 依赖 `children` 和 `rerun-options`。
- child run: 尝试展示 `lineage`。
- `lineage` 404: 显示 unavailable，不阻断页面。

### 10.3 artifact detail 必须允许缺失

Artifact 可能只存在 summary，不存在可读内容。

前端规则：

- summary always render。
- detail fetch failed 显示 unavailable。
- 不崩溃、不空白。

### 10.4 verification mode 默认值

Report Detail 创建 verification 时，默认：

```text
deterministic_lite
```

后续再加模式选择：

- deterministic_lite
- red_blue_lite
- red_blue_standard
- red_blue_full

## 11. 测试与验收计划

### 11.1 静态检查

前端：

```bash
cd frontend
npm run typecheck
```

后端：

```bash
uv run pytest tests
```

如全量太慢，至少跑相关 focused tests。

### 11.2 前端 focused tests

建议覆盖：

```bash
cd frontend
npm run test -- \
  src/features/research-runs/__tests__/research-runs.test.tsx \
  src/features/reports/__tests__/report-version.test.tsx \
  src/features/workspaces/__tests__/workspace-console.test.tsx \
  src/features/sources/__tests__/sources.test.tsx
```

### 11.3 真实页面验收

启动后端和前端：

```bash
./scripts/dev_workspace_app.sh
```

或分开启动：

```bash
uv run uvicorn open_deep_research_app.main:app --reload
cd frontend && npm run dev
```

浏览器验收路径：

```text
http://127.0.0.1:5173/workspaces/{workspace_id}/research
http://127.0.0.1:5173/workspaces/{workspace_id}/runs/{run_id}
http://127.0.0.1:5173/workspaces/{workspace_id}/reports/{report_version_id}
http://127.0.0.1:5173/workspaces/{workspace_id}/sources
http://127.0.0.1:5173/workspaces/{workspace_id}/settings
```

### 11.4 DRB-69 验收

使用 DRB-69 做真实 run 验收：

- Research Flow 能启动。
- Coverage 能 review/confirm。
- DAG 能 review/confirm。
- Run Detail 能展示 coverage/tasks/events/artifacts/audit/discovery/sources/evidence。
- Repair tab 能显示 rerun options。
- Contract tab 能显示 model routes。
- Report Detail 能 materialize / verify。
- Verifier Detail 能打开 audit artifacts。

验收结论必须区分：

- UI 已接入。
- UI 有真实数据。
- 后端 artifact 缺失导致 unavailable。
- 运行配置未启用导致为空。

不要把“profile 没开启 active search”误判为“前端没接”。

## 12. 停止条件

遇到以下情况应停止当前目标，不应反复空转：

- 后端接口返回结构与 OpenAPI/schema 明显不一致，且无法在前端安全兼容。
- 数据库迁移缺失导致目标接口不可用。
- 真实 run 缺少必要 artifact，且无法通过现有测试 fixture 构造合理验证。
- dev server 启动失败且错误来自环境依赖，不是本次代码。
- 同一个错误修复三次仍无进展。

停止时必须记录：

- 阻塞接口或文件。
- 复现命令。
- 错误摘要。
- 已验证的非阻塞部分。
- 下一步最小修复建议。

## 13. 实施顺序建议

P0 必做：

1. Phase 1 去重复入口。
2. Phase 2 Run Repair。
3. Phase 3 Run Contract + Artifact Detail。
4. Phase 4 Report Controls。

P1 应做：

5. Phase 5 Model Diagnostics。
6. Phase 6 Source Delete。
7. Phase 7 Advanced Plans 收束。

P2 清理：

8. Phase 8 cleanup/deprecation。

不建议跳过 Phase 1。

原因：

- 如果不先明确 `Research` 是唯一主入口，后续接入越多，重复路径越难解释。

## 14. 最终目标用户流程

普通研究流程：

```text
Research
  -> Configure
  -> Review Coverage
  -> Review DAG
  -> Run
  -> Report
  -> Verification / Follow-up
```

运行修复/审计流程：

```text
Run Detail
  -> Repair
  -> Children / Lineage
  -> Contract
  -> Artifacts
  -> Discovery
  -> Run Sources
  -> Evidence Map
```

报告流程：

```text
Report Detail
  -> Materialize if needed
  -> Run Verification
  -> Inspect Report Evidence
  -> Follow-up QA
```

资料生命周期：

```text
Discovered Sources
  -> Run Evidence Sources
  -> Report Citations / Claim Evidence
  -> Save to Workspace
  -> Workspace Sources
```

管理流程：

```text
Settings
  -> Model Matrix
  -> Resolve Preview
  -> Test Models
```

高级流程：

```text
Advanced Planning
  -> Manual Plan
  -> Manual Coverage
  -> Snapshot
  -> Debug
```

## 15. 最终判断

本次改造的正确方向不是“继续增加更多入口”，而是：

- 一个主入口。
- 两个核心工作台：Run Detail 和 Report Detail。
- 一个长期资料库：Sources。
- 一个诊断配置区：Settings。
- 一个隐藏高级工具区：Advanced Planning。

按这个方案改造后，AgentX 后端能力可以完整进入前端工作流，同时不会造成重复、冲突和用户认知混乱。
