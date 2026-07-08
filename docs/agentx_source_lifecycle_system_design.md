# AgentX Source Lifecycle System 设计方案

Status: implemented MVP + remaining execution-layer gaps
Date: 2026-07-04

Implementation checkpoint: 2026-07-04

当前代码已完成一个前端可验证的 MVP：

- Research Run 详情页已展示 `Discovery`、`Sources`、`Evidence Map` 生命周期视图。
- DRB-69 真实 run 可看到 discovered candidates、source routing decisions、run evidence sources、coverage/task/claim evidence map。
- Run Source 支持单个 `Save to Workspace`，保存后 Source Library 出现对应 Workspace Source。
- Run Sources 页面已增加 `Promotion Queue`，支持 selected、cited、official/academic、citation-safe 四种批量保存入口；后端提供 batch promotion API，并对缺失 URL / 缺失 source 做 skipped 结果返回。
- 已新增 app-level `workspace_source_promotions` 表，单条和批量 promotion 都会持久化 lineage；重复保存同一 run source 会更新同一条 promotion 记录。
- Workspace Source 详情抽屉已显示 promotion lineage，包括来源 run、run source、origin/family、task、coverage、evidence/citation count、promotion mode/status 和保存原因。
- 已新增 app-level `research_run_sources` 和 `research_candidate_sources` MVP 物理表；Research Run detail read model 会把当前 artifacts / run-scoped evidence store 推导出的 run sources 与 discovered candidates 同步进去，并在 artifacts 不可读时从 app DB 回退展示。
- `research_candidate_sources` 已增加 `discovery_stage` 和 `claim_id`，前端 Discovery 表已展示 stage / claim，并能统一显示 DAG retrieval、provider diagnostics、gap retrieval、active search、iterative retrieval trace 中的候选和失败来源。
- Candidate read model 已能承载 URL-level `fetch_failed`、`parse_failed`、`policy_blocked`、`duplicate`、`rejected` 等决策；真实覆盖程度取决于 retrieval / active-search / iterative-retrieval 执行层是否写入明确 URL 级事件。
- Citation read model 已能在 `citation_render_trace.references` 提供 `chunk_ids` / `document_ids` 时回溯到 run-scoped `evidence_chunks` / `documents` / Run Source。DRB-69 当前 trace 的 citation references 为空，因此不能用该 run 验证真实 citation binding。
- Claim Evidence Map 已优先读取 run-scoped `claims` / `claim_support`，前端可显示 supporting / contradicting / insufficient、chunk ids、support score、verified source 标记；缺少这些表时仍回退到 `claim_evidence_outline.json`。
- `citation-safe` 与 `verified` 已拆开：`citation-safe` 表示可安全渲染为引用；`verified` 只来自 `claim_support` 或 Red-Blue audit 的明确支持/验证信号。Promotion Queue 已提供独立 `Save verified`，后端不再把 verified 当成 citation-safe 的别名。
- `research_run_sources` 已增加 `verified`、`verified_claim_ids_json`、`verified_chunk_ids_json`、`trust_score` 字段，用于 Workspace Source 长期信任/复用关系的后续聚合。

真实前端验证记录：

- 验证 run：`019f28ad-8a49-717a-9ce8-05ba91a7a275`
- 验证 URL：`http://127.0.0.1:5173/workspaces/019f1690-3b6b-75fd-8e7d-3025a9b1f73f/runs/019f28ad-8a49-717a-9ce8-05ba91a7a275`
- 前端 Discovery 指标显示：`Discovered 46`、`Accepted 45`、`External 46`、`Workspace 0`、`Fetch Failed 1`
- 前端 Discovered Sources 表格显示 provider diagnostic row：`Provider error: serper`、`decision=fetch_failed`、`fetch_status=provider_error`、`task_id=T2`
- 后端 read model 同步确认：`research_candidate_sources` 中该 run 为 `accepted=45`、`fetch_failed=1`
- 刷新真实页面后未观察到新的浏览器 error log；此前由空 `coverage_item_id` 造成的 React duplicate-key warning 已在前端行 key fallback 中修正。
- 新增 focused fixture 已验证：URL-level `fetch_failed` / `policy_blocked`、active_search discovery、citation -> chunk -> source、claim_support -> verified source、strict verified promotion 语义均可通过 read model 和前端测试承载。DRB-69 因 `red_blue_enabled=false`、`active_search=false`、`citation references=[]`，对应项目显示为 0 或空是符合真实数据的。

