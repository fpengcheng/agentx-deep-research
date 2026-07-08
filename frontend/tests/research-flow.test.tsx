import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AppProviders } from "@/app/providers";
import { ResearchFlowStepper } from "@/pages/ResearchFlowPage";

afterEach(() => cleanup());

describe("ResearchFlowPage", () => {
  it("renders stepper with coverage_plan_generating status", () => {
    render(
      <AppProviders>
        <ResearchFlowStepper status="coverage_plan_generating" />
      </AppProviders>,
    );
    expect(screen.getByText("Coverage Plan")).toBeInTheDocument();
    expect(screen.getByText("DAG Plan")).toBeInTheDocument();
    expect(screen.getByText("Research")).toBeInTheDocument();
    expect(screen.getByText("Report")).toBeInTheDocument();
  });

  it("renders stepper with report_processing status", () => {
    render(
      <AppProviders>
        <ResearchFlowStepper status="report_processing" />
      </AppProviders>,
    );
    expect(screen.getAllByText("Coverage Plan").length).toBeGreaterThan(0);
  });

  it("renders stepper with failed status", () => {
    render(
      <AppProviders>
        <ResearchFlowStepper status="failed" />
      </AppProviders>,
    );
    expect(screen.getAllByText("Coverage Plan").length).toBeGreaterThan(0);
  });
});
