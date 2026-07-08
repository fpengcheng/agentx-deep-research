# AgentX Deep Research

AgentX Deep Research 是一个本地优先的深度研究工作台，基于原始 `open_deep_research` LangGraph 框架扩展而来。项目把文档摄取、证据检索、研究规划、DAG 任务执行、报告生成和生成后验证整合到一个 FastAPI + React 应用中。

它适合用于需要“上传资料、检索证据、规划研究、生成带引用报告”的研究型工作流。

## 核心功能

- **Workspace 资料库**：支持上传和管理 PDF、DOCX、Markdown、HTML、CSV、XLSX、纯文本等资料。
- **文档摄取与清洗**：把文档解析、清洗、归一化，并切分成结构化 evidence chunks。
- **DeepDoc 风格解析**：内置本地 PDF 解析运行时，路径为 `src/open_deep_research/vendor/deepdoc_runtime/`。
- **证据检索**：基于 SQLite 的全文检索，保留 chunk 元数据、来源链路、引用信息和检索 trace。
- **研究规划**：支持澄清问题、生成 research brief、coverage planning 和 DAG task planning。
- **研究执行**：支持异步任务执行、gap repair、coverage synthesis 和 coverage-aware report writing。
- **带引用报告**：报告可绑定 source chunk，并把内部 citation marker 渲染成正式引用。
- **Red-Blue 验证**：可选的生成后验证流程，包含 claim extraction、evidence binding、critique 和 revision。
- **Web 工作台**：FastAPI 后端、后台 worker、Vite + React 前端。

## Demo

下面截图来自真实前端工作台，展示的是资料上传后的 evidence workspace。示例 workspace 使用公开 Transformer 论文资料，包含一份直接添加的摘要资料和一份上传的 Markdown 论文笔记文件；系统会把资料解析、清洗、切分为 evidence chunks，供后续研究规划、检索、报告生成和验证使用。

截图中可以看到：

- `Upload File` 上传入口
- 2 个可检索 source
- 4 个已索引 chunks
- Source lifecycle、Run Evidence、Workspace Library 的分层展示

```text
Upload sources -> Parse / clean / chunk -> Build evidence -> Research -> Report -> Verify
```

![AgentX Deep Research demo](docs/assets/agentx-demo.png)

## 快速启动

安装依赖：

```bash
uv sync
cd frontend
npm install
cd ..
```

创建本地环境配置：

```bash
cp .env.example .env
```

启动完整工作台：

```bash
./scripts/dev_workspace_app.sh
```

打开：

```text
http://127.0.0.1:5173/workspaces
```

这个脚本会同时启动后端、worker 和前端。停止时按 `Ctrl+C`。

## 配置

主要后端配置在：

```text
src/open_deep_research/configuration.py
```

常用 `.env` 配置：

```bash
OPENAI_API_KEY=
OPENAI_BASE_URL=
ANTHROPIC_API_KEY=
GOOGLE_API_KEY=
DEEPSEEK_API_KEY=
DASHSCOPE_API_KEY=
TAVILY_API_KEY=
SEARCH_API=
SUMMARIZATION_MODEL=
RESEARCH_MODEL=
COMPRESSION_MODEL=
FINAL_REPORT_MODEL=
```

可选 VLM 配置：

```bash
VISION_DEFAULT=qwen3vl_flash
VLM_PROVIDER=qwen3vl_flash
VLM_API_KEY_ENV=DASHSCOPE_API_KEY
VLM_TEMPERATURE=0.1
VLM_MAX_TOKENS=1024
```

## RAG Profiles

| Profile | 作用 |
| --- | --- |
| `baseline` | 原始 flat supervisor/researcher 流程 |
| `dag_snippet` | DAG planning + snippet 级证据 |
| `dag_fulltext` | 全文摄取和 chunk 检索 |
| `dag_fulltext_claim_bound` | claim-bound 写作和 citation context |
| `dag_fulltext_claim_bound_verified` | claim-bound 写作 + Red-Blue 验证 |

## 项目结构

```text
src/open_deep_research/        核心 LangGraph agent 和 AgentX research engine
src/open_deep_research_app/    FastAPI 工作台后端
frontend/                      React 工作台前端
configs/                       source policy 和 ingestion preset
scripts/                       本地开发和检查脚本
tests/                         单元测试和集成测试
docs/                          架构和设计文档
```

重要后端模块：

```text
coverage/      coverage planning 和 evidence packs
dag/           DAG planning 和 execution
ingestion/     fetching、parsing、cleaning、chunking
retrieval/     retrieval broker 和 context construction
evidence/      SQLite evidence store 和 embeddings
writer/        report context 和 citation rendering
verifier/      Red-Blue verification pipeline
```

## 开发检查

后端：

```bash
uv run pytest
uv run ruff check src tests scripts
uv run mypy src
```

前端：

```bash
cd frontend
npm run typecheck
npm run test
npm run build
```

## Runtime Data

运行时数据不是源码，不应提交到 Git。包括本地 workspace、app database、上传文件、evidence database、模型权重、评测输出、trace 和 cache。

大文件和本地运行产物应在本地生成或按需下载，不放入仓库。

DeepDoc 模型权重不随源码提交。首次强解析 PDF 时，程序会尝试自动下载缺失权重；网络受限或需要手动准备时，请参考 `docs/deepdoc_model_assets.md`。

## License 和 Attribution

见 `LICENSE` 和 `docs/agentx_deepdoc_vendor_policy.md`。