本文档用于解决 AgentX 深度研究中 `source` 概念混杂的问题。当前系统已经有 Workspace Source、run-scoped `evidence.db`、report citations、verifier audit artifacts 等多条链路，但网络搜索/摄取结果并不会自动进入 Workspace Source Library。这一行为本身是合理的，但前端和数据模型缺少一个清晰的 Source Lifecycle 视图，导致用户难以理解：

- 系统搜索到了哪些来源？
- 哪些来源被抓取、解析、chunk，并进入本次研究证据库？
- 报告中的 citation/claim 到底绑定了哪些原文片段？
- 哪些高价值网络来源应该沉淀为长期 workspace source？

成熟方案不是把所有网络摄取结果自动写入 Workspace Source，而是将来源分成不同生命周期层级，并在层级之间提供可追溯、可审计、可提升的转换关系。

## 1. 设计目标

### 1.1 用户目标

用户在一次深度研究完成后，应能清楚看到：

- 研究过程中发现了哪些候选来源。
- 每个候选来源来自哪个 query、provider、DAG task、coverage item 或 verifier claim。
- 哪些候选来源被采用、拒绝、跳过或 fetch 失败。
- 本次研究实际摄取了哪些文档。
- 每个文档被切成了哪些 chunks。
- 哪些 chunks 支撑了哪些 task、coverage、claim 和 citation。
- 哪些来源值得保存到 Workspace Source Library，供后续研究复用。

### 1.2 系统目标

系统应满足：

- 研究可追溯：从报告 citation 可以回到 claim、chunk、source、retrieval query 和 DAG task。
- 证据可复现：run/report/verifier 所依赖的证据不因 Workspace Source Library 变更而丢失。
- Source Library 不污染：一次 web search 不应自动创建几十个长期 workspace sources。
- 高价值来源可沉淀：用户可将被引用、被验证、官方/学术等高质量来源提升为长期 workspace source。
- 前端语义清晰：区分 Discovered Sources、Run Sources、Evidence Map、Workspace Sources。

## 2. 当前系统现状

### 2.1 Workspace Source

Workspace Source 是工作区长期资料库，对应 app DB 中的 `workspace_sources`、`source_assets`、`ingestion_jobs`、`ingestion_events` 等表。

特点：

- 由用户上传 PDF、添加 URL、添加 Text，或从附件 promote 创建。
- 需要 ingestion 成功并拥有 `document_id` 后，才能参与 workspace retrieval。
- 可以被 QA、Research Flow、Report Follow-up 等后续流程复用。
- 有业务状态和摄取状态，例如 `business_status=active`、`ingestion_status=ready`。

### 2.2 Run-scoped Evidence Store

深度研究运行时，会为每个 run/attempt 准备独立的 `evidence.db`。

它包含：

- `documents`
- `evidence_chunks`
- `retrieval_events`
- `evidence`
- claim/evidence/verifier 相关表

网络 full-text ingestion、active search、iterative retrieval 等结果默认进入这个 run-scoped evidence store，而不是 Workspace Source Library。

### 2.3 Report / Progression Source Set

Report versioning / progression 里已有 `report_version_sources`、Composite Evidence Index、Global Evidence Ref 等概念，用于描述一个报告版本由哪些 run/attempt 的证据组成。

这解决了一部分 report-level source set 问题，但它不是完整的 source lifecycle：

- 不能完整展示 search discovery。
- 不能把 candidate、run document、chunk、claim、citation 全部串起来。
- 不提供从 run source 到 workspace source 的成熟 promotion workflow。

## 3. 核心设计：三层生命周期

成熟系统应将来源分成三层生命周期：

