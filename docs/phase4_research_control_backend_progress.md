# Phase 4 Research Control Backend Progress

日期：2026-06-25

## 阶段状态：已完成

## 交付内容

### 代码层
- `src/open_deep_research_app/research_control/` — 15 个源文件
- `src/open_deep_research/coverage/schemas.py` — Core CoverageItem 可选字段扩展（8 个新字段，向后兼容）
- `src/open_deep_research_app/db/migrations.py` — Revision 5（6 张新表）

### 数据库表（Revision 5）
- `research_plans` — Plan 聚合根
- `research_plan_versions` — 不可变 Plan Version
- `coverage_plans` — Coverage 聚合根
- `coverage_plan_versions` — Coverage Version
- `coverage_items` — Coverage Item（级联删除）
- `research_input_snapshots` — 不可变编译结果

### API 端点
共计 19 个端点，覆盖 Plan Draft 生成、Plan CRUD、版本控制、Coverage Draft 生成、Coverage CRUD、Snapshot 编译。

### QA 结果
- Phase 4 specific: 165 passed (12 test files)
- Full tests/app: 189 passed
- Core 回归: 156 passed, 2 xfailed (pre-existing)
- API flow acceptance: 11 passed
- ruff: 0 errors
- compileall: 0 errors

### 交付文档
- `docs/phase4_agentx_input_contract_audit.md`
- `docs/phase4_research_control_architecture.md`
- `docs/phase4_research_control_api_reference.md`
- `docs/phase4_research_control_backend_progress.md`
- `docs/phase4_research_control_checklist_audit.md`
- `docs/phase4_research_control_delivery_report.md`
- `docs/phase4_closure_test_plan.md`
- `docs/phase4_closure_test_results.md`

## 已实现的核心特性
1. Plan Draft 结构化生成（LLM）
2. Draft 生成与持久化分离
3. Plan V1 Draft 可保存
4. Draft 可整体编辑
5. Plan 支持 Clarification
6. Open Clarification 阻止 Confirm
7. Content Hash 稳定
8. 乐观并发有效
9. Confirm 是显式动作
10. Confirmed Plan 不可修改
11. Plan 可创建新版本
12. 旧 confirmed Plan 可 superseded
13. Coverage 只能从 Confirmed Plan 生成
14. CoverageItem 字段完整
15. CoverageItem 与 DAG Task 分离
16. Dependency 可验证（Kahn 算法）
17. 循环依赖被拒绝
18. Key Question 映射可验证
19. Plan 新版本使旧 Coverage stale
20. Stale Coverage 不能编译
21. Core 扩展向后兼容
22. Product Coverage 可适配到 Core
23. Compiler 不调用 LLM
24. Research Brief 确定性
25. Coverage Override 确定性
26. Source Scope 冻结 document_id
27. Snapshot 不可变
28. Snapshot 含 checksum
29. 相同输入幂等复用 Snapshot
30. Workspace 隔离有效
31. Repository 事务完整

## 未实现（Phase 5）
- ResearchRun
- AgentXResearchEngine.run()
- DAG Planning/Execution
- Web Search
- Long Report
- Verifier
- Task Rerun
