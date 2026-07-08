import { Fragment, type ReactNode } from "react";
import { MarkdownContent } from "@/shared/markdown/MarkdownContent";

type ChunkContentRendererProps = {
  text: string;
  structuredPayload?: Record<string, unknown>;
};

type ContentBlock =
  | { type: "text"; value: string }
  | { type: "table"; value: string; rows: ParsedTableRow[] };

type ParsedTableRow = {
  cells: ParsedTableCell[];
};

type ParsedTableCell = {
  text: string;
  header: boolean;
};

type ParsedStructuredTable = {
  rows: ParsedTableRow[];
  tableId: string | null;
  partIndex: number | null;
  partCount: number | null;
  rowRange: [number, number] | null;
  fullRowCount: number | null;
};

export function ChunkContentRenderer({ text }: ChunkContentRendererProps) {
  return <ChunkContentRendererBody text={text} />;
}

export function StructuredChunkContentRenderer({
  text,
  structuredPayload,
}: ChunkContentRendererProps) {
  const table = parseStructuredTablePayload(structuredPayload);
  const blocks = splitChunkContent(text).filter((block) => !(table && block.type === "table"));
  if (!table) {
    return <ChunkContentRendererBody text={text} />;
  }
  return (
    <div className="space-y-3">
      <TableGroupBadge table={table} />
      <ParsedHtmlTable rows={table.rows} highlightRowRange={table.rowRange} />
      {blocks.map((block, index) => (
        <Fragment key={`${block.type}:${index}`}>
          {block.type === "table" ? (
            <ParsedHtmlTable rows={block.rows} />
          ) : (
            <div className="chunk-markdown text-sm leading-6 text-[var(--agentx-ink)]">
              <MarkdownContent autoMath>{block.value}</MarkdownContent>
            </div>
          )}
        </Fragment>
      ))}
    </div>
  );
}

function ChunkContentRendererBody({ text }: { text: string }) {
  const blocks = splitChunkContent(text);
  return (
    <div className="space-y-3">
      {blocks.map((block, index) => (
        <Fragment key={`${block.type}:${index}`}>
          {block.type === "table" ? (
            <ParsedHtmlTable rows={block.rows} />
          ) : (
            <div className="chunk-markdown text-sm leading-6 text-[var(--agentx-ink)]">
              <MarkdownContent autoMath>{block.value}</MarkdownContent>
            </div>
          )}
        </Fragment>
      ))}
    </div>
  );
}

export function splitChunkContent(text: string): ContentBlock[] {
  const normalized = (text || "").trim();
  if (!normalized) return [{ type: "text", value: "" }];

  const lines = normalized.split(/\n+/);
  const blocks: ContentBlock[] = [];
  let textBuffer: string[] = [];
  let tableBuffer: string[] = [];

  const flushText = () => {
    const value = textBuffer.join("\n").trim();
    if (value) blocks.push({ type: "text", value });
    textBuffer = [];
  };

  const flushTable = () => {
    const value = tableBuffer.join("\n").trim();
    if (value) {
      const rows = parseHtmlTableRows(value);
      if (rows.length) {
        blocks.push({ type: "table", value, rows });
      } else {
        textBuffer.push(value);
      }
    }
    tableBuffer = [];
  };

  for (const line of lines) {
    if (looksLikeHtmlTableFragment(line)) {
      flushText();
      tableBuffer.push(line);
    } else {
      flushTable();
      textBuffer.push(line);
    }
  }

  flushTable();
  flushText();
  return blocks.length ? blocks : [{ type: "text", value: normalized }];
}

export function parseHtmlTableRows(fragment: string): ParsedTableRow[] {
  if (!looksLikeHtmlTableFragment(fragment) || typeof document === "undefined") {
    return [];
  }

  const container = document.createElement("div");
  container.innerHTML = fragmentIncludesTable(fragment)
    ? fragment
    : `<table><tbody>${fragment}</tbody></table>`;

  const rows = Array.from(container.querySelectorAll("tr"))
    .map((row) => {
      const cells = Array.from(row.querySelectorAll("th,td"))
        .map((cell) => ({
          text: normalizeCellText(cell.textContent || ""),
          header: cell.tagName.toLowerCase() === "th",
        }))
        .filter((cell) => cell.text.length > 0);
      return { cells };
    })
    .filter((row) => row.cells.length > 0);

  return rows;
}

export function chunkPreviewText(text: string): string {
  const rows = parseHtmlTableRows(text);
  if (!rows.length) return text;
  return rows
    .slice(0, 3)
    .map((row) => row.cells.map((cell) => cell.text).join(" | "))
    .join(" / ");
}

export function parseStructuredTablePayload(
  structuredPayload: Record<string, unknown> | undefined,
): ParsedStructuredTable | null {
  const table = recordValue(structuredPayload?.table);
  if (!table) return null;
  const columns = firstStringRow(table.columns);
  const rows = flattenRows(table.rows);
  if (!columns.length && !rows.length) return null;
  const parsedRows = [
    ...(columns.length
      ? [{ cells: columns.map((text) => ({ text, header: true })) }]
      : []),
    ...rows.map((row) => ({
      cells: row.map((text) => ({ text, header: false })),
    })),
  ];
  return {
    rows: parsedRows,
    tableId: nullableString(table.table_id ?? table.tableId),
    partIndex: nullableNumber(table.part_index ?? table.partIndex ?? table.split_part_index ?? table.splitPartIndex),
    partCount: nullableNumber(table.part_count ?? table.partCount ?? table.split_part_count ?? table.splitPartCount),
    rowRange: rowRangeValue(table.row_range ?? table.rowRange),
    fullRowCount: nullableNumber(table.full_row_count ?? table.fullRowCount),
  };
}

