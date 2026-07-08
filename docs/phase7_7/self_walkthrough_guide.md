# AgentX Research Workspace MVP — 自走试用指南

> 前置：已运行 `./scripts/start-all.sh`，浏览器打开 `http://localhost:5173`

---

## 第 1 步：创建工作区

1. 打开页面，自动跳转到 `/workspaces`
2. 点右上角蓝色 **Create Workspace** 按钮
3. 输入名称：`试用`
4. 点 Create → 自动进入工作区首页

**你会看到：** 工作区名称、Source/Run/Report 数量都是 0 的卡片。

---

## 第 2 步：添加资料

1. 左侧导航点 **Sources**
2. 点右上角 **Add Text** 按钮
3. 在弹窗中填：
   - Title: `AgentX 项目介绍`
   - Content（复制下面这段）:
```
AgentX v2 是一个基于 LangGraph 的深度研究引擎。它支持 DAG 规划、异步任务执行、Coverage 覆盖度检查、Gap Repair 补充检索。工作流程为：用户上传资料 → 编译快照 → 启动研究运行 → 生成报告 → 验证报告质量。报告页面支持引用溯源，点击引用可查看原文片段。
```
4. 点 **Add** → 关闭弹窗

5. 再点 **Add URL** 按钮，输入：
   - URL: `https://github.com/langchain-ai/open_deep_research`
   - Title: `开源项目主页`

6. 观察 Sources 表格：两条记录的状态从 `<processing>` 变成 `ready`（几秒钟）

**你会看到：** 两条资料来源，status 显示 ready，chunk 数 > 0。

---

## 第 3 步：资料问答

1. 左侧导航点 **QA**
2. 点左侧 **New** 按钮创建对话
3. 点新建的对话进入
4. 右侧 Source Scope 面板确认选择了 **All ready sources**
5. 底部输入框输入：`AgentX 的工作流程是什么？`
6. 点 **Send**（或 Cmd+Enter）

7. 等待右侧 **QA Status** 面板从蓝色 `running` 变成绿色 `succeeded`
8. 对话区出现 Assistant 的 markdown 回答，底部有蓝色引用标签

9. **点引用标签** → 右侧滑出 EvidenceDrawer，显示 Source 名称、原文片段、chunk ID

**你会看到：** 完整 QA 问答循环，引用可追溯原文。

---

## 第 4 步：制定研究计划

1. 左侧导航点 **Plan / Coverage**

2. **Research Plan 区域**：点 **Create Plan**
   - Title: `AgentX 架构分析`
   - Objective: `系统分析 AgentX 引擎的架构和执行流程`
   - Research questions（一行一个）:
```
AgentX 的工作流包含哪些阶段？
DAG 规划如何分配任务？
Coverage 覆盖度和 Gap Repair 如何工作？
```
   - 点 **Create**

3. 点绿色 **Confirm Plan** 按钮 → 状态变 `confirmed`

4. **Coverage Plan 区域**：点 **Create Coverage**
   - Item 标题分别填：`工作流阶段`、`DAG 任务分配`、`覆盖度机制`
   - 点 **Create**
   - 点绿色 **Confirm Coverage** → 状态变 `confirmed`

5. **Snapshot 区域**：点蓝色 **Compile Snapshot**

**你会看到：** Plan → Coverage → Snapshot 三个状态依次变 confirmed。

---

## 第 5 步：执行研究

1. 点 Snapshot 区域的 **Start Research Run** 或左侧导航点 **Runs**
2. 在 Runs 页面点 **Start Research Run** 按钮
3. 自动跳转到 Run 详情页，状态从 `queued` → `running` → `completed`（约 1-3 分钟）

4. **探索各 Tab**:
   - **Coverage**: 查看覆盖度项目状态
   - **Tasks**: 查看 DAG 任务 ID 和状态
   - **Events**: 查看运行过程中的事件时间线
   - **Artifacts**: 查看生成的产物文件
   - **Evidence**: 查看证据列表，点 Open 可展开原文

**你会看到：** 完整的研究执行过程，从排队到完成。

---

## 第 6 步：查看报告

1. Run 完成后，点右上角绿色 **View Report** 按钮（或点 **Generate Report** 生成）
2. 报告页面展示 AI 生成的 markdown 完整报告
3. 报告底部显示 citation 数量和 source 来源

**你会看到：** 一份结构化的研究分析报告。

---

## 第 7 步：核查与历史

1. 左侧导航点 **Reports** → 查看报告列表
2. 点 **View** 进入某个报告
3. 左侧导航点 **Verifications** → 查看验证运行列表
4. 点 **View** 进入某个验证 → 查看 findings（警告/错误/信息）
5. 左侧导航点 **History** → 查看完整时间线

**你会看到：** Source → Chat → Plan → Coverage → Run → Report → Verification 全链路。

---

## 快速验证总结

| 第 n 步 | 操作 | 关键观察 |
|---------|------|----------|
| 1 | 创建 Workspace | 列表页 + 仪表盘 |
| 2 | 添加资料 | Source 状态 ready |
| 3 | QA 问答 | 回答 + 引用 + EvidenceDrawer |
| 4 | 制定计划 | Plan → Coverage → Snapshot |
| 5 | 执行研究 | queued→running→completed, 5 个 tab |
| 6 | 查看报告 | AI 生成 markdown 报告 |
| 7 | 核查历史 | Verifier + History 全链路 |

---

## 关闭

```bash
# 在项目根目录
./scripts/start-all.sh  # 自动启动

# 停止
kill $(lsof -ti :8000) && pkill -f worker
```
