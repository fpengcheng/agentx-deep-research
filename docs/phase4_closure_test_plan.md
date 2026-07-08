# Phase 4 Closure Test Plan

日期：2026-06-25

## 测试分层（7 层）

本收尾测试方案基于 `AgentX Research Workspace Phase 4 完整收尾测试方案.md`。

| 层 | 内容 | 测试文件 | 测试数 |
|----|------|---------|--------|
| L1 | Domain / Pure Function | test_research_plan_domain.py, test_coverage_domain.py, test_agentx_coverage_adapter.py | 40 |
| L2 | Migration / Repository | test_research_control_migrations.py | 8 |
| L3 | Application Service | test_research_plan_service.py, test_coverage_service.py | 29 |
| L3 | Compiler | test_research_input_compiler.py | 8 |
| L4 | API / OpenAPI | test_research_control_openapi.py | 5 |
| L4 | Transactions | test_research_control_transactions.py | 6 |
| L5 | Workspace Isolation | test_research_control_isolation.py | 16 |
| L6 | Core Compatibility | tests/core/test_phase4_coverage_compatibility.py | 42 |
| L4 | API Flow Acceptance | test_research_control_api_flow.py | 11 |
| **Total** | | **12 files** | **165** |

## 质量门

```text
1. Phase 4 专项测试 0 failed           → 165/165
2. 完整 tests/app 0 failed              → 189/189
3. Core 回归 (with xfail baseline)       → 156 passed + 2 xfailed
4. API 19 端点与 OpenAPI 一致           → verified
5. HTTP Plan API 闭环通过               → 11 API flow tests
6. HTTP Coverage API 闭环通过           → tested
7. Compiler 独立测试通过                → 8 tests
8. Snapshot 幂等性通过                  → test_snapshot_compile_and_reuse
9. Snapshot 不可变性通过                 → test_snapshot_has_no_put_patch_delete
10. 双 Workspace 隔离测试通过            → 16 tests
11. 乐观并发测试通过                     → 2 tests
12. 事务失败注入通过                     → 6 tests
13. Adapter ID 映射契约通过              → 42 tests
14. Priority 映射契约通过                → 5 tests
15. Evidence type 映射通过               → 13 tests
16. Core 旧 Payload 兼容通过             → 3 tests
17. ruff 通过                            → 0 errors
18. compileall 通过                      → 0 errors
```

## 运行命令

```bash
# Phase 4 specific
uv run pytest \
  tests/app/test_research_control_migrations.py \
  tests/app/test_research_plan_domain.py \
  tests/app/test_research_plan_service.py \
  tests/app/test_coverage_domain.py \
  tests/app/test_coverage_service.py \
  tests/app/test_agentx_coverage_adapter.py \
  tests/app/test_research_input_compiler.py \
  tests/app/test_research_control_isolation.py \
  tests/app/test_research_control_openapi.py \
  tests/app/test_research_control_transactions.py \
  tests/core/test_phase4_coverage_compatibility.py \
  -q

# Full app regression
uv run pytest tests/app -q

# Core regression
uv run pytest tests -q -k "coverage or dag or research_engine"
```