function TableGroupBadge({ table }: { table: ParsedStructuredTable }) {
  const partLabel =
    table.partIndex !== null && table.partCount !== null && table.partCount > 1
      ? `part ${table.partIndex + 1}/${table.partCount}`
      : null;
  const rowLabel = table.rowRange
    ? `rows ${table.rowRange[0] + 1}-${table.rowRange[1] + 1}${table.fullRowCount ? ` of ${table.fullRowCount}` : ""}`
    : null;
  if (!table.tableId && !partLabel && !rowLabel) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--agentx-ink-muted)]">
      {table.tableId ? (
        <span className="rounded bg-[var(--agentx-accent-soft)] px-1.5 py-0.5 font-mono text-[var(--agentx-accent)]">
          {table.tableId}
        </span>
      ) : null}
      {partLabel ? (
        <span className="rounded bg-[var(--agentx-data-soft)] px-1.5 py-0.5 text-[var(--agentx-data)]">{partLabel}</span>
      ) : null}
      {rowLabel ? (
        <span className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5 text-[var(--agentx-ink-muted)]">{rowLabel}</span>
      ) : null}
    </div>
  );
}

function ParsedHtmlTable({
  rows,
  highlightRowRange,
}: {
  rows: ParsedTableRow[];
  highlightRowRange?: [number, number] | null;
}) {
  const firstRowIsHeader = rows[0]?.cells.some((cell) => cell.header) ?? false;
  const bodyRows = firstRowIsHeader ? rows.slice(1) : rows;
  const headerRows = firstRowIsHeader ? rows.slice(0, 1) : [];

  return (
    <div className="overflow-x-auto rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] shadow-[var(--agentx-shadow-tight)]">
      <table className="min-w-max border-collapse text-left text-xs text-[var(--agentx-ink)]">
        {headerRows.length > 0 ? (
          <thead className="bg-[var(--agentx-surface-subtle)] text-[var(--agentx-ink)]">
            {headerRows.map((row, rowIndex) => (
              <tr key={`head:${rowIndex}`}>
                {row.cells.map((cell, cellIndex) => (
                  <th
                    key={`head:${rowIndex}:${cellIndex}`}
                    className="border border-[var(--agentx-border)] px-2 py-1.5 font-semibold align-top"
                  >
                    {renderCellText(cell.text)}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
        ) : null}
        <tbody>
          {bodyRows.map((row, rowIndex) => (
            <tr
              key={`body:${rowIndex}`}
              className={isRowHighlighted(rowIndex, highlightRowRange)
                ? "bg-[var(--agentx-warning-soft)]"
                : "odd:bg-[var(--agentx-surface)] even:bg-[var(--agentx-surface-subtle)]"}
            >
              {row.cells.map((cell, cellIndex) => (
                <td
                  key={`body:${rowIndex}:${cellIndex}`}
                  className="border border-[var(--agentx-border)] px-2 py-1.5 align-top"
                >
                  {renderCellText(cell.text)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function isRowHighlighted(rowIndex: number, rowRange?: [number, number] | null): boolean {
  if (!rowRange) return false;
  return rowIndex >= rowRange[0] && rowIndex <= rowRange[1];
}

function renderCellText(text: string): ReactNode {
  const parts = text.split(/(\s+)/);
  return parts.map((part, index) => (
    <Fragment key={`${part}:${index}`}>{part}</Fragment>
  ));
}

function looksLikeHtmlTableFragment(value: string): boolean {
  return /<\/?(table|thead|tbody|tr|th|td)\b/i.test(value);
}

function fragmentIncludesTable(value: string): boolean {
  return /<table\b/i.test(value);
}

function normalizeCellText(value: string): string {
  return value.replace(/\s+/g, " ").trim();
}

function recordValue(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function firstStringRow(value: unknown): string[] {
  const rows = flattenRows(value);
  return rows[0] ?? [];
}

function flattenRows(value: unknown): string[][] {
  if (!Array.isArray(value)) return [];
  if (value.every((cell) => !Array.isArray(cell) && !recordValue(cell))) {
    const row = value.map(normalizeUnknownCell).filter(Boolean);
    return row.length ? [row] : [];
  }
  const rows: string[][] = [];
  for (const item of value) {
    if (Array.isArray(item) && item.every((cell) => !Array.isArray(cell) && !recordValue(cell))) {
      const row = item.map(normalizeUnknownCell).filter(Boolean);
      if (row.length) rows.push(row);
      continue;
    }
    if (Array.isArray(item)) {
      for (const nested of item) {
        if (Array.isArray(nested)) {
          const row = nested.map(normalizeUnknownCell).filter(Boolean);
          if (row.length) rows.push(row);
        } else if (recordValue(nested)) {
          const row = Object.values(nested).map(normalizeUnknownCell).filter(Boolean);
          if (row.length) rows.push(row);
        }
      }
      continue;
    }
    const record = recordValue(item);
    if (record) {
      const row = Object.values(record).map(normalizeUnknownCell).filter(Boolean);
      if (row.length) rows.push(row);
    }
  }
  return rows;
}

function normalizeUnknownCell(value: unknown): string {
  return String(value ?? "").replace(/\s+/g, " ").trim();
}

function nullableString(value: unknown): string | null {
  const text = String(value ?? "").trim();
  return text || null;
}

function nullableNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function rowRangeValue(value: unknown): [number, number] | null {
  if (!Array.isArray(value) || value.length !== 2) return null;
  const start = nullableNumber(value[0]);
  const end = nullableNumber(value[1]);
  if (start === null || end === null) return null;
  return [start, end];
}
