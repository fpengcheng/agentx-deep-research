# Phase 4 Research Control Delivery Report

日期：2026-06-25

## 1. 交付摘要

Phase 4 已交付完整的 Research Plan 与 Coverage 控制层：

- 用户研究问题 → LLM Plan Draft → 人工确认 → LLM Coverage Draft → 人工确认 → 确定性编译 → ResearchInputSnapshot
- 得到三个产物：Confirmed PlanVersion, Confirmed CoverageVersion, ResearchInputSnapshot

## 2. 代码交付

### Phase 4 代码（15 个源文件）

- `src/open_deep_research_app/research_control/domain/enums.py`
- `src/open_deep_research_app/research_control/domain/models.py`
- `src/open_deep_research_app/research_control/domain/errors.py`
- `src/open_deep_research_app/research_control/domain/transitions.py`
- `src/open_deep_research_app/research_control/domain/validators.py`
- `src/open_deep_research_app/research_control/domain/canonical.py`
- `src/open_deep_research_app/research_control/application/plan_service.py`
- `src/open_deep_research_app/research_control/application/coverage_service.py`
- `src/open_deep_research_app/research_control/application/research_input_compiler.py`
- `src/open_deep_research_app/research_control/infrastructure/repositories.py`
- `src/open_deep_research_app/research_control/infrastructure/llm_gateway.py`
- `src/open_deep_research_app/research_control/infrastructure/agentx_coverage_adapter.py`
- `src/open_deep_research_app/research_control/infrastructure/source_scope_resolver.py`
- `src/open_deep_research_app/research_control/api/routes.py`
- `src/open_deep_research_app/research_control/api/schemas.py`

### Core 扩展

- `src/open_deep_research/coverage/schemas.py` — CoverageItem 新增 8 个可选字段

### Migration

- `src/open_deep_research_app/db/migrations.py` — 新增 Revision 5

### API 端点：19 个

### 测试（11 个文件，154 个测试）

- `tests/app/test_research_control_migrations.py` (8)
- `tests/app/test_research_plan_domain.py` (22)
- `tests/app/test_research_plan_service.py` (15)
- `tests/app/test_coverage_domain.py` (11)
- `tests/app/test_coverage_service.py` (14)
- `tests/app/test_agentx_coverage_adapter.py` (7)
- `tests/app/test_research_input_compiler.py` (8)
- `tests/app/test_research_control_transactions.py` (6)
- `tests/app/test_research_control_openapi.py` (5)
- `tests/app/test_research_control_isolation.py` (16)
- `tests/core/test_phase4_coverage_compatibility.py` (42)

## 3. 验证结果

- Phase 4 专项测试: 154 passed
- 完整 tests/app: 178 passed
- Core 回归: 153 passed, 2 xfailed (pre-existing)
- ruff: 0 errors
- compileall: 0 errors

## 4. 结论

Phase 4 可以按"Research Plan 与 Coverage 控制层完成"收口。系统已具备将用户研究意图转换为可确认、可版本化、可验证、可复现的 AgentX 研究输入规格的能力。

Phase 5 将负责 ResearchInputSnapshot → ResearchRun → AgentX DAG → Evidence → Trace → Long Report。