```text
Search / Discovery
        |
        v
Candidate Sources
        |
        | fetch + parse + chunk
        v
Run Evidence Sources
        |
        | cite + bind + verify
        v
Report Citations + Claim Evidence
        |
        | user or policy promotion
        v
Workspace Sources
```

### 3.1 Candidate Sources：候选来源层

Candidate Source 是搜索和发现阶段产生的候选记录。

来源包括：

- Tavily / Serper / web search result
- direct fetch URL
- active search 找到的新链接
- iterative retrieval 扩展出的链接
- workspace source retrieval 命中的已有文档
- memory recall 命中的历史证据
- MCP/tool 返回的可引用来源

Candidate Source 不代表可信，也不代表已经摄取。它只表示系统在某个上下文里发现过这个来源。

应记录：

- URL / canonical URL
- title
- snippet
- domain
- search query
- provider
- rank / score
- source family hint
- triggered by task / coverage / claim / verifier step
- discovery stage
- fetch decision
- rejection reason
- duplicate relationship

前端建议名称：`Discovered Sources`。

### 3.2 Run Evidence Sources：运行证据来源层

Run Evidence Source 是本次 run 实际摄取、解析、chunk，并可能进入证据链的来源。

它应包装当前 run-scoped `evidence.db.documents` 和 `evidence_chunks`，并补齐 app-level read model，方便前端展示。

应记录：

- source document
- chunks
- source origin: `external_web` / `workspace` / `memory` / `active_search` / `iterative_retrieval`
- fetch status
- parse status
- source family
- quality / credibility / freshness score
- used by which DAG tasks
- used by which coverage items
- used by which claims
- used by which citations
- citation count
- claim count
- whether external or workspace

前端建议名称：`Run Sources` 或 `Evidence Sources`。

### 3.3 Workspace Sources：长期资料库层

Workspace Source 是用户显式保存、可复用、可管理的长期资料。

原则：

- 网络搜索结果不自动全部进入 Workspace Source。
- 被引用、被验证或用户选择的高价值 Run Source 可以 promote 到 Workspace Source。
- Promotion 必须保留 lineage，记录它来自哪次 run、哪个 run source、哪个 citation/claim/coverage。

前端建议动作：`Save to Workspace`。

## 4. 领域对象模型

### 4.1 CandidateSource

建议新增 app-level 表：`research_candidate_sources`。

```text
research_candidate_sources
  candidate_source_id TEXT PRIMARY KEY
  workspace_id TEXT NOT NULL
  research_run_id TEXT NOT NULL
  attempt_id TEXT NOT NULL
  task_id TEXT NULL
  coverage_ids_json TEXT NOT NULL DEFAULT '[]'
  claim_id TEXT NULL
  discovery_stage TEXT NOT NULL
  provider TEXT NOT NULL
  query TEXT NULL
  url TEXT NULL
  canonical_url TEXT NULL
  title TEXT NULL
  snippet TEXT NULL
  domain TEXT NULL
  rank INTEGER NULL
  score REAL NULL
  source_family_hint TEXT NULL
  source_origin TEXT NOT NULL
  decision TEXT NOT NULL
  decision_reason TEXT NULL
  duplicate_of_candidate_id TEXT NULL
  fetch_attempted INTEGER NOT NULL DEFAULT 0
  fetch_status TEXT NULL
  run_source_id TEXT NULL
  metadata_json TEXT NOT NULL DEFAULT '{}'
  discovered_at TEXT NOT NULL
  updated_at TEXT NOT NULL
```

`decision` 建议枚举：

- `pending`
- `accepted`
- `rejected`
- `duplicate`
- `policy_blocked`
- `fetch_failed`
- `parse_failed`
- `skipped`

`discovery_stage` 建议枚举：

- `dag_research`
- `coverage_gap_repair`
- `active_search`
- `iterative_retrieval`
- `verifier`
- `report_followup`
- `workspace_retrieval`
- `memory_recall`

### 4.2 RunSource

建议新增 app-level read-model 表：`research_run_sources`。

它不替代 `evidence.db.documents`，而是为前端和跨 run/report 查询提供稳定索引。

