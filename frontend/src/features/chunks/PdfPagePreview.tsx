import { useEffect, useMemo, useState } from "react";
import { apiBaseUrl } from "@/shared/api/client";

type PdfPagePreviewProps = {
  workspaceId: string | undefined;
  documentId: string | undefined;
  pageNum: number | null | undefined;
  positions?: Array<Array<number>>;
  sourceId?: string | null;
  runId?: string | null;
};

export function PdfPagePreview({
  workspaceId,
  documentId,
  pageNum,
  positions = [],
  sourceId,
  runId,
}: PdfPagePreviewProps) {
  const [failed, setFailed] = useState(false);
  const [geometry, setGeometry] = useState<PdfPageGeometry | null>(null);
  const urls = useMemo(() => {
    if (!workspaceId || !documentId || !pageNum) return "";
    if (sourceId) {
      const basePath = `/api/workspaces/${encodeURIComponent(workspaceId)}/ui/sources/${encodeURIComponent(sourceId)}/documents/${encodeURIComponent(documentId)}/pages/${pageNum}`;
      return { infoUrl: withBaseUrl(basePath), imageUrl: withBaseUrl(`${basePath}/image`) };
    }
    if (runId) {
      const basePath = `/api/workspaces/${encodeURIComponent(workspaceId)}/ui/research-runs/${encodeURIComponent(runId)}/documents/${encodeURIComponent(documentId)}/pages/${pageNum}`;
      return { infoUrl: withBaseUrl(basePath), imageUrl: withBaseUrl(`${basePath}/image`) };
    }
    return "";
  }, [documentId, pageNum, runId, sourceId, workspaceId]);

  useEffect(() => {
    setFailed(false);
    setGeometry(null);
    if (!urls || typeof urls === "string") return;
    let cancelled = false;
    fetch(urls.infoUrl)
      .then((response) => (response.ok ? response.json() : null))
      .then((payload) => {
        if (!cancelled && isGeometry(payload)) setGeometry(payload);
      })
      .catch(() => {
        if (!cancelled) setGeometry(null);
      });
    return () => {
      cancelled = true;
    };
  }, [urls]);

  if (!pageNum) {
    return null;
  }

  const pagePositions = positions.filter((position) => Math.trunc(position[0]) === pageNum);
  const overlayBoxes = geometry
    ? pagePositions.map((position) => toOverlayBox(position, geometry)).filter(isOverlayBox)
    : [];
  const imageUrl = urls && typeof urls !== "string" ? urls.imageUrl : "";

  return (
    <section className="rounded-md border border-[var(--agentx-border)]">
      <div className="flex items-center justify-between border-b border-[var(--agentx-border)] bg-[var(--agentx-surface-subtle)] px-3 py-2">
        <div className="text-xs font-semibold uppercase text-[var(--agentx-ink-muted)]">PDF Page Preview</div>
        <div className="text-xs text-[var(--agentx-ink-muted)]">page {pageNum}</div>
      </div>
      {imageUrl && !failed ? (
        <div className="bg-[var(--agentx-paper)] p-3">
          <div className="relative mx-auto inline-block max-w-full align-top">
            <img
              src={imageUrl}
              alt={`PDF page ${pageNum}`}
              className="max-h-[520px] w-auto max-w-full rounded-md border border-[var(--agentx-border)] bg-[var(--agentx-surface)] shadow-[var(--agentx-shadow-tight)]"
              onError={() => setFailed(true)}
            />
            {overlayBoxes.map((box, index) => (
              <div
                key={`${box.left}:${box.top}:${index}`}
                className="pointer-events-none absolute border-2 border-[var(--agentx-accent)] bg-[rgb(15_118_110_/_0.22)]"
                style={{
                  left: `${box.left}%`,
                  top: `${box.top}%`,
                  width: `${box.width}%`,
                  height: `${box.height}%`,
                }}
              />
            ))}
          </div>
        </div>
      ) : (
        <div className="p-3 text-sm text-[var(--agentx-ink-muted)]">
          PDF page image is unavailable. Showing recorded page and position metadata instead.
        </div>
      )}
      <div className="space-y-2 border-t border-[var(--agentx-border)] p-3 text-xs text-[var(--agentx-ink-muted)]">
        {pagePositions.length ? (
          <div>
            <div className="font-medium text-[var(--agentx-ink)]">Recorded positions</div>
            <div className="mt-1 flex flex-wrap gap-1">
              {pagePositions.map((position, index) => (
                <span
                  key={`${position.join(":")}:${index}`}
                  className="rounded bg-[var(--agentx-surface-subtle)] px-1.5 py-0.5 font-mono text-[11px]"
                >
                  [{position.map((value) => formatCoord(value)).join(", ")}]
                </span>
              ))}
            </div>
            {overlayBoxes.length > 0 ? (
              <div className="mt-2 text-[11px] text-[var(--agentx-accent)]">
                {overlayBoxes.length} bbox overlay{overlayBoxes.length === 1 ? "" : "s"} rendered from PDF page geometry.
              </div>
            ) : null}
          </div>
        ) : (
          <div>No chunk-level bbox positions were recorded for this page.</div>
        )}
      </div>
    </section>
  );
}

type PdfPageGeometry = {
  page_num: number;
  page_width: number;
  page_height: number;
  render_scale?: number;
};

type OverlayBox = {
  left: number;
  top: number;
  width: number;
  height: number;
};

function withBaseUrl(path: string): string {
  return `${apiBaseUrl}${path}`;
}

function formatCoord(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

function isGeometry(value: unknown): value is PdfPageGeometry {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const record = value as Record<string, unknown>;
  return typeof record.page_width === "number" && typeof record.page_height === "number";
}

function toOverlayBox(position: number[], geometry: PdfPageGeometry): OverlayBox | null {
  if (position.length < 5 || geometry.page_width <= 0 || geometry.page_height <= 0) return null;
  const [, x0, x1, top, bottom] = position;
  const left = clampPercent((Math.min(x0, x1) / geometry.page_width) * 100);
  const right = clampPercent((Math.max(x0, x1) / geometry.page_width) * 100);
  const yTop = clampPercent((Math.min(top, bottom) / geometry.page_height) * 100);
  const yBottom = clampPercent((Math.max(top, bottom) / geometry.page_height) * 100);
  const width = right - left;
  const height = yBottom - yTop;
  if (width <= 0 || height <= 0) return null;
  return { left, top: yTop, width, height };
}

function isOverlayBox(value: OverlayBox | null): value is OverlayBox {
  return value !== null;
}

function clampPercent(value: number): number {
  return Math.max(0, Math.min(100, value));
}
