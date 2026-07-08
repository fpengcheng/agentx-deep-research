import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "@/app/layout/AppShell";
import { WorkspaceLayout } from "@/app/layout/WorkspaceLayout";
import { WorkspaceListPage } from "@/pages/WorkspaceListPage";
import { WorkspaceDashboardPage } from "@/pages/WorkspaceDashboardPage";
import { SourcePanelPage } from "@/pages/SourcePanelPage";
import { WorkspaceQAPage } from "@/pages/WorkspaceQAPage";
import { ResearchRunDetailPage } from "@/pages/ResearchRunDetailPage";
import { ReportVersionPage } from "@/pages/ReportVersionPage";
import { ReportListPage } from "@/pages/ReportListPage";
import { VerificationListPage } from "@/pages/VerificationListPage";
import { VerificationDetailPage } from "@/pages/VerificationDetailPage";
import { WorkspaceHistoryPage } from "@/pages/WorkspaceHistoryPage";
import { WorkspaceSettingsPage } from "@/pages/WorkspaceSettingsPage";
import { PlanCoveragePage } from "@/pages/PlanCoveragePage";
import { ResearchRunListPage } from "@/pages/ResearchRunListPage";
import { GuidedResearchPage } from "@/pages/GuidedResearchPage";
import { ResearchFlowPage } from "@/pages/ResearchFlowPage";
import { NotFoundPage } from "@/pages/NotFoundPage";

export function AppRouter() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<Navigate to="/workspaces" replace />} />
          <Route path="/workspaces" element={<WorkspaceListPage />} />

          <Route path="/workspaces/:workspaceId" element={<WorkspaceLayout />}>
            <Route index element={<Navigate to="research" replace />} />
            <Route path="dashboard" element={<WorkspaceDashboardPage />} />
            <Route path="research" element={<ResearchFlowPage />} />
            <Route path="research/:sessionId" element={<ResearchFlowPage />} />
            <Route path="research/sessions/:sessionId" element={<ResearchFlowPage />} />
            <Route path="sources" element={<SourcePanelPage />} />
            <Route path="qa" element={<WorkspaceQAPage />} />
            <Route path="qa/:conversationId" element={<WorkspaceQAPage />} />
            <Route path="chat" element={<WorkspaceQAPage />} />
            <Route path="chat/:conversationId" element={<WorkspaceQAPage />} />
            <Route path="plans" element={<PlanCoveragePage />} />
            <Route path="advanced/plans" element={<PlanCoveragePage />} />
            <Route path="runs" element={<ResearchRunListPage />} />
            <Route path="runs/:runId" element={<ResearchRunDetailPage />} />
            <Route path="reports" element={<ReportListPage />} />
            <Route path="reports/:reportVersionId" element={<ReportVersionPage />} />
            <Route path="verifier" element={<VerificationListPage />} />
            <Route path="verifier/:verificationRunId" element={<VerificationDetailPage />} />
            <Route path="verifications" element={<VerificationListPage />} />
            <Route path="verifications/:verificationRunId" element={<VerificationDetailPage />} />
            <Route path="history" element={<WorkspaceHistoryPage />} />
            <Route path="settings" element={<WorkspaceSettingsPage />} />
            <Route path="guided-research/:sessionId" element={<GuidedResearchPage />} />
          </Route>

          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
