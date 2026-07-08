import { render } from "@testing-library/react";
import { screen } from "@testing-library/dom";
import { describe, expect, it } from "vitest";
import { AppProviders } from "@/app/providers";

function TestComponent() {
  return <div>Frontend skeleton ready</div>;
}

describe("frontend skeleton", () => {
  it("renders with providers", () => {
    render(
      <AppProviders>
        <TestComponent />
      </AppProviders>,
    );

    expect(screen.getByText("Frontend skeleton ready")).toBeInTheDocument();
  });
});