```text
research_run_sources
  run_source_id TEXT PRIMARY KEY
  workspace_id TEXT NOT NULL
  research_run_id TEXT NOT NULL
  attempt_id TEXT NOT NULL
  candidate_source_id TEXT NULL
  workspace_source_id TEXT NULL
  document_id TEXT NOT NULL
  source_origin TEXT NOT NULL
  source_family TEXT NULL
  url TEXT NULL
  canonical_url TEXT NULL
  title TEXT NULL
  domain TEXT NULL
  publisher TEXT NULL
  published_at TEXT NULL
  fetched_at TEXT NULL
  fetch_status TEXT NOT NULL
  parse_status TEXT NOT NULL
  chunk_count INTEGER NOT NULL DEFAULT 0
  evidence_count INTEGER NOT NULL DEFAULT 0
  citation_count INTEGER NOT NULL DEFAULT 0
  claim_count INTEGER NOT NULL DEFAULT 0
  task_ids_json TEXT NOT NULL DEFAULT '[]'
  coverage_ids_json TEXT NOT NULL DEFAULT '[]'
  quality_score REAL NULL
  credibility_score REAL NULL
  freshness_score REAL NULL
  citation_safe INTEGER NOT NULL DEFAULT 0
  promoted_workspace_source_id TEXT NULL
  promotion_status TEXT NOT NULL DEFAULT 'not_promoted'
  metadata_json TEXT NOT NULL DEFAULT '{}'
  created_at TEXT NOT NULL
  updated_at TEXT NOT NULL
```

`source_origin` 建议枚举：

- `workspace`
- `external_web`
- `active_search`
- `iterative_retrieval`
- `memory`
- `mcp`
- `manual_url`

`promotion_status` 建议枚举：

- `not_promoted`
- `queued`
- `promoted`
- `promotion_failed`
- `ignored`

### 4.3 RunSourceChunk

可以先不新增 chunk 表，直接从 run-scoped `evidence.db.evidence_chunks` 读取。但为了前端性能，二期可增加 read-model 索引：

```text
research_run_source_chunks
  run_source_chunk_id TEXT PRIMARY KEY
  run_source_id TEXT NOT NULL
  research_run_id TEXT NOT NULL
  attempt_id TEXT NOT NULL
  document_id TEXT NOT NULL
  chunk_id TEXT NOT NULL
  section_title TEXT NULL
  page_num INTEGER NULL
  char_start INTEGER NULL
  char_end INTEGER NULL
  token_count INTEGER NULL
  text_preview TEXT NULL
  retrieval_score REAL NULL
  rerank_score REAL NULL
  used_by_task_ids_json TEXT NOT NULL DEFAULT '[]'
  used_by_coverage_ids_json TEXT NOT NULL DEFAULT '[]'
  used_by_claim_ids_json TEXT NOT NULL DEFAULT '[]'
  used_by_citation_keys_json TEXT NOT NULL DEFAULT '[]'
  metadata_json TEXT NOT NULL DEFAULT '{}'
```

### 4.4 EvidenceMap

Evidence Map 是连接层，不一定一开始做成单表，但最终应该能表达：

```text
source -> chunk -> retrieval event -> DAG task -> coverage item -> claim -> citation -> report paragraph
```

建议逐步落地为几个 mapping 表或 read-model payload：

```text
research_task_source_usage
  usage_id
  research_run_id
  attempt_id
  task_id
  run_source_id
  chunk_ids_json
  retrieval_event_id
  usage_count

research_coverage_source_usage
  usage_id
  research_run_id
  attempt_id
  coverage_id
  run_source_id
  chunk_ids_json
  evidence_count

research_claim_source_usage
  usage_id
  research_run_id
  attempt_id
  claim_id
  run_source_id
  chunk_ids_json
  support_level
  verdict

research_citation_source_usage
  usage_id
  report_version_id
  citation_key
  research_run_id
  attempt_id
  run_source_id
  chunk_ids_json
  quote_span_json
```

## 5. 后端数据流

### 5.1 Discovery 写入

所有候选来源产生点都应写入 CandidateSource：

- candidate provider search
- retrieval broker fallback
- direct fetch
- Tavily/Serper results
- active search query result
- iterative retrieval result
- workspace retrieval hit
- memory recall hit

