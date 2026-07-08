import ReactMarkdown from "react-markdown";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import { escapeCustomCitationTokens } from "@/shared/markdown/citations";

type MarkdownContentProps = {
  children: string;
  escapeCitations?: boolean;
  autoMath?: boolean;
};

export function MarkdownContent({
  children,
  escapeCitations = true,
  autoMath = false,
}: MarkdownContentProps) {
  const normalized = normalizeMathDelimiters(children, { autoMath });
  const markdown = escapeCitations
    ? escapeCustomCitationTokens(normalized)
    : normalized;

  return (
    <ReactMarkdown
      remarkPlugins={[remarkMath]}
      rehypePlugins={[rehypeKatex]}
    >
      {markdown}
    </ReactMarkdown>
  );
}

function normalizeMathDelimiters(
  markdown: string,
  { autoMath }: { autoMath: boolean },
) {
  const normalized = markdown
    .replace(/\\\\\[/g, "$$")
    .replace(/\\\\\]/g, "$$")
    .replace(/\\\\\(/g, "$")
    .replace(/\\\\\)/g, "$")
    .replace(/\\\[/g, "$$")
    .replace(/\\\]/g, "$$")
    .replace(/\\\(/g, "$")
    .replace(/\\\)/g, "$");

  if (!autoMath || /(^|[^\\])\$/.test(normalized)) {
    return normalized;
  }

  const trimmed = normalized.trim();
  const looksLikeStandaloneLatex =
    /\\(?:mathcal|mathbf|sqrt|frac|sum|prod|alpha|beta|gamma|epsilon|sigma|mu|sim|mid)\b/.test(trimmed)
    && !/[。！？.!?]\s*\S/.test(trimmed);

  return looksLikeStandaloneLatex ? `$${trimmed}$` : normalized;
}
