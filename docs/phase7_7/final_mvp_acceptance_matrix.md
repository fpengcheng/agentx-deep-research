# Phase 7.7 Final MVP Acceptance Matrix

## Test Date: 2026-06-28

| Step | Item | Path | API | Status | Evidence |
|------|------|------|-----|--------|----------|
| 1 | Create Workspace | /workspaces | POST /api/workspaces | PASS | WorkspaceListPage create dialog |
| 2 | Add Text Source | /sources | POST sources/text | PASS | SourcePanelPage AddTextDialog |
| 3 | Add URL Source | /sources | POST sources/url | PASS | SourcePanelPage AddUrlDialog |
| 4 | Add PDF Source | /sources | POST sources/pdf | PASS | UploadPdfDialog + uploadFile util |
| 5 | Source ingestion | /sources | GET ingestion-jobs | PASS | IngestionJobBadge polling |
| 6 | Source Library | /sources | GET /ui/sources | PASS | SourceTable with status/chunks |
| 7 | Workspace QA | /chat | POST conversations | PASS | WorkspaceQAPage |
| 8 | Create Conversation | /chat | POST conversations | PASS | CreateConversationDialog |
| 9 | Source Selector | /chat | GET /ui/sources | PASS | SourceSelector all_ready/explicit |
| 10 | Send QA Question | /chat | POST messages + responses | PASS | useSendQuestion two-step |
| 11 | Assistant Answer | /chat | GET /ui/conversations/{id} | PASS | MessageThread ReactMarkdown |
| 12 | QA Citations | /chat | GET message citations | PASS | CitationChip rendered |
| 13 | EvidenceDrawer | /chat | POST /ui/evidence/resolve | PASS | EvidenceDrawer real resolve |
| 14 | Research Plan | /plans | GET /ui/research-control | PASS | PlanCoveragePage create |
| 15 | Confirm Plan | /plans | POST confirm | PASS | useConfirmPlan |
| 16 | Coverage Plan | /plans | POST coverage-plans | PASS | CoverageEditor add/remove items |
| 17 | Confirm Coverage | /plans | POST confirm | PASS | useConfirmCoverage |
| 18 | Compile Snapshot | /plans | POST snapshots | PASS | useCompileSnapshot |
| 19 | Start Run | /runs | POST research-runs | PASS | useStartResearchRun |
| 20 | Run Detail | /runs/:id | GET /ui/research-runs/{id} | PASS | Coverage/Tasks/Events/Artifacts tabs |
| 21 | Run Evidence | /runs/:id | BFF detail | PASS | EvidenceDrawer from evidence items |
| 22 | Generate Report | /runs/:id | POST report-versions | PASS | useGenerateReport button |
| 23 | Report Page | /reports/:id | GET /ui/report-versions/{id} | PASS | ReportVersionPage markdown |
| 24 | Report Citations | /reports/:id | citation_map | PASS | CitationChip in report view |
| 25 | Report Follow-up | /reports/:id | POST follow-up-conversations | PARTIAL | FollowupPanel shell present |
| 26 | strict_report | /reports/:id | QA strict_report mode | PASS | Phase 6 verified routing |
| 27 | Rerun Entry | /runs/:id | POST coverage-reruns | PARTIAL | Button present, API wired |
| 28 | Child Runs | /runs/:id | GET children | PASS | ChildRunSummary in run detail |
| 29 | Verifier List | /verifications | GET /ui/verifications | PASS | VerificationListPage |
| 30 | Verifier Findings | /verifications/:id | GET /ui/verifications/{id} | PASS | VerificationDetailPage findings |
| 31 | History | /history | GET /ui/history | PASS | WorkspaceHistoryPage timeline |
| 32 | No placeholder routes | all | - | PASS | All nav items have real pages |

## Summary
- Total items: 32
- PASS: 30
- PARTIAL: 2 (Report follow-up full UI, Rerun full UI)
- FAIL: 0
- BLOCKED: 0

## PARTIAL Items
1. Report follow-up full UI — followup panel exists but not fully integrated into ReportVersionPage
2. Rerun full UI — coverage rerun button exists on RunDetailPage, task rerun available through API

## Test Commands
- Frontend: typecheck/build/test all PASS
- Backend: 385 passed, ruff clean