初始写入：

```text
decision = pending
fetch_attempted = false
```

当系统选择进入 fetch/ingestion：

```text
decision = accepted
fetch_attempted = true
```

当被策略过滤：

```text
decision = policy_blocked
decision_reason = blocked_source_family / excluded_domain / low_quality_web
```

当去重：

```text
decision = duplicate
duplicate_of_candidate_id = ...
```

### 5.2 Ingestion 写入

网络来源被 full-text ingestion 成功后：

1. 写入 run-scoped `evidence.db.documents`
2. 写入 run-scoped `evidence.db.evidence_chunks`
3. 创建或更新 `research_run_sources`
4. 回填 `research_candidate_sources.run_source_id`

Workspace source 参与 run 时：

1. 从 source scope snapshot 得到 `workspace_source_id` 和 `document_id`
2. 在 `research_run_sources` 创建 `source_origin=workspace` 记录
3. 检索命中 chunk 后更新 usage/citation/count

### 5.3 Retrieval / Task Usage 写入

每次 DAG task retrieval 应写入：

- retrieval query
- source families
- provider attempts
- selected documents
- selected chunks
- task -> source usage
- coverage -> source usage

现有 `retrieval_trace.json`、`retrieval_broker_trace.json`、`source_routing_trace.json` 可继续作为 raw artifact，但前端应优先读取结构化 read model。

### 5.4 Claim / Citation 绑定写入

Claim-bound writer 和 verifier 产生结果时，应更新：

- claim -> chunk
- claim -> run source
- citation -> chunk
- citation -> run source
- report paragraph -> citation

对于 verified profile，应额外标记：

- red verdict
- blue verdict
- resolved / unresolved
- active search repaired
- iterative retrieval repaired

### 5.5 Promotion 写入

Promotion 不是复制一个 URL 字符串，而是将 RunSource 作为来源创建 WorkspaceSource。

流程：

```text
RunSource
  -> create SourceAsset if needed
  -> create WorkspaceSource
  -> run workspace ingestion or reuse clean text/chunks if eligible
  -> update RunSource.promoted_workspace_source_id
  -> record promotion lineage
```

建议新增表：

```text
workspace_source_promotions
  promotion_id TEXT PRIMARY KEY
  workspace_id TEXT NOT NULL
  research_run_id TEXT NOT NULL
  attempt_id TEXT NOT NULL
  run_source_id TEXT NOT NULL
  workspace_source_id TEXT NULL
  requested_by TEXT NOT NULL
  promotion_mode TEXT NOT NULL
  promotion_reason TEXT NULL
  status TEXT NOT NULL
  error_code TEXT NULL
  error_message TEXT NULL
  created_at TEXT NOT NULL
  completed_at TEXT NULL
```

`promotion_mode`：

- `single_source`
- `selected_sources`
- `all_cited_sources`
- `official_and_academic`
- `verified_sources`
- `coverage_sources`

## 6. API 设计

### 6.1 Discovery API

```text
GET /api/workspaces/{workspace_id}/research-runs/{run_id}/sources/discovered
```

Query params：

- `attempt_id`
- `task_id`
- `coverage_id`
- `claim_id`
- `provider`
- `decision`
- `stage`

Response：

```json
{
  "items": [
    {
      "candidate_source_id": "cand_...",
      "task_id": "T1",
      "coverage_ids": ["COV_001"],
      "provider": "tavily",
      "query": "A2A protocol official documentation",
      "url": "https://...",
      "title": "...",
      "snippet": "...",
      "domain": "googleblog.com",
      "rank": 1,
      "score": 0.82,
      "decision": "accepted",
      "decision_reason": null,
      "fetch_status": "success",
      "run_source_id": "rs_..."
    }
  ],
  "summary": {
    "total": 42,
    "accepted": 12,
    "rejected": 8,
    "duplicates": 10,
    "fetch_failed": 2
  }
}
```

### 6.2 Run Sources API

```text
GET /api/workspaces/{workspace_id}/research-runs/{run_id}/sources/run
```

Response：

