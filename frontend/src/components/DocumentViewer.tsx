import { useMemo, useState } from "react";
import type { DocumentRecord, HeaderRegion, TableColumn } from "../types";

type DocumentViewerProps = {
  document: DocumentRecord;
  previewUrl: string;
  activeFieldKey: string | null;
  activeColumnKey: string | null;
};

/* ── Single coloured rectangle overlay ──────────────────────────── */
function RegionBox({
  x,
  y,
  width,
  height,
  color,
  label,
  dimmed,
  isColumn,
}: {
  x: number;
  y: number;
  width: number;
  height: number;
  color: string;
  label?: string;
  dimmed: boolean;
  isColumn?: boolean;
}) {
  const opacity = dimmed ? 0.10 : 0.28;
  const borderOpacity = dimmed ? 0.25 : 0.80;
  return (
    <div
      className="pointer-events-none absolute transition-all duration-200"
      style={{
        left: `${x * 100}%`,
        top: `${y * 100}%`,
        width: `${width * 100}%`,
        height: `${height * 100}%`,
        backgroundColor: `${color}${Math.round(opacity * 255)
          .toString(16)
          .padStart(2, "0")}`,
        borderLeft: isColumn ? `3px solid ${color}` : "none",
        borderRight: isColumn ? `1px solid ${color}44` : "none",
        border: isColumn
          ? undefined
          : `2px solid ${color}${Math.round(borderOpacity * 255)
              .toString(16)
              .padStart(2, "0")}`,
        borderRadius: isColumn ? "0" : "6px",
        boxShadow: dimmed ? "none" : `0 0 8px ${color}44`,
      }}
    >
      {label && !isColumn && !dimmed ? (
        <div
          className="absolute -top-6 left-0 z-10 whitespace-nowrap rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider text-white shadow-md"
          style={{ backgroundColor: color }}
        >
          {label}
        </div>
      ) : null}
      {label && isColumn && !dimmed ? (
        <div
          className="absolute -top-5 left-1/2 z-10 -translate-x-1/2 whitespace-nowrap rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider text-white shadow-md"
          style={{ backgroundColor: color }}
        >
          {label}
        </div>
      ) : null}
    </div>
  );
}

/* ── Main viewer ───────────────────────────────────────────────── */
export function DocumentViewer({
  document,
  previewUrl,
  activeFieldKey,
  activeColumnKey,
}: DocumentViewerProps) {
  const colorRegions = document.raw_content?.color_regions;
  const headerRegions: HeaderRegion[] = colorRegions?.header_regions ?? [];
  const tableColumns: TableColumn[] = colorRegions?.table_columns ?? [];

  const hasAnyRegions = headerRegions.length > 0 || tableColumns.length > 0;
  const [showGrids, setShowGrids] = useState(false);

  return (
    <div className="overflow-auto rounded-[24px] bg-white p-4">
      <div className="relative mx-auto w-fit">
        {/* Document preview image */}
        <img
          src={previewUrl}
          alt={document.original_filename}
          className="max-w-full rounded-2xl"
        />

        {/* Overlay layer */}
        {showGrids && hasAnyRegions ? (
          <div className="pointer-events-none absolute inset-0">
            {/* Header field boxes */}
            {headerRegions.map((hr) => (
              <RegionBox
                key={hr.field_key}
                x={hr.region.x}
                y={hr.region.y}
                width={hr.region.width}
                height={hr.region.height}
                color={hr.color}
                label={hr.label}
                dimmed={activeFieldKey !== null && activeFieldKey !== hr.field_key}
              />
            ))}

            {/* Table column stripes */}
            {tableColumns.map((tc) => (
              <RegionBox
                key={tc.column_key}
                x={tc.region.x}
                y={tc.region.y}
                width={tc.region.width}
                height={tc.region.height}
                color={tc.color}
                label={tc.label}
                dimmed={activeColumnKey !== null && activeColumnKey !== tc.column_key}
                isColumn
              />
            ))}
          </div>
        ) : null}

        {/* "No highlights" banner */}
        {!hasAnyRegions ? (
          <div className="pointer-events-none absolute inset-x-6 top-6 rounded-2xl bg-[#0F172A]/72 px-4 py-3 text-sm text-white">
            Highlight regions are not available for this document.
          </div>
        ) : null}
      </div>

      {/* Toggle button */}
      {hasAnyRegions ? (
        <div className="mt-3 flex justify-center">
          <button
            type="button"
            onClick={() => setShowGrids((v) => !v)}
            className="rounded-xl border border-[#2D3D59] bg-[#182233] px-4 py-2 text-xs font-semibold text-[#AFC2DF] transition hover:bg-[#223149]"
          >
            {showGrids ? "Hide Grids" : "Show Grids"}
          </button>
        </div>
      ) : null}
    </div>
  );
}
