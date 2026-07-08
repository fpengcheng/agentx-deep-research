type MetadataPanelProps = {
  metadata?: Record<string, unknown> | null;
  compact?: boolean;
};

type QualitySummary = {
  textQuality?: string;
  structureQuality?: string;
  visualQuality?: string;
  positionQuality?: string;
  shouldCite?: boolean;
  shouldIndex?: boolean;
};

export function NormalizationMetadataPanel({ metadata, compact = false }: MetadataPanelProps) {
  const meta = record(metadata);
  const tableColumns = firstNestedStringList(meta.table_columns ?? meta["table.columns"]);
  const tableRows = tableRowList(meta.table_rows ?? meta["table.rows"]).slice(0, compact ? 2 : 4);
  const visualKinds = stringList(meta.visual_kinds ?? meta["media.visual_kind"]);
  const visualDataPoints = stringList(meta.visual_data_points ?? meta["media.data_points"]).slice(0, compact ? 4 : 8);
  const visibleText = stringList(meta.visible_text ?? meta["media.visible_text"]).slice(0, compact ? 4 : 8);
  const captionTexts = stringList(meta.caption_texts ?? meta["caption.text"] ?? meta["table.caption"]);
  const promptProfiles = stringList(meta.media_prompt_profiles ?? meta["media.prompt_profile"]);
  const warnings = stringList(meta.normalization_warnings ?? meta["normalization.warnings"]);
  const qualities = qualitySummaries(meta.normalization_qualities ?? meta["normalization.quality"]);

  const hasTable = tableColumns.length > 0 || tableRows.length > 0;
  const hasVisual = visualKinds.length > 0 || visualDataPoints.length > 0 || visibleText.length > 0;
  const hasCaption = captionTexts.length > 0;
  const hasQuality = qualities.length > 0 || warnings.length > 0;
  if (!hasTable && !hasVisual && !hasCaption && !hasQuality && promptProfiles.length === 0) {
    return null;
  }

  return (
    <div className="mt-3 space-y-3 rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] p-3">
      <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-[var(--agentx-ink)]">
        <span>Parsing</span>
        {visualKinds.map((kind) => (
          <span key={`kind-${kind}`} className="rounded border border-[var(--agentx-data)] bg-[var(--agentx-data-soft)] px-1.5 py-0.5 text-[var(--agentx-data)]">
            {kind}
          </span>
        ))}
        {promptProfiles.map((profile) => (
          <span key={`profile-${profile}`} className="rounded border border-[var(--agentx-accent)] bg-[var(--agentx-accent-soft)] px-1.5 py-0.5 text-[var(--agentx-accent)]">
            {profile}
          </span>
        ))}
      </div>

      {hasTable ? (
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--agentx-ink-muted)]">Table Structure</div>
          {tableColumns.length > 0 ? (
            <div className="mt-1 flex flex-wrap gap-1">
              {tableColumns.map((column, index) => (
                <span key={`${column}-${index}`} className="rounded bg-[var(--agentx-surface)] px-1.5 py-0.5 text-[11px] text-[var(--agentx-ink-muted)]">
                  {column}
                </span>
              ))}
            </div>
          ) : null}
          {tableRows.length > 0 ? (
            <div className="mt-2 overflow-x-auto">
              <table className="min-w-full text-left text-[11px] text-[var(--agentx-ink-muted)]">
                <tbody>
                  {tableRows.map((row, rowIndex) => (
                    <tr key={`row-${rowIndex}`} className="border-t border-[var(--agentx-border)]">
                      {row.slice(0, compact ? 4 : 6).map((cell, cellIndex) => (
                        <td key={`${rowIndex}-${cellIndex}`} className="max-w-[160px] truncate py-1 pr-3">
                          {cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </div>
      ) : null}

      {hasVisual ? (
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--agentx-ink-muted)]">Visual Payload</div>
          {visibleText.length > 0 ? <ValueList label="Visible" values={visibleText} /> : null}
          {visualDataPoints.length > 0 ? <ValueList label="Data" values={visualDataPoints} /> : null}
        </div>
      ) : null}

      {hasCaption ? <ValueList label="Caption" values={captionTexts.slice(0, 2)} /> : null}

      {hasQuality ? (
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--agentx-ink-muted)]">Quality</div>
          <div className="mt-1 flex flex-wrap gap-1">
            {qualities.slice(0, 3).map((quality, index) => (
              <span key={`quality-${index}`} className="rounded bg-[var(--agentx-surface)] px-1.5 py-0.5 text-[11px] text-[var(--agentx-ink-muted)]">
                {qualityLabel(quality)}
              </span>
            ))}
            {warnings.map((warning) => (
              <span key={`warning-${warning}`} className="rounded border border-[var(--agentx-warning)] bg-[var(--agentx-warning-soft)] px-1.5 py-0.5 text-[11px] text-[var(--agentx-warning)]">
                {warning}
              </span>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function ValueList({ label, values }: { label: string; values: string[] }) {
  return (
    <div className="mt-1 text-[11px] text-[var(--agentx-ink-muted)]">
      <span className="font-medium text-[var(--agentx-ink)]">{label}: </span>
      <span>{values.join("; ")}</span>
    </div>
  );
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function stringList(value: unknown): string[] {
  if (Array.isArray(value)) return value.flatMap((item) => stringList(item));
  if (value === null || value === undefined || value === "") return [];
  return [String(value)];
}

function nestedStringList(value: unknown): string[][] {
  if (!Array.isArray(value)) return [];
  if (value.every((item) => Array.isArray(item))) {
    return value
      .map((row) => Array.isArray(row) ? row.map((cell) => String(cell)) : [])
      .filter((row) => row.length > 0);
  }
  return value.map((item) => stringList(item)).filter((row) => row.length > 0);
}

function tableRowList(value: unknown): string[][] {
  if (!Array.isArray(value)) return [];
  const rows: string[][] = [];
  for (const item of value) {
    if (!Array.isArray(item)) continue;
    if (item.every((cell) => !Array.isArray(cell))) {
      rows.push(item.map((cell) => String(cell)));
      continue;
    }
    for (const row of item) {
      if (Array.isArray(row)) {
        rows.push(row.map((cell) => String(cell)));
      }
    }
  }
  return rows;
}

function firstNestedStringList(value: unknown): string[] {
  if (!Array.isArray(value)) return stringList(value);
  if (value.every((item) => typeof item === "string" || typeof item === "number")) {
    return value.map((item) => String(item));
  }
  const nested = nestedStringList(value);
  return nested[0] ?? [];
}

function qualitySummaries(value: unknown): QualitySummary[] {
  const values = Array.isArray(value) ? value : value ? [value] : [];
  return values
    .map(record)
    .filter((item) => Object.keys(item).length > 0)
    .map((item) => ({
      textQuality: text(item.text_quality),
      structureQuality: text(item.structure_quality),
      visualQuality: text(item.visual_quality),
      positionQuality: text(item.position_quality),
      shouldCite: booleanOrUndefined(item.should_cite),
      shouldIndex: booleanOrUndefined(item.should_index),
    }));
}

function text(value: unknown): string | undefined {
  if (value === null || value === undefined || value === "") return undefined;
  return String(value);
}

function booleanOrUndefined(value: unknown): boolean | undefined {
  return typeof value === "boolean" ? value : undefined;
}

function qualityLabel(quality: QualitySummary): string {
  const parts = [
    quality.textQuality ? `text ${quality.textQuality}` : "",
    quality.structureQuality ? `structure ${quality.structureQuality}` : "",
    quality.visualQuality && quality.visualQuality !== "none" ? `visual ${quality.visualQuality}` : "",
    quality.positionQuality && quality.positionQuality !== "none" ? `pos ${quality.positionQuality}` : "",
  ].filter(Boolean);
  if (quality.shouldCite === false) parts.push("not cite-ready");
  if (quality.shouldIndex === false) parts.push("not indexed");
  return parts.join(" · ") || "quality recorded";
}