```json
{
  "items": [
    {
      "run_source_id": "rs_...",
      "document_id": "DOC_...",
      "source_origin": "external_web",
      "source_family": "official_doc",
      "url": "https://...",
      "title": "...",
      "domain": "...",
      "fetch_status": "success",
      "parse_status": "success",
      "chunk_count": 18,
      "citation_count": 4,
      "claim_count": 3,
      "task_ids": ["T1", "T3"],
      "coverage_ids": ["COV_001", "COV_002"],
      "quality_score": 0.84,
      "promotion_status": "not_promoted"
    }
  ],
  "summary": {
    "total": 14,
    "external": 10,
    "workspace": 4,
    "cited": 8,
    "promoted": 1
  }
}
```

### 6.3 Run Source Detail API

```text
GET /api/workspaces/{workspace_id}/research-runs/{run_id}/sources/run/{run_source_id}
```

Response includes：

- source metadata
- candidate lineage
- chunks
- used by tasks
- used by coverage
- used by claims
- used by citations
- raw trace artifact links

### 6.4 Evidence Map API

```text
GET /api/workspaces/{workspace_id}/research-runs/{run_id}/evidence-map
```

Query params：

- `view=coverage|task|claim|citation|source`
- `coverage_id`
- `task_id`
- `claim_id`
- `citation_key`
- `run_source_id`

### 6.5 Promotion API

```text
POST /api/workspaces/{workspace_id}/research-runs/{run_id}/sources/promotions
```

Request：

```json
{
  "mode": "selected_sources",
  "run_source_ids": ["rs_1", "rs_2"],
  "reason": "Save cited official sources for future research",
  "trusted_reusable": true
}
```

Response：

```json
{
  "promotion_id": "promo_...",
  "status": "queued",
  "items": [
    {
      "run_source_id": "rs_1",
      "workspace_source_id": null,
      "status": "queued"
    }
  ]
}
```

## 7. 前端设计

### 7.1 Research Run Sources Tab

在 research run / research flow 页面增加主 tab：

```text
Sources
  - Discovery
  - Run Sources
  - Evidence Map
  - Save to Workspace
```

### 7.2 Discovery

目标：展示搜索发现过程。

布局：

- 左侧 query/task/coverage filter。
- 中间 candidate source table。
- 右侧 candidate detail drawer。

表格列：

- status / decision
- title
- domain
- provider
- query
- rank / score
- task
- coverage
- fetch status
- reason

用户能回答：

- 系统搜了什么？
- 为什么某个来源没被用？
- 哪些 query 导致了高质量来源？

### 7.3 Run Sources

目标：展示本次真正摄取进 evidence store 的来源。

表格列：

- title
- origin
- family
- domain
- chunks
- citations
- claims
- coverage
- tasks
- quality
- promotion status

详情抽屉：

- metadata
- chunks
- citations using this source
- claims using this source
- retrieval events
- candidate lineage
- raw artifact links

### 7.4 Evidence Map

目标：展示 source/chunk/task/coverage/claim/citation 的关系。

第一版可以不是复杂图形，而是几种聚合视图：

- by Coverage：每个 coverage 使用了哪些 sources/chunks。
- by Task：每个 DAG task 使用了哪些 sources/chunks。
- by Claim：每个 claim 的 supporting / contradicting evidence。
- by Citation：每个 citation 指向哪些 chunks。
- by Source：每个 source 支撑哪些 claims/citations。

### 7.5 Save to Workspace

目标：将高价值 Run Sources 沉淀为长期 Workspace Sources。

推荐筛选器：

- cited only
- official / academic
- verifier accepted
- high quality
- selected coverage
- selected task

动作：

- Save selected
- Save all cited
- Save official/academic cited
- Mark ignored

### 7.6 Citation / Claim Drawer

报告页面点击 citation 时，不应只展示 source URL，而应展示：

```text
citation
  -> report paragraph
  -> claim
  -> supporting chunks
  -> run source
  -> retrieval query
  -> task / coverage
```

## 8. Source Scope 行为规则

### 8.1 Workspace Only

```text
workspace_only
```

行为：

