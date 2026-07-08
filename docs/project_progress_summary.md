# AgentX Research Workspace 项目进度总结

Date: 2026-06-27
Branch: research-workspace-mvp
Latest Commit: bde63bf

---

## 项目概述

将 AgentX v2 深度研究引擎改造为单用户、自部署、资料库驱动的交互式研究工作台。用户创建 Workspace、上传资料、定义研究计划、启动 AgentX DAG 深度研究、得到带引用长报告、持续追问和补强。

---

## 阶段完成状态

| Phase | 名称 | 状态 | DB Revision | 测试通过 |
|-------|------|------|:---:|:---:|
| 1 | FastAPI 产品后端骨架 | ✅ 已完成 | 1 | — |
| 2 | Workspace / Source / Conversation 基础设施 | ✅ 已完成 | 3 | 66 |
| 3 | Workspace QA / EvidencePack | ✅ 已完成 | 4 | 66 |
| 4 | Research Plan / Coverage / Snapshot | ✅ 已完成 | 5 | 165 |
| 5 | ResearchRun / DAG / Long Report | ✅ 已完成 | 6 | 138 |
| 6 | Follow-up / Rerun / Verifier | ✅ 已完成 | 9 | 378 |

---

## Phase 1：FastAPI 产品骨架

**核心能力**：在 AgentX 引擎之外建立独立产品后端层
- FastAPI 应用入口 + 统一 API 前缀
- 产品层配置 + 统一错误结构
- app.db 初始化 + migration 基础机制
- health API + 基础测试体系

---

## Phase 2：Workspace / Source / Conversation

**核心能力**：建立长期数据和资源基础
- Workspace 生命周期（创建/归档/保护/删除）
- Settings 不可变版本
- Source Library（URL/PDF/Text 摄入）
- DocumentIngestionPipeline（fetch → parse → clean → chunk → persist）
- Conversation / Message / Attachment
- IngestionJob / IngestionEvent（可观测性）
- Workspace 级隔离（Source / EvidenceStore / Conversation）

---

## Phase 3：Workspace QA / EvidencePack

**核心能力**：基于 Workspace 资料的带引用多轮问答
- context_refs 解析 → Source 范围确定
- Workspace evidence.db 检索
- EvidencePack 构建（dedup + token budget）
- LLM Context 组装 + 调用
- Citation 校验 + 渲染 + 修复
- QA Run 状态机 + Message Citation 持久化

---

## Phase 4：Research Plan / Coverage / Snapshot

**核心能力**：用户可控制的研究规格准备
- Research Plan（Draft → Edit → Confirm → Version）
- Coverage Plan（Draft → Edit → 依赖校验 → Confirm）
- 乐观并发控制（content_hash）
- Plan/Coverage 版本不可变，新版本 supersedes 旧版本
- Plan 确认 → Coverage 自动 stale
- ResearchInputSnapshot 编译（确定性 checksum）
- 19 个 API 端点

---

## Phase 5：Snapshot-driven ResearchRun

**核心能力**：从冻结 Snapshot 启动 AgentX 深度研究
- Revision 6：4 张表（research_runs / attempts / events / artifacts）
- 10 个 API 端点
- 单 SQLite 轮询 Worker
- AgentXResearchEngine 支持 precomputed_coverage_plan
- SnapshotLoader（checksum / schema / compiler / frozen source 验证）
- SnapshotAgentXExecutionAdapter（Snapshot → AgentX → Final Report 完整链）
- generate_final_report_standalone() 可复用 Writer
- ResearchDataGateway 协议 + SnapshotHybridDataGateway
- ResearchArtifactService / ConversationLinkService
- Worker 原子领取、Cancel 感知

---

## Phase 6：Follow-up / Rerun / Verifier

### Phase 6.1-6.5：工程实现
- Revision 7：8 张表（lineage / derivations / report_versions 等）
- Revision 8：scope_mode 字段
- Revision 9：request_fingerprint / global_evidence_ref
- 2 个 bounded context（research_progression 20 文件 + report_review 23 文件）
- 22+ API 端点
- Task Rerun / Coverage Rerun（自动 child snapshot + child run）
- Report V1/V2 版本化（V1=Root only, V2=Parent+Child）
- Composite Coverage + Evidence Index
- GlobalEvidenceRef（evref://）
- strict_report Follow-up（scope routing）
- Progression Worker（Report/V2 物化）
- Verifier Lite（deterministic_lite 真实实现，standard 延期）

