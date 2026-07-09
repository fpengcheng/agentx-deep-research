# AgentX Deep Research

AgentX Deep Research 是一个本地优先的深度研究工作台，面向“资料摄取、证据检索、研究规划、报告生成、引用追溯、验证审计”的完整研究流程。

它把 Workspace 资料库、文档解析、证据 chunk、DAG 研究任务、来源追踪、citation 绑定和报告阅读整合在一个 FastAPI + React 应用中，适合做可追溯的研究报告、技术调研、论文/资料分析和企业内部知识研究。

## 功能概览

- **Workspace 资料库**：按 workspace 隔离 sources、runs、reports 和 verification ledger。
- **多格式资料摄取**：支持 PDF、DOCX、Markdown、HTML、CSV、XLSX、TXT、URL 等资料。
- **结构化解析与 Chunk**：将文档解析为 title、heading、text、table、visual、equation 等 evidence chunks。
- **Run Evidence Store**：每次 research run 生成独立 evidence 数据，支持复现和追溯。
- **Coverage + DAG Research**：把研究目标拆成 coverage items 和 DAG tasks，按任务收集证据。
- **Web Search / Workspace Retrieval**：结合已有 workspace sources 和外部搜索结果构建研究上下文。
- **Citation-bound Report**：最终报告中的引用可以回溯到 source、chunk、claim 和 evidence path。
- **Red-Blue Verification**：支持生成后 claim audit、citation trace、coverage trace 和 verification artifacts。
- **前端研究工作台**：提供 source library、chunk inspector、research flow、evidence map、report reader 和 audit view。

## Demo

### 1. Workspace 首页

每个 workspace 拥有独立的资料库、研究运行、报告和验证记录。

![Workspace 首页](assets/1.png)

### 2. Source Library

资料库支持多类型 source 管理、索引状态、chunk 数量、筛选和重解析入口。

![Source Library](assets/2.png)

### 3. Chunk Inspector

上传或抓取的资料会被解析成可检索、可引用的 evidence chunks，并保留页码、章节、类型和预览信息。

![Chunk Inspector](assets/3.1.png)

### 4. Visual Chunk

PDF 中的图像、图示和视觉区域可以作为 visual evidence 展示，并与原始页面预览对应。

![Visual Chunk](assets/3.2.png)

### 5. Table Chunk

表格会作为独立结构化 evidence 展示，便于后续检索、引用和报告生成。

![Table Chunk](assets/3.3.png)

### 6. Research Flow

研究流程展示研究主题、source policy、coverage、DAG task、evidence、citation 和报告生成状态。

![Research Flow](assets/5.1.png)

### 7. Interactive Evidence Graph

Evidence Graph 展示 source、claim、citation 和 chunk 之间的连接关系，可用于检查证据路径。

![Interactive Evidence Graph](assets/7.1.png)

### 8. Coverage / Task Evidence Map

Coverage 和 task 维度可以查看每个研究目标使用了哪些 source、evidence 和 citation。

![Coverage Task Evidence Map](assets/7.2.png)

### 9. Report Reader

报告阅读页保留 citation inspector，点击引用可以查看对应证据上下文。

![Report Reader](assets/8.1.png)

### 10. Verification Audit

验证页展示 run config、manifest、coverage trace、retrieval trace、source routing 等审计 artifacts。

![Verification Audit](assets/9.png)

## 快速启动

安装后端依赖：

```bash
uv sync
```

安装前端依赖：

```bash
cd frontend
npm install
cd ..
```

创建环境配置：

```bash
cp .env.example .env
```

启动完整工作台：

```bash
./scripts/dev_workspace_app.sh
```

打开前端：

```text
http://127.0.0.1:5173/workspaces
```

`dev_workspace_app.sh` 会同时启动后端 API、后台 worker 和 Vite 前端。停止时按 `Ctrl+C`。

## 常用配置

主要配置通过 `.env` 提供。常用变量如下：

```bash
OPENAI_API_KEY=
OPENAI_BASE_URL=
ANTHROPIC_API_KEY=
GOOGLE_API_KEY=
DEEPSEEK_API_KEY=
DASHSCOPE_API_KEY=

SEARCH_API=
TAVILY_API_KEY=
SERPER_API_KEY=

SUMMARIZATION_MODEL=
RESEARCH_MODEL=
COMPRESSION_MODEL=
FINAL_REPORT_MODEL=
```

可选视觉模型配置：

```bash
VISION_DEFAULT=qwen3vl_flash
VLM_PROVIDER=qwen3vl_flash
VLM_API_KEY_ENV=DASHSCOPE_API_KEY
VLM_TEMPERATURE=0.1
VLM_MAX_TOKENS=1024
```

## RAG Profiles

| Profile | 说明 |
| --- | --- |
| `baseline` | 基础研究流程 |
| `dag_snippet` | DAG planning + snippet 证据 |
| `dag_fulltext` | 全文摄取 + chunk 检索 |
| `dag_fulltext_claim_bound` | claim-bound 写作 + citation context |
| `dag_fulltext_claim_bound_verified` | claim-bound 写作 + Red-Blue verification |

## 下一步：Agent QA

AgentX 的下一步重点是增强报告后的 Agent QA，让用户可以围绕 workspace sources、research runs、final reports 和新增资料继续提问。

计划中的 QA 设计包括：

- **Source-aware QA**：支持指定单个 source、一组 sources、整个 workspace，或某次 research run 的 evidence scope。
- **Report-aware QA**：围绕已生成报告继续追问，回答时能引用报告中的 citation、claim 和 chunk evidence。
- **Document comparison QA**：上传新资料后，可以对比新文档与已有 workspace 资料、历史报告或指定 run evidence 的差异。
- **Evidence-grounded answer**：回答不局限于严格引用模式，但会区分“证据支持内容”“基于证据的推理”和“开放性分析”。
- **Follow-up memory**：在同一 QA thread 内保留用户问题、已选 source scope、已引用 evidence 和中间结论。
- **Tool-backed reasoning**：QA 可调用 retrieval、source inspector、chunk inspector、report citation resolver 和 verification artifacts。
- **Answer modes**：支持简答、详细解释、对比表、证据列表、风险/限制分析等输出形态。

目标是让 QA 成为深度研究后的交互分析层，而不是只做简单的报告摘要或固定模板回答。

## 项目结构

```text
src/open_deep_research/        深度研究内核、DAG、检索、写作、验证
src/open_deep_research_app/    FastAPI 工作台后端和应用服务
frontend/                      React 前端工作台
configs/                       source policy、ingestion preset 等配置
scripts/                       本地开发、验收和工具脚本
assets/                        README demo 截图
```

## 开发检查

后端：

```bash
uv run ruff check src scripts
uv run mypy src
```

前端：

```bash
cd frontend
npm run typecheck
npm run build
```

## License

见 [LICENSE](LICENSE)。