- 只使用 ready workspace sources。
- 不调用外部 search provider。
- Candidate Sources 可以记录 workspace retrieval hits。
- Run Sources 全部为 `source_origin=workspace`。

### 8.2 Workspace + Web

```text
workspace_web
```

行为：

- 同时允许 workspace retrieval 和 external search。
- Candidate Sources 包含 workspace hits 和 web candidates。
- Run Sources 可同时包含 `workspace` 和 `external_web`。

### 8.3 Web For Gaps

```text
web_for_gaps
```

行为：

- 优先使用 workspace sources。
- 当 workspace evidence 不足、coverage weak/missing、claim unsupported 时才触发 external search。
- CandidateSource 必须记录触发原因：
  - `workspace_insufficient`
  - `coverage_gap`
  - `claim_unsupported`
  - `verifier_repair`

这是最符合“用户上传资料优先，不够再补网”的模式。

## 9. 与现有模块的关系

### 9.1 Workspace Source

现有 `workspace_sources` 不应被网络 search 自动写入。

它只接收：

- 用户上传/添加资料。
- 附件 promote。
- Run Source promotion。

### 9.2 EvidenceStore

现有 run-scoped EvidenceStore 继续作为证据事实来源。

新增 read model 应从 EvidenceStore 抽取：

- documents
- chunks
- evidence rows
- retrieval events
- claim bindings
- citation bindings

### 9.3 Report Versioning

`report_version_sources` 继续表示报告版本由哪些 run/attempt 组成。

Source Lifecycle 新增：

- report citation 到 run source/chunk 的更细粒度映射。
- report source set 到 Run Sources 的可视化。

### 9.4 Verifier

Verified profile 下，应将以下结果写入 Evidence Map：

- claim extraction
- claim evidence binding
- red verdict
- blue verdict
- active search sources
- iterative retrieval sources
- unresolved claims

## 10. 实施阶段

### Phase 1：Run Sources 可视化

目标：先解决“本次研究实际摄取了哪些来源”。

后端：

- 新增 `research_run_sources` read model。
- 从 run-scoped `evidence.db.documents` 抽取 document metadata。
- 聚合 chunk count、citation count、coverage ids、task ids。
- 新增 Run Sources API。

前端：

- 在 Research Run / Research Flow 增加 `Run Sources` tab。
- 支持 source detail drawer。
- 支持从 citation 跳到 run source。

验收：

- DRB-69 Deep run 完成后，前端能看到本次摄取的 web/workspace sources。
- 每个 source 能看到 chunk count、citation count、task/coverage 使用关系。
- 用户不再误以为“网络摄取没有进入任何 source”。

### Phase 2：Discovery Trace

目标：解决“系统搜索到了什么、为什么用了/没用”。

后端：

- 新增 `research_candidate_sources`。
- 接入 candidate provider、retrieval gateway、active search、iterative retrieval。
- 写入 accepted/rejected/duplicate/fetch_failed 状态。

前端：

- 增加 Discovery tab。
- 按 query/task/provider/decision 过滤。
- 展示 rejection reasons。

验收：

- 每个外部 search query 都能看到候选来源列表。
- 被拒绝或失败的来源有原因。
- 被接受的 candidate 能跳转到 Run Source。

### Phase 3：Evidence Map

目标：把 source/chunk/task/coverage/claim/citation 串成完整证据链。

后端：

- 聚合 task -> source/chunk usage。
- 聚合 coverage -> source/chunk usage。
- 聚合 claim -> source/chunk usage。
- 聚合 citation -> source/chunk usage。
- 提供 Evidence Map API。

前端：

- 增加 Evidence Map tab。
- 支持 by coverage / by task / by claim / by citation / by source。
- Citation drawer 展示完整 trace。

验收：

- 报告中任一 citation 可回溯到 run source 和 chunk。
- 任一 coverage 可查看支撑它的 sources/chunks。
- Verified run 可查看每个 claim 的 evidence bindings。

### Phase 4：Promotion Workflow

目标：将高价值 Run Sources 沉淀为 Workspace Sources。

后端：

