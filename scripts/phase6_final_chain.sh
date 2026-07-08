#!/bin/bash
# Phase 6.10 全链路验收脚本
# 在终端 3 逐段执行，每段等 Worker 完成后再继续
# 前提：终端 1 (FastAPI) 和终端 2 (Worker) 已经在运行

BASE="http://localhost:8000/api"

echo "=== Step 1: 创建 Workspace ==="
WS=$(curl -s -X POST $BASE/workspaces \
  -H "Content-Type: application/json" \
  -d '{"title":"Phase6 Final Validation","slug":"phase6-final","settings":{}}')
WS_ID=$(echo $WS | python3 -c "import sys,json; print(json.load(sys.stdin)['workspace_id'])")
echo "Workspace: $WS_ID"

echo ""
echo "=== Step 2: 摄入 README.md ==="
README_TEXT=$(cat README.md | python3 -c "import sys,json; print(json.dumps(sys.stdin.read()))")
curl -s -X POST $BASE/workspaces/$WS_ID/sources/text \
  -H "Content-Type: application/json" \
  -d "{\"title\":\"README\",\"text\":$README_TEXT}"
echo ""
echo "等待摄入完成..."

echo ""
echo "=== Step 3: 获取 Settings Version ID ==="
SV=$(curl -s $BASE/workspaces/$WS_ID/settings)
SV_ID=$(echo $SV | python3 -c "import sys,json; print(json.load(sys.stdin)['active_settings_version_id'])")
echo "Settings: $SV_ID"

echo ""
echo "=== Step 4: 创建 Research Plan (手动内容) ==="
PLAN=$(curl -s -X POST $BASE/workspaces/$WS_ID/research-plans \
  -H "Content-Type: application/json" \
  -d '{
  "content": {
    "title": "项目架构分析",
    "research_question": "仅根据当前 Workspace 中摄入的 README，说明项目系统架构、核心模块、运行方式和测试命令。",
    "objective": "分析项目结构。",
    "scope": {"depth": "standard"},
    "exclusions": [],
    "key_questions": [
      {"key": "architecture", "question": "系统架构是什么？", "priority": "required"},
      {"key": "modules", "question": "核心模块有哪些？", "priority": "high"},
      {"key": "commands", "question": "运行和测试命令是什么？", "priority": "high"},
      {"key": "phases", "question": "研究阶段关系是什么？", "priority": "medium"}
    ],
    "constraints": {},
    "source_policy": {},
    "output_requirements": {},
    "assumptions": [],
    "clarifications": []
  },
  "generation_method": "manual"
}')
PLAN_ID=$(echo $PLAN | python3 -c "import sys,json; print(json.load(sys.stdin)['research_plan_id'])")
PV_ID=$(echo $PLAN | python3 -c "import sys,json; print(json.load(sys.stdin)['plan_version_id'])")
PV_HASH=$(echo $PLAN | python3 -c "import sys,json; print(json.load(sys.stdin)['content_hash'])")
echo "Plan: $PLAN_ID, Version: $PV_ID"

echo ""
echo "=== Step 5: Confirm Plan ==="
curl -s -X POST $BASE/workspaces/$WS_ID/research-plans/$PLAN_ID/versions/$PV_ID/confirm \
  -H "Content-Type: application/json" \
  -d "{\"expected_content_hash\":\"$PV_HASH\"}"
echo ""

