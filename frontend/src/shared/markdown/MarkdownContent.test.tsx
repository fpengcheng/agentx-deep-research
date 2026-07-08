import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { MarkdownContent } from "@/shared/markdown/MarkdownContent";

afterEach(() => {
  cleanup();
});

describe("MarkdownContent", () => {
  it("renders inline and block math with KaTeX", () => {
    const { container } = render(
      <MarkdownContent>
        {"Inline $E = mc^2$.\n\n$$x_t = \\sqrt{\\bar{\\alpha}_t}x_0 + \\epsilon$$"}
      </MarkdownContent>,
    );

    expect(container.querySelectorAll(".katex").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Inline/)).toBeInTheDocument();
  });

  it("normalizes LaTeX parenthesis delimiters", () => {
    const { container } = render(
      <MarkdownContent>
        {"Forward process \\\\( x_0 \\\\sim q(x) \\\\)"}
      </MarkdownContent>,
    );

    expect(container.querySelector(".katex")).toBeTruthy();
    expect(container).not.toHaveTextContent("\\\\(");
  });

  it("can render standalone LaTeX-like claim text as math", () => {
    const { container } = render(
      <MarkdownContent autoMath>
        {"q(x_t | x_{t-1}) = \\\\mathcal{N}(x_t; \\\\sqrt{1 - \\\\beta_t}, \\\\beta_t \\\\mathbf{I})"}
      </MarkdownContent>,
    );

    expect(container.querySelector(".katex")).toBeTruthy();
  });

  it("keeps custom citation tokens visible", () => {
    render(<MarkdownContent>{"Result [[cite:EVID-1]]"}</MarkdownContent>);

    expect(screen.getByText(/Result/)).toHaveTextContent("[[cite:EVID-1]]");
  });
});