- 新增 `workspace_source_promotions`。
- 支持 selected/cited/official-academic/verified promotion。
- 复用现有 WorkspaceSourceService 和 ingestion pipeline。
- 保留 promotion lineage。

前端：

- 增加 Save to Workspace tab。
- 支持批量保存。
- 展示 promotion status。
- Workspace Source 详情展示 promoted-from lineage。

验收：

- 用户可以将某个 cited run source 保存为 workspace source。
- 保存后 Source Library 出现新 source，并可被后续研究检索。
- Workspace Source 能显示来源 run/report/citation。

## 11. 关键边界和策略

### 11.1 不自动污染 Workspace Source

默认规则：

```text
external web ingestion -> run evidence only
```

只有以下情况进入 Workspace Source：

- 用户手动保存。
- 用户选择 “Save all cited sources”。
- workspace policy 明确开启 auto-promotion。
- 管理员/团队策略要求官方/学术来源自动沉淀。

### 11.2 Citation 必须绑定 chunk

成熟系统不能只保存 citation URL。

最低要求：

```text
citation_key -> document_id -> chunk_id -> run_source_id
```

Verified profile 下应进一步绑定：

```text
citation_key -> claim_id -> evidence_binding -> chunk_id
```

### 11.3 Run Evidence 不依赖 Workspace Source 状态

即使 Workspace Source 被删除或更新，历史 run/report 的 evidence trace 仍应可读。

这是 run-scoped evidence store 的价值。

### 11.4 Promotion 不应破坏历史证据

Promote 到 Workspace Source 是新增长期资料，不改变原 run evidence。

历史 report citation 仍指向原 run source/chunk。

### 11.5 Web For Gaps 必须可解释

`web_for_gaps` 模式下，每个 external candidate 都应记录触发原因：

- workspace recall too low
- missing coverage
- weak coverage
- unsupported claim
- verifier active search

否则用户无法判断系统为什么上网。

## 12. 验收矩阵

| 场景 | 期望 |
| --- | --- |
| Workspace Only + 上传资料 | Run Sources 只显示 workspace sources |
| Workspace + Web | Run Sources 同时显示 workspace 和 external sources |
| Web For Gaps 且 workspace 足够 | 不触发 external candidates，或 external_invoked=false |
| Web For Gaps 且 coverage missing | Discovery 记录 external search trigger reason |
| Deep run | 显示 candidate/run source/task/coverage/citation 基础链路 |
| Verified Lite | 增加 claim/evidence binding 视图 |
| Verified Standard | 增加 active search discovered/run sources |
| Verified Full | 增加 iterative retrieval discovered/run sources |
| Citation click | 可回溯到 chunk/source/task/coverage |
| Promote cited source | Workspace Source Library 出现新 source，并记录 lineage |

## 13. 推荐最小可交付版本

如果只做一个最小但明显提升的版本，建议先做：

1. Run Sources API
2. Run Sources 前端 tab
3. Citation -> Run Source -> Chunk drawer
4. Save selected Run Source to Workspace

暂时不做完整 Discovery Trace，也不做复杂图谱 UI。

最小版本的用户价值已经很高：

- 用户能看到网络摄取确实进入了本次研究证据库。
- 用户能区分 run evidence 和 workspace source。
- 用户能将有价值来源保存为长期资料。
- 后续再扩展 Discovery 和 Evidence Map 不会推翻架构。

## 14. 结论

AgentX 更成熟的 source 设计不应该问“网络摄取要不要进入 source”，而应该明确：

```text
网络搜索结果默认进入 Candidate Sources。
成功摄取并参与研究的来源进入 Run Evidence Sources。
被引用、被验证或用户认可的来源可以 promote 到 Workspace Sources。
```

这个方案同时解决：

- 深度研究的可追溯性。
- 证据链复现。
- 工作区资料库长期整洁。
- 高价值来源沉淀。
- 前端对底层研究过程的完整解释能力。

最终系统应让用户自然理解：

```text
Discovered Sources 是系统发现过的。
Run Sources 是本次研究实际用过的。
Workspace Sources 是我确认要长期保存的。
Evidence Map 是它们如何支撑报告的证据链。
```
