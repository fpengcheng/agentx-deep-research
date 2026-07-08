# Phase 3 QA Checklist Audit

日期：2026-06-25 Asia/Shanghai

本文按 Phase 3 纲领文档第 34 节“完成标准”逐项核对当前实现状态。

状态说明：

- `已实现`：代码已落地，且当前仓内有直接本地验证依据
- `部分实现`：代码路径已存在，但验证深度仍主要依赖共享 core 或需要更细专项测试
- `未实现`：当前仓内没有对应实现

## 1. 完成标准逐项核对

1. `已实现` Ready WorkspaceSource 可真实检索
2. `已实现` 检索严格限制在当前 Workspace
3. `已实现` active Source / document 过滤正确
4. `已实现` soft-delete Source 不参与检索
5. `已实现` reingest 旧版本不参与默认检索
6. `已实现` `context_refs` 会真实影响 Source 和 Context
7. `已实现` 支持单 Source 和多 Source 问答
8. `已实现` 支持多轮 Conversation
9. `已实现` 支持 Query Rewrite
10. `部分实现` BM25 可用
11. `部分实现` Dense 可用
12. `部分实现` Fusion 可用
13. `部分实现` 可选 Rerank 可用
14. `已实现` Retrieval Test API 可用
15. `部分实现` Retrieval Trace 包含真实 score breakdown
16. `已实现` Fallback 有界
17. `已实现` Parent Context 与 Citation Child 正确区分
18. `已实现` EvidencePack 正式生成
19. `已实现` EvidencePack 受 token budget 控制
20. `已实现` LLM 回答使用 chunk citation
21. `已实现` Citation 只能来自本轮 EvidencePack
22. `已实现` Citation 必须属于当前 Workspace
23. `已实现` Citation 可展开原始 chunk
24. `已实现` Citation 包含文档、页码、章节信息
25. `已实现` Citation repair 最多一次
26. `已实现` Assistant Message 正确持久化
27. `已实现` MessageCitation 正确持久化
28. `已实现` QARun 正确持久化
29. `已实现` EvidencePack 与 RetrievalTrace 可审计
30. `已实现` 空检索返回 `insufficient_evidence`
31. `已实现` 未 Promote Attachment 有明确处理
32. `已实现` archived Workspace / Conversation 状态机有效
33. `已实现` 失败不产生伪成功结果
34. `已实现` 幂等性有效
35. `已实现` request correlation 有效
36. `部分实现` 结构化日志完整
37. `已实现` 单元测试通过
38. `已实现` 集成测试通过
39. `已实现` API 测试通过
40. `已实现` 隔离测试通过
41. `已实现` ruff 通过
42. `已实现` compileall 通过
43. `已实现` OpenAPI 更新
44. `已实现` 阶段文档齐全

## 2. `部分实现` 项说明

### 10-13 排序能力

原因：

- app 层已经通过 `WorkspaceRetrievalAdapter` 接入 `HybridChunkRetriever`
- 配置面已经支持 `bm25 / dense / fusion / rerank`
- 当前本地 app 测试更偏向 Workspace 过滤、EvidencePack、Citation 与 API 主链

结论：

- 代码已接通
- 仍建议后续补充更细的 app 层 profile 定向测试

### 15 Retrieval Trace score breakdown

原因：

- 当前 `RetrievalItem.score` 已包含 `bm25 / dense / final`
- `RetrievalTrace` 已记录筛选、fallback、rerank 开关与候选量
- 但 `dense_hits` 等指标在当前 app 层仍偏保守，主要复用 shared core 行为

### 36 结构化日志

原因：

- 统一错误结构与 `request_id` 已贯通
- Phase 3 本身没有新增独立日志中台
- 当前更多复用 Phase 2 已有 request correlation 能力

## 3. 审计结论

从 Workspace QA 产品闭环视角，Phase 3 已达到本地后端封板条件：

- Retrieval 与 Responses 主链已完成
- 持久化与幂等性已完成
- 隔离与 citation 边界已完成
- 文档与测试门已完成

仍可继续深化的内容主要是：

- 排序 profile 的专项 app 层测试
- 更强的结构化 retrieval / citation 运行日志
