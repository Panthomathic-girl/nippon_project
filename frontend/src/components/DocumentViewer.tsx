import { useMemo, useState } from "react";
import type { DocumentRecord, HeaderRegion, TableColumn } from "../types";

type DocumentViewerProps = {
  document: DocumentRecord;
  previewUrl: string;
  activeFieldKey: string | null;
  activeColumnKey: string | null;
};

/* ── Exact marker-pen highlighter overlay ───────────────────────── */
function ValueHighlight({
  bboxes,
  color,
  active,
}: {
  bboxes: { x: number; y: number; width: number; height: number }[];
  color: string;
  active: boolean;
}) {
  if (!active || !bboxes || bboxes.length === 0) return null;

  return (
    <>
      {bboxes
        .filter((box) => (box as any).page === 1) // Only show highlights for the visible page (Page 1)
        .map((box, idx) => (
          <div
            key={`highlight-${idx}`}
            className="pointer-events-none absolute z-10 animate-in fade-in zoom-in-95 duration-200"
            style={{
              left: `${box.x * 100}%`,
              top: `${box.y * 100}%`,
              width: `${box.width * 100}%`,
              height: `${box.height * 100}%`,
              backgroundColor: `${color}55`, // Semi-transparent "marker pen" fill
              borderRadius: "2px",
              boxShadow: `0 0 4px ${color}33`,
            }}
          />
        ))}
    </>
  );
}

/* ── Main viewer ───────────────────────────────────────────────── */
export function DocumentViewer({
  document,
  previewUrl,
  activeFieldKey,
  activeColumnKey,
}: DocumentViewerProps) {
  const [isLoaded, setIsLoaded] = useState(false);
  const colorRegions = document.raw_content?.color_regions;
  const headerRegions: HeaderRegion[] = colorRegions?.header_regions ?? [];
  const tableColumns: TableColumn[] = colorRegions?.table_columns ?? [];

  const activeRegion = useMemo(() => {
    if (activeFieldKey) {
      return headerRegions.find((hr) => hr.field_key === activeFieldKey);
    }
    if (activeColumnKey) {
      return tableColumns.find((tc) => tc.column_key === activeColumnKey);
    }
    return null;
  }, [activeFieldKey, activeColumnKey, headerRegions, tableColumns]);

  return (
    <div className="overflow-auto rounded-[24px] bg-white p-4">
      <div className="relative mx-auto w-fit">
        {/* Document preview image */}
        <img
          src={previewUrl}
          alt={document.original_filename}
          className="max-w-full rounded-2xl transition-opacity duration-300"
          style={{ opacity: isLoaded ? 1 : 0 }}
          onLoad={() => setIsLoaded(true)}
        />

        {/* High-Precision Overlay Layer - Only show when image is sized */}
        <div className="pointer-events-none absolute inset-0">
          {isLoaded && activeRegion && activeRegion.bboxes ? (
            <ValueHighlight
              bboxes={activeRegion.bboxes}
              color={activeRegion.color}
              active={true}
            />
          ) : null}
        </div>

        {/* Placeholder banner for unmapped fields */}
        {activeFieldKey && (activeRegion as HeaderRegion)?.status === "unmapped" ? (
          <div className="pointer-events-none absolute inset-x-6 top-6 z-20 rounded-2xl bg-[#0F172A]/80 border border-orange-500/30 px-4 py-3 text-sm font-medium text-white backdrop-blur-sm">
            <span className="text-orange-400">⚠️ Unmapped Field:</span> Location of "{activeRegion?.label}" could not be safely detected in the document tokens.
          </div>
        ) : null}
      </div>
    </div>
  );
}
