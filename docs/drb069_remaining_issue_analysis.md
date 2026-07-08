# DRB-69 剩余未修问题分析

## 问题结论

在最新配置下，`drb_069` 单题运行已经证明：

- 网页搜索层是通的
- 全文摄入层是通的
- chunk 生成是通的
- retrieval 是通的
- final report 生成是通的

但 **claim verifier 仍然失败**。

这次失败的**直接原因**不是 parent chunk contract，而是：

```text
某些没有 citation marker 的长 claim，在 verifier 绑定阶段会走 chunk retriever 的 dense retrieval。
这一步会对 claim 文本做 embedding。
其中至少有一条 claim 的文本长度超过了 DashScope `text-embedding-v4` 的输入限制，
导致 embedding API 返回 400 InvalidParameter。
随后系统因为 `disable_embedding_when_mock = true` 不允许静默 fallback 到 mock，
于是整个 claim binding 阶段中断。
```

---

## 这次运行的直接证据

单题运行目录：

- [data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614](/Users/pcfang/deepresearch-agent-x/open_deep_research/data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614:1)

关键结果文件：

- [results.jsonl](/Users/pcfang/deepresearch-agent-x/open_deep_research/data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614/runs/results.jsonl:1)
- [red_blue_audit.json](/Users/pcfang/deepresearch-agent-x/open_deep_research/data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614/runs/traces/drb_069/red_blue_audit.json:1)
- [claims.json](/Users/pcfang/deepresearch-agent-x/open_deep_research/data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614/runs/traces/drb_069/claims.json:1)
- [claim_evidence_bindings.json](/Users/pcfang/deepresearch-agent-x/open_deep_research/data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614/runs/traces/drb_069/claim_evidence_bindings.json:1)
- [citation_render_trace.json](/Users/pcfang/deepresearch-agent-x/open_deep_research/data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614/runs/traces/drb_069/citation_render_trace.json:1)
- [evidence.db](/Users/pcfang/deepresearch-agent-x/open_deep_research/data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614/runs/traces/drb_069/evidence.db:1)

### 结果摘要

`results.jsonl` 中的最终失败原因是：

```text
claim_records_missing_for_claim_verifier_run
```

但 `red_blue_audit.json` 里记录的**真正底层异常**是：

```text
Dense retrieval resolved to mock embeddings while disable_embedding_when_mock=True.
Original embedding error:
Error code: 400 - InvalidParameter: Range of input length should be [1, 8192]
```

这说明：

1. verifier 在绑定 claim 到证据时，触发了 dense retrieval
2. dense retrieval 调 embedding API 时，因为输入太长被 DashScope 拒绝
3. 系统本来尝试 fallback，但又被 `disable_embedding_when_mock=True` 拦住
4. binding 阶段整体失败

---

## 为什么说搜索和摄入已经跑通

这次不是“根本没跑起来”，因为 `evidence.db` 里已经有真实数据：

- `documents = 13`
- `evidence_chunks = 1542`
- `retrieval_events = 6`
- `chunk_scores = 31`

这意味着：

- 搜索 provider 至少拿回了一批结果
- 全文抓取和落库发生了
- chunking 发生了
- retrieval trace 写入了

所以失败不在搜索前段，而是在 **verifier -> claim binding** 这一后段。

---

## 失败链路：从 final report 到 verifier 崩溃

下面按代码链路解释这件事是怎么发生的。

### 1. final report 先生成，再进入 red-blue verifier

在 [src/open_deep_research/deep_researcher.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/deep_researcher.py:2998) 中，流程是：

1. 先得到 `final_report_content`
2. 调 `run_red_blue_verifier(report=final_report_content, ...)`
3. verifier 返回后，才做 citation render 和 `### Chunk Sources`

这点很重要：

**verifier 看到的是原始 final report，不是已经拼上 `Chunk Sources` 的最终渲染版。**

所以这次失败不是由 `Chunk Sources` 尾注文本直接导致的。

---

### 2. verifier 先抽 claims

在 [src/open_deep_research/verifier/pipeline.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/verifier/pipeline.py:1) 中，主流程顺序是：

