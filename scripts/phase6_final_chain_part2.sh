#!/bin/bash
# Phase 6.10 全链路验收 — 第二部分（Parent Run 完成后执行）
# 使用方式：
#   1. 先执行 scripts/phase6_final_chain.sh，等 Worker 完成 Parent Run
#   2. 再执行本脚本，替换下面的 WS_ID 和 PARENT_RUN_ID

# ====== 替换为第一步输出的实际 ID ======
WS_ID="<从第一步输出的 Workspace ID>"
PARENT_RUN_ID="<从第一步输出的 Parent Run ID>"
# ==========================================

BASE="http://localhost:8000/api"

echo "=== Step 10: 检查 Parent Run 状态 ==="
STATUS=$(curl -s $BASE/workspaces/$WS_ID/research-runs/$PARENT_RUN_ID | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
echo "Parent Run Status: $STATUS"

echo ""
echo "=== Step 11: Coverage Rerun（自动 child snapshot + child run） ==="
RERUN=$(curl -s -X POST $BASE/workspaces/$WS_ID/research-runs/$PARENT_RUN_ID/coverage-reruns \
  -H "Content-Type: application/json" \
  -d '{
    "target_coverage_ids": ["phases"],
    "rerun_reason": "Phase 6.10 final validation - weak coverage rerun",
    "idempotency_key": "phase6-final-rerun-001"
  }')
echo "$RERUN" | python3 -m json.tool
CHILD_SNAP_ID=$(echo $RERUN | python3 -c "import sys,json; print(json.load(sys.stdin)['child_snapshot_id'])")
CHILD_RUN_ID=$(echo $RERUN | python3 -c "import sys,json; print(json.load(sys.stdin)['child_run_id'])")
CHILD_ATT_ID=$(echo $RERUN | python3 -c "import sys,json; print(json.load(sys.stdin)['child_attempt_id'])")
echo ""
echo "Child Snapshot: $CHILD_SNAP_ID"
echo "Child Run:      $CHILD_RUN_ID"
echo "Child Attempt:  $CHILD_ATT_ID"
echo "去终端 2 看 Worker 日志，等待 Child Run completed..."

echo ""
echo "=== Step 12: 获取 Report Versions ==="
curl -s $BASE/workspaces/$WS_ID/research-runs/$PARENT_RUN_ID/report-versions | python3 -m json.tool

echo ""
echo "=== Step 13: 创建 Report V2 ==="
# 替换为实际的 V1 ID 和 Child Run ID
REPORT_V2=$(curl -s -X POST $BASE/workspaces/$WS_ID/research-runs/$PARENT_RUN_ID/report-versions \
  -H "Content-Type: application/json" \
  -d "{
    \"base_report_version_id\": \"<V1_ID>\",
    \"selected_child_run_ids\": [\"$CHILD_RUN_ID\"],
    \"idempotency_key\": \"phase6-final-v2-001\"
  }")
echo "$REPORT_V2" | python3 -m json.tool

echo ""
echo "=== Step 14: Follow-up Context (strict_report) ==="
FOLLOWUP=$(curl -s -X POST $BASE/workspaces/$WS_ID/report-versions/<V2_ID>/follow-up-conversations \
  -H "Content-Type: application/json" \
  -d '{"title": "Phase6 Final Follow-up"}')
echo "$FOLLOWUP" | python3 -m json.tool

echo ""
echo "=== Step 15: Deterministic Verifier ==="
curl -s -X POST $BASE/workspaces/$WS_ID/report-versions/<V2_ID>/verifications \
  -H "Content-Type: application/json" \
  -d '{
    "mode": "deterministic_lite",
    "idempotency_key": "phase6-final-verify-001"
  }' | python3 -m json.tool

echo ""
echo "=== Step 16: Standard Verifier ==="
curl -s -X POST $BASE/workspaces/$WS_ID/report-versions/<V2_ID>/verifications \
  -H "Content-Type: application/json" \
  -d '{
    "mode": "standard",
    "idempotency_key": "phase6-final-verify-002"
  }' | python3 -m json.tool

echo ""
echo "=========================================="
echo "  所有步骤完成。检查结果："
echo "  - Parent Run completed"
echo "  - Rerun 自动创建 child snapshot + run"
echo "  - Report V1 + V2"
echo "  - strict_report Follow-up"
echo "  - Verifier deterministic_lite + standard"
echo "=========================================="
