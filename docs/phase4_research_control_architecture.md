# Phase 4 Research Control Architecture

日期：2026-06-25

## 1. 模块分层

```
api/routes.py → application/services → domain/models
                 ↓
           infrastructure/repositories → app.db (revision 5)
                 ↓
           agentx_coverage_adapter → AgentX Core CoveragePlan
```

## 2. 新增目录结构

```
src/open_deep_research_app/research_control/
  domain/           — enums, models, errors, validators, transitions, canonical
  application/      — plan_service, coverage_service, research_input_compiler
  infrastructure/   — repositories, llm_gateway, agentx_coverage_adapter, source_scope_resolver
  api/              — routes, schemas
```

## 3. 数据流

```
用户问题
  → PlanDraftGenerator (LLM) → 预览 JSON (不写库)
  → POST /research-plans → Plan V1 draft
  → PUT draft (完整替换) → 需要 expected_content_hash
  → POST /confirm → PlanValidator → Plan V1 confirmed

Confirmed Plan
  → CoverageDraftGenerator (LLM) → 预览 items JSON
  → POST /coverage-plans → Coverage V1 draft
  → PUT draft → 完整替换 items
  → POST /confirm → CoverageValidator → Coverage V1 confirmed

Confirmed Plan + Coverage + Settings + Source Scope
  → ResearchInputCompiler (确定性, 不调LLM)
  → ResearchInputSnapshot
```

## 4. 关键设计
- Draft 生成与数据库写入分离
- Confirmed Version 不可变
- 乐观并发控制 (expected_content_hash)
- 一个 Plan/Coverage 最多一个 Draft (部分唯一索引)
- Plan 确认后旧 Coverage 自动 stale
- Compiler 确定性 checksum