1. `extract_claims_for_verifier(...)`
2. `bind_claims_to_evidence(...)`
3. `scan_claim_risks(...)`
4. `review_claims_with_red_agent(...)`
5. `_persist_claim_support_trace(...)`

这次运行里：

- `claims.json` 存在
- 说明第 1 步已经跑过

但：

- `claim_evidence_bindings.json = []`
- `rule_flags.json = []`
- `red_verdicts.json = []`

说明第 2 步就已经出问题，后面的 rule scan / verdict 没有真正建立起来。

---

### 3. claim extractor 产出了非常长的 claim

在 [src/open_deep_research/verifier/claim_extractor.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/verifier/claim_extractor.py:1) 中，`extract_claims()` 是基于段落/句子拆分的启发式抽取。

它的问题不是“抽不出来”，而是：

- 会把某些很长的 source-style 段落当作 claim
- 不会限制 claim 文本长度

从这次的 [claims.json](/Users/pcfang/deepresearch-agent-x/open_deep_research/data/eval_results/drb_mini_eval/drb069-single-latest-smoke-20260614/runs/traces/drb_069/claims.json:1) 可以直接看到：

- 有些 claim 已经不像“一句可验证的结论”
- 更像“整段论文标题 + 摘要开头”或者“整段博客标题 + 说明”

这意味着：

**claim extractor 允许非常长的 claim 进入后续 binding。**

---

### 4. 没有 citation marker 的 claim，会走 chunk retriever fallback

在 [src/open_deep_research/verifier/evidence_binder.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/verifier/evidence_binder.py:1) 中，`bind_claims_to_evidence()` 的逻辑是：

- 如果 claim 有 `citation_markers`
  - 优先尝试 marker binding
- 如果 claim 没有 marker
  - 调 `HybridChunkRetriever.retrieve(query=claim.claim_text, ...)`

这就是关键。

因为这批超长 claim 中，有很多本来就没有可用 marker，于是系统会直接把整条 claim 文本送进 chunk retriever。

---

### 5. chunk retriever 在 dense path 上会调用 embedding

在 [src/open_deep_research/retrieval/chunk_retriever.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/retrieval/chunk_retriever.py:1) 中：

- 对支持 dense 的 ranking profile，会走 embedding
- 当前配置里：
  - `embedding_provider = openai_compatible`
  - `embedding_model = text-embedding-v4`
  - `embedding_base_url = https://dashscope.aliyuncs.com/compatible-mode/v1`

所以这一步实际会调用 DashScope 兼容接口做 embedding。

---

### 6. DashScope 返回“输入长度超限”

这次 `red_blue_audit.json` 里记录的底层 provider 错误是：

```text
Error code: 400 - InvalidParameter:
Range of input length should be [1, 8192]
```

这说明至少有一条 claim 文本长度超出了 embedding 接口允许范围。

也就是说，问题不是 provider key 丢了，不是网络超时，而是：

**输入本身太长。**

---

### 7. 为什么异常没有被“温和降级”而是直接打断 verifier

因为当前配置里显式打开了：

```text
disable_embedding_when_mock = true
```

在 [src/open_deep_research/retrieval/chunk_retriever.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/retrieval/chunk_retriever.py:1) 里，这意味着：

- 如果真实 embedding 失败
- 即使 fallback provider 是 mock
- 也不允许悄悄继续
- 会直接抛出 `RuntimeError`

所以这条链最终变成：

1. 长 claim 进入 dense retrieval
2. embedding API 400
3. fallback 到 mock
4. `disable_embedding_when_mock=True`
5. retriever 主动抛异常
6. verifier binding 被整体打断

---

### 8. 为什么最后表现成 `claims = 0 / claim_support = 0`

这是因为在 [src/open_deep_research/verifier/pipeline.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/verifier/pipeline.py:1) 里，`ClaimRecord / ClaimSupportRecord` 的持久化发生在 binding / verdict 之后。

当 binding 阶段就被异常打断时：

- `claims.json` 这种 artifact 还能从失败分支里写出来
- 但真正写入 `evidence.db` 的 `claims` 和 `claim_support` 不会成功落库