echo ""
echo "=== Step 6: 创建 Coverage Plan ==="
COV=$(curl -s -X POST $BASE/workspaces/$WS_ID/research-plans/$PLAN_ID/coverage-plans \
  -H "Content-Type: application/json" \
  -d '{
  "plan_version_id": "'$PV_ID'",
  "items": [
    {"item_key":"architecture","title":"系统架构","description":"项目整体架构设计。","category":"background","priority":"required","acceptance_criteria":["描述整体架构"],"required_source_families":["local"],"minimum_evidence_count":1,"dependencies":[],"related_key_question_keys":["architecture"],"display_order":0},
    {"item_key":"modules","title":"核心模块","description":"核心模块及职责。","category":"background","priority":"high","acceptance_criteria":["列出模块和职责"],"required_source_families":["local"],"minimum_evidence_count":1,"dependencies":["architecture"],"related_key_question_keys":["modules"],"display_order":1},
    {"item_key":"commands","title":"运行命令","description":"安装、运行和测试命令。","category":"background","priority":"high","acceptance_criteria":["列出所有命令"],"required_source_families":["local"],"minimum_evidence_count":1,"dependencies":[],"related_key_question_keys":["commands"],"display_order":2},
    {"item_key":"phases","title":"阶段关系","description":"Workspace、Run、Report 流程。","category":"timeline","priority":"medium","acceptance_criteria":["描述流程关系"],"required_source_families":["local"],"minimum_evidence_count":2,"dependencies":["architecture","modules"],"related_key_question_keys":["phases"],"display_order":3}
  ]
}')
CP_ID=$(echo $COV | python3 -c "import sys,json; print(json.load(sys.stdin)['coverage_plan_id'])")
CV_ID=$(echo $COV | python3 -c "import sys,json; print(json.load(sys.stdin)['coverage_version_id'])")
CV_HASH=$(echo $COV | python3 -c "import sys,json; print(json.load(sys.stdin)['content_hash'])")
echo "Coverage Plan: $CP_ID, Version: $CV_ID"

echo ""
echo "=== Step 7: Confirm Coverage ==="
curl -s -X POST $BASE/workspaces/$WS_ID/coverage-plans/$CP_ID/versions/$CV_ID/confirm \
  -H "Content-Type: application/json" \
  -d "{\"expected_content_hash\":\"$CV_HASH\"}"
echo ""

echo ""
echo "=== Step 8: Compile Snapshot (workspace_only) ==="
SNAP=$(curl -s -X POST $BASE/workspaces/$WS_ID/research-input-snapshots \
  -H "Content-Type: application/json" \
  -d "{
    \"plan_version_id\": \"$PV_ID\",
    \"coverage_version_id\": \"$CV_ID\",
    \"settings_version_id\": \"$SV_ID\",
    \"source_scope_mode\": \"all_ready\"
  }")
SNAP_ID=$(echo $SNAP | python3 -c "import sys,json; print(json.load(sys.stdin)['snapshot_id'])")
SNAP_CHECKSUM=$(echo $SNAP | python3 -c "import sys,json; print(json.load(sys.stdin)['checksum'])")
echo "Snapshot: $SNAP_ID"
echo "Checksum: $SNAP_CHECKSUM"

echo ""
echo "=== Step 9: 创建 ResearchRun (Worker 会自动执行) ==="
RUN=$(curl -s -X POST $BASE/workspaces/$WS_ID/research-runs \
  -H "Content-Type: application/json" \
  -d "{
    \"snapshot_id\": \"$SNAP_ID\",
    \"idempotency_key\": \"phase6-final-parent-001\"
  }")
PARENT_RUN_ID=$(echo $RUN | python3 -c "import sys,json; print(json.load(sys.stdin)['research_run_id'])")
echo "Parent Run: $PARENT_RUN_ID (状态: queued)"
echo ""
echo "去终端 2 看 Worker 日志，等待 completed..."
echo "完成后继续执行："
echo ""
echo "  curl $BASE/workspaces/$WS_ID/research-runs/$PARENT_RUN_ID | python3 -m json.tool | grep status"

echo ""
echo "=========================================="
echo "  关键 ID 汇总（保存！后续步骤要用）"
echo "=========================================="
echo "  Workspace:  $WS_ID"
echo "  Settings:   $SV_ID"
echo "  Plan:       $PLAN_ID / $PV_ID"
echo "  Coverage:   $CP_ID / $CV_ID"
echo "  Snapshot:   $SNAP_ID"
echo "  Parent Run: $PARENT_RUN_ID"
echo "=========================================="