### Phase 6.6-6.14：真实运行闭环
- Workspace Grounding：workspace_fts5 检索代替 Web 搜索
- 检索网关接线（`retrieval_gateway` 从死代码变为真实检索路径）
- Child Snapshot checksum 修复（Compiler vs Loader 字段不一致）
- Composite GET API 修复（从持久化 artifact 读取）
- QA Follow-up scope 检测 + 即时持久化
- DRB-69 真实运行（4/4 covered, 33212 字符报告）

---

## 代码规模

| 层 | 文件数 | 行数 |
|----|:---:|:---:|
| AgentX Engine | ~70 | ~15,000 |
| FastAPI App | ~160 | ~25,000 |
| 测试 | ~45 | ~20,000 |
| 文档 | ~40 | ~15,000 |
| **合计** | **~315** | **~75,000** |

---

## 数据库演进

| Revision | Phase | 新增表 |
|----------|-------|--------|
| 1 | 1 | app_metadata, schema_migrations |
| 2 | 2 | workspaces, workspace_settings_versions |
| 3 | 2 | source_assets, workspace_sources, ingestion_jobs, ingestion_events, conversations, messages, conversation_attachments |
| 4 | 3 | qa_runs, message_citations |
| 5 | 4 | research_plans, research_plan_versions, coverage_plans, coverage_plan_versions, coverage_items, research_input_snapshots |
| 6 | 5 | research_runs, research_attempts, research_run_events, research_run_artifacts |
| 7 | 6 | research_run_relations, research_snapshot_derivations, report_versions, report_version_sources, report_version_artifacts, report_followup_contexts, verification_runs, verification_findings |
| 8 | 6.9 | scope_mode, scope_manifest_json (ALTER) |
| 9 | 6.10 | request_fingerprint, global_evidence_ref, retrieval_scope_* (ALTER) |

---

## 产品全链路

```
Workspace 创建
  → Source 摄入（URL/PDF/Text）
  → Workspace QA（带引用多轮问答）
  → Research Plan（Draft → Confirm）
  → Coverage（Draft → 依赖校验 → Confirm）
  → ResearchInputSnapshot（确定性编译，冻结 Source Scope）
  → ResearchRun（Worker 领取，AgentX DAG 执行）
  → Evidence（per-run evidence.db）
  → Coverage Trace
  → Final Report（带引用）
  → Task/Coverage Rerun（Child Snapshot + Child Run）
  → Report V1/V2（Parent+Child Composite）
  → strict_report Follow-up（限 Report Source Set）
  → Verifier Lite（deterministic_findings）
```

---

## 关键技术成就

1. **Workspace Grounding**：AgentX DAG 从 Web 搜索切换到 Workspace FTS5 检索。验证数据：129 条 workspace_fts5 证据 vs 5 条 serper（仅 GAP repair）

2. **Task Rerun Automation**：一次 API 调用自动创建 Child Snapshot + Child Run + Attempt + Event。发现了 Checksum 不一致 bug 并修复（Compiler 多 2 个字段，少 1 个字段）

3. **Composite Report V2**：Parent + Child 证据聚合到 V2 Evidence Index（213 条：134 Parent + 79 Child，0 标记 external）

4. **strict_report Follow-up**：检测 active report_followup_context，设置 QA scope 为 strict_report，即时持久化 scope 元数据（即使用后续步骤崩溃也不丢失）

5. **DRB-69 验证**：A2A vs MCP 协议题目在 6 分钟内完成，4/4 coverage covered，33212 字符报告，回答准确

---

## 当前未完成项

| 项目 | 状态 | 根因 |
|------|------|------|
| V2 Final Report | 占位符 | `_build_report_content()` 是硬编码 stub，未接线 LLM Writer |
| strict_report 检索路由 | 500 | QA Service 硬编码注入 WorkspaceRetrievalAdapter，未切换到 RunScopedRetrievalAdapter |
| Standard Verifier | DEFERRED | Phase 5 Engine 不生成 red_blue_audit artifact |

---

## Tags

```
phase4-research-control-complete
phase5-research-run-complete
phase6-research-progression-complete
phase6-runtime-closure-complete
phase6-real-runtime-validated
phase6-real-runtime-closure-verified
```

---

## 下一步

Phase 7：前端整合、历史管理、MVP 验收（React + Vite + TypeScript）