所以你看到的是：

- `claims.json` 存在
- `claim_evidence_bindings.json = []`
- `evidence.db` 里 `claims = 0`
- `evidence.db` 里 `claim_support = 0`

这不是数据库层 bug，而是 pipeline 在持久化前失败了。

---

## 这个问题和 parent chunk contract 修复是什么关系

它们是**两个不同层面的剩余问题**。

### 1. parent chunk contract 问题
这是刚修掉的那一个：

- writer / outline 不能输出 non-citable parent chunk marker
- 修复文件：
  - [src/open_deep_research/evidence/citation_contract.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/evidence/citation_contract.py:1)
  - [src/open_deep_research/coverage/coverage_evidence_pack_builder.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/coverage/coverage_evidence_pack_builder.py:1)
  - [src/open_deep_research/writer/claim_bound_writer.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/writer/claim_bound_writer.py:1)

这个问题会导致：

- 报告里出现 invalid parent chunk citation
- `citation_render_trace.json` 里出现大量 `non_citable_chunk`

### 2. 这次剩余问题
这是这份文档现在主要分析的：

- 超长 claim 进入 verifier dense retrieval
- 触发 embedding length limit
- 因禁 mock 而抛异常

这个问题会导致：

- binding 整体失败
- `claim_evidence_bindings.json` 为空
- `evidence.db claims / claim_support = 0`

所以：

**Parent chunk 修复是必要的，但它并不能自动修掉“超长 claim -> dense retrieval abort”这个问题。**

---

## 这是“设计矛盾”还是“代码错误”

更准确地说，是 **一条没有补齐的鲁棒性缺口**。

### 设计上没有冲突的部分

- `disable_embedding_when_mock = true`
  这个设计本身没错，尤其在你要求不浪费真实实验的时候，它是正确的。

- verifier 对没有 marker 的 claim 用 retriever fallback
  这个设计本身也没错。

### 代码/实现上的缺口

真正没补齐的是这几件事：

1. `claim_extractor.py`
   - 没限制 claim 长度
   - 没把“超长 source-style 段落”裁成更小的 claim

2. `evidence_binder.py`
   - 对单条 claim 的 retrieval 失败没有隔离
   - 一条 claim 失败就能把整批 binding 打断

3. `chunk_retriever.py`
   - 在 verifier 这种 per-claim fallback 场景下，长 query 没有预裁剪/降级保护

所以这更像是：

**“claim-level retrieval 输入没有长度防护，而严格禁 mock 又把这个问题放大成了整批 verifier 失败。”**

---

## 最终一句话

**这次剩余未修问题的本质，不是搜索失败，不是 parent chunk 本身，而是 verifier 在处理无 citation marker 的超长 claim 时，会把整条 claim 直接送进 dense retrieval 做 embedding；当输入超出 DashScope `text-embedding-v4` 限制后，系统又因为 `disable_embedding_when_mock=True` 拒绝降级到 mock，最终直接中断 claim binding，导致 `claim_evidence_bindings.json` 为空、`evidence.db` 里 `claims/claim_support` 为 0，并被 mini-eval gate 判为 `claim_records_missing_for_claim_verifier_run`。**

---

## 下一步应该修哪里

如果后面要修这个剩余问题，最应该看的不是搜索层，而是：

- [src/open_deep_research/verifier/claim_extractor.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/verifier/claim_extractor.py:1)
- [src/open_deep_research/verifier/evidence_binder.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/verifier/evidence_binder.py:1)
- [src/open_deep_research/retrieval/chunk_retriever.py](/Users/pcfang/deepresearch-agent-x/open_deep_research/src/open_deep_research/retrieval/chunk_retriever.py:1)

最可能的修法方向是：

1. claim extractor 限制单条 claim 最大长度
2. evidence binder 对单条 claim 的 chunk retriever 失败做隔离，不要整批中断
3. dense retrieval 对 verifier claim query 做长度裁剪或安全降级

这几个是下一条独立修复线，不属于这次 parent chunk contract 修复本身。### End Patch
