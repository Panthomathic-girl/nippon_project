import { Copy, Download, Send, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import {
  confidenceTone,
  downloadFile,
  formatCategory,
  toCsv,
} from "../lib/utils";
import type { DocumentRecord, HeaderRegion, TableColumn, TableRow } from "../types";
import { DocumentViewer } from "./DocumentViewer";

type ResultsDrawerProps = {
  document: DocumentRecord | null;
  onClose: () => void;
  onRefresh: (id: string) => Promise<void> | void;
};

export function ResultsDrawer({ document, onClose, onRefresh }: ResultsDrawerProps) {
  const [fileUrl, setFileUrl] = useState("");
  const [toast, setToast] = useState("");
  const [activeFieldKey, setActiveFieldKey] = useState<string | null>(null);
  const [activeColumnKey, setActiveColumnKey] = useState<string | null>(null);

  useEffect(() => {
    if (!document) {
      setFileUrl("");
      return;
    }
    setFileUrl(api.getDocumentPreviewUrl(document.id));
  }, [document]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 2200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  // ── Color regions from backend ──────────────────────────────────
  const colorRegions = document?.raw_content?.color_regions;
  const headerRegions: HeaderRegion[] = colorRegions?.header_regions ?? [];
  const tableColumns: TableColumn[] = colorRegions?.table_columns ?? [];
  const tableRows: TableRow[] = colorRegions?.table_rows ?? [];

  // ── Fallback: use old fields if no color_regions exist ──────────
  const fallbackFields = useMemo(() => {
    if (headerRegions.length > 0) return [];
    const n = document?.raw_content?.normalized_fields ?? [];
    const d = document?.raw_content?.dynamic_fields ?? [];
    return [...n, ...d];
  }, [document, headerRegions.length]);

  const fallbackLineItems = useMemo(() => {
    if (tableRows.length > 0) return [];
    return document?.raw_content?.line_items ?? [];
  }, [document, tableRows.length]);

  if (!document) return null;

  const handleCopyJson = async () => {
    await navigator.clipboard.writeText(JSON.stringify(document.raw_content, null, 2));
    setToast("JSON copied");
  };

  const handleDownloadCsv = () => {
    downloadFile(
      `${document.original_filename}.csv`,
      toCsv(document),
      "text/csv;charset=utf-8",
    );
    setToast("CSV downloaded");
  };

  const totalFields = headerRegions.length + tableRows.length || fallbackFields.length + fallbackLineItems.length;

  return (
    <div className="fixed inset-0 z-50 bg-[#07101C]/78 backdrop-blur-sm">
      <div className="flex h-full flex-col bg-[#121B2A]">
        {/* ── Top bar ────────────────────────────────────────────── */}
        <div className="flex items-center justify-between border-b border-[#25344C] px-6 py-4">
          <div>
            <div className="text-2xl font-semibold text-ink">{document.original_filename}</div>
            <div className="text-sm text-mist">
              {totalFields.toLocaleString()} fields extracted
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={handleCopyJson}
              className="inline-flex items-center gap-2 rounded-2xl border border-[#2D3D59] px-4 py-3 text-sm text-ink"
            >
              <Copy className="h-4 w-4" />
              Copy as JSON
            </button>
            <button
              type="button"
              onClick={handleDownloadCsv}
              className="inline-flex items-center gap-2 rounded-2xl border border-[#2D3D59] px-4 py-3 text-sm text-ink"
            >
              <Download className="h-4 w-4" />
              Download CSV
            </button>
            <button
              type="button"
              onClick={() => setToast("Routed to ERP queue")}
              className="inline-flex items-center gap-2 rounded-2xl bg-gradient-to-r from-[#5A9BFF] to-[#62D3C0] px-5 py-3 text-sm font-semibold text-white"
            >
              <Send className="h-4 w-4" />
              Confirm & Route to ERP
            </button>
            <button type="button" onClick={onClose} className="text-[#8BA0C0]">
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* ── Two-column layout ───────────────────────────────────── */}
        <div className="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-[1.55fr_1fr]">
          {/* Left panel — Original Document */}
          <div className="min-h-0 overflow-auto p-6">
            <div className="mb-3 text-xs font-semibold uppercase tracking-[0.16em] text-[#8BA0C0]">
              Original Document
            </div>
            <DocumentViewer
              document={document}
              previewUrl={fileUrl}
              activeFieldKey={activeFieldKey}
              activeColumnKey={activeColumnKey}
            />
          </div>

          {/* Right panel — Extracted Data */}
          <div className="min-h-0 overflow-auto border-l border-[#25344C] bg-[#141E2D] p-5">
            {/* Confidence bar */}
            <div className="mb-5 flex items-center gap-3 text-lg">
              <span className="text-mist">Overall:</span>
              <span className={confidenceTone(document.raw_content?.confidence_score ?? 0)}>
                {document.raw_content?.confidence_score ?? 0}%
              </span>
              <div className="h-3 flex-1 rounded-full bg-[#223149]">
                <div
                  className="h-3 rounded-full bg-gradient-to-r from-[#5488FF] to-[#62D3C0]"
                  style={{ width: `${document.raw_content?.confidence_score ?? 0}%` }}
                />
              </div>
              <span className="rounded-full bg-[#1C453F] px-3 py-1 text-sm text-[#69D5B8]">
                {formatCategory(document.category)}
              </span>
            </div>

            {/* ── FIELDS SECTION: Original + Translated ──────── */}
            {headerRegions.length > 0 ? (
              <div className="mb-6 space-y-5">
                {/* ── ORIGINAL FIELDS (Japanese values) ────────── */}
                <div>
                  <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                    Original Fields
                  </div>
                  <div className="space-y-2">
                    {headerRegions.map((hr) => (
                      <button
                        key={`orig-field-${hr.field_key}`}
                        type="button"
                        className="group flex w-full items-stretch overflow-hidden rounded-2xl border border-[#25344C] bg-[#182233]/80 text-left transition hover:border-[#3A5070]"
                        onMouseEnter={() => {
                          setActiveFieldKey(hr.field_key);
                          setActiveColumnKey(null);
                        }}
                        onMouseLeave={() => setActiveFieldKey(null)}
                      >
                        <div
                          className="w-[5px] shrink-0 transition-all group-hover:w-[7px]"
                          style={{ backgroundColor: hr.color }}
                        />
                        <div className="flex-1 px-4 py-3">
                          <div className="flex items-center justify-between">
                            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#8BA0C0]">
                              {hr.label}
                            </span>
                            <span className="text-xs font-semibold text-[#74D6BA]">
                              {hr.confidence}%
                            </span>
                          </div>
                          <div className="mt-1 text-base font-semibold text-ink">
                            {hr.value_original || hr.value || "Not detected"}
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                {/* ── TRANSLATED FIELDS (English values) ─────────── */}
                <div>
                  <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                    Translated Fields
                  </div>
                  <div className="space-y-2">
                    {headerRegions.map((hr) => (
                      <button
                        key={`trans-field-${hr.field_key}`}
                        type="button"
                        className="group flex w-full items-stretch overflow-hidden rounded-2xl border border-[#25344C] bg-[#182233]/80 text-left transition hover:border-[#3A5070]"
                        onMouseEnter={() => {
                          setActiveFieldKey(hr.field_key);
                          setActiveColumnKey(null);
                        }}
                        onMouseLeave={() => setActiveFieldKey(null)}
                      >
                        <div
                          className="w-[5px] shrink-0 transition-all group-hover:w-[7px]"
                          style={{ backgroundColor: hr.color }}
                        />
                        <div className="flex-1 px-4 py-3">
                          <div className="flex items-center justify-between">
                            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#8BA0C0]">
                              {hr.label}
                            </span>
                            <span className="text-xs font-semibold text-[#74D6BA]">
                              {hr.confidence}%
                            </span>
                          </div>
                          <div className="mt-1 text-base font-semibold text-ink">
                            {hr.value || "Not detected"}
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : fallbackFields.length > 0 ? (
              /* Fallback: old-style fields when color_regions not available */
              <div className="mb-6 space-y-2">
                <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                  Fields
                </div>
                {fallbackFields.map((field) => (
                  <div
                    key={field.key}
                    className="rounded-2xl border border-[#25344C] bg-[#182233]/80 px-4 py-3"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-[#8BA0C0]">
                        {field.label}
                      </span>
                      <span className="text-xs font-semibold text-[#74D6BA]">
                        {field.confidence}%
                      </span>
                    </div>
                    <div className="mt-1 text-base font-semibold text-ink">
                      {field.value || "Not detected"}
                    </div>
                  </div>
                ))}
              </div>
            ) : null}

            {/* ── TABLE SECTION: Original (Japanese) + Translated ─ */}
            {tableColumns.length > 0 && tableRows.length > 0 ? (
              <div className="space-y-5">
                {/* ── ORIGINAL TABLE (Japanese column headers) ──── */}
                <div className="rounded-[20px] border border-[#25344C] bg-[#182233]/70 p-4">
                  <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                    Line Items — Original Table
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-sm">
                      <thead>
                        <tr>
                          {tableColumns.map((col) => (
                            <th
                              key={`orig-h-${col.column_key}`}
                              className="group cursor-pointer border-b border-[#2B3E58] px-3 py-2.5 text-left"
                              onMouseEnter={() => {
                                setActiveColumnKey(col.column_key);
                                setActiveFieldKey(null);
                              }}
                              onMouseLeave={() => setActiveColumnKey(null)}
                            >
                              <div className="flex items-center gap-2">
                                <div
                                  className="h-4 w-[4px] shrink-0 rounded-sm transition-all group-hover:w-[6px]"
                                  style={{ backgroundColor: col.color }}
                                />
                                <span className="text-[11px] font-bold uppercase tracking-wider text-[#A0B6D3]">
                                  {col.label_original || col.label}
                                </span>
                              </div>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {tableRows.map((row, rowIdx) => (
                          <tr
                            key={`orig-row-${row.row_number}-${rowIdx}`}
                            className="border-b border-[#1E2D42] transition hover:bg-[#1B2940]"
                          >
                            {row.cells.map((cell, cellIdx) => (
                              <td
                                key={`orig-${row.row_number}-${cell.column_key}-${cellIdx}`}
                                className="px-3 py-2.5 text-[#D4E0F0]"
                                onMouseEnter={() => {
                                  setActiveColumnKey(cell.column_key);
                                  setActiveFieldKey(null);
                                }}
                                onMouseLeave={() => setActiveColumnKey(null)}
                              >
                                <div className="flex items-center gap-2">
                                  <div
                                    className="h-3 w-[3px] shrink-0 rounded-sm"
                                    style={{ backgroundColor: cell.color }}
                                  />
                                  <span>{cell.value_original || cell.value || "—"}</span>
                                </div>
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {tableRows.length > 0 ? (
                    <div className="mt-3 text-xs text-[#6A82A3]">
                      {tableRows.length} row{tableRows.length !== 1 ? "s" : ""} ·
                      Hover a column header to highlight on document
                    </div>
                  ) : null}
                </div>

                {/* ── TRANSLATED TABLE (English column headers) ──── */}
                <div className="rounded-[20px] border border-[#25344C] bg-[#182233]/70 p-4">
                  <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                    Line Items — Translated Table
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-sm">
                      <thead>
                        <tr>
                          {tableColumns.map((col) => (
                            <th
                              key={`trans-h-${col.column_key}`}
                              className="group cursor-pointer border-b border-[#2B3E58] px-3 py-2.5 text-left"
                              onMouseEnter={() => {
                                setActiveColumnKey(col.column_key);
                                setActiveFieldKey(null);
                              }}
                              onMouseLeave={() => setActiveColumnKey(null)}
                            >
                              <div className="flex items-center gap-2">
                                <div
                                  className="h-4 w-[4px] shrink-0 rounded-sm transition-all group-hover:w-[6px]"
                                  style={{ backgroundColor: col.color }}
                                />
                                <span className="text-[11px] font-bold uppercase tracking-wider text-[#A0B6D3]">
                                  {col.label}
                                </span>
                              </div>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {tableRows.map((row, rowIdx) => (
                          <tr
                            key={`trans-row-${row.row_number}-${rowIdx}`}
                            className="border-b border-[#1E2D42] transition hover:bg-[#1B2940]"
                          >
                            {row.cells.map((cell, cellIdx) => (
                              <td
                                key={`trans-${row.row_number}-${cell.column_key}-${cellIdx}`}
                                className="px-3 py-2.5 text-[#D4E0F0]"
                                onMouseEnter={() => {
                                  setActiveColumnKey(cell.column_key);
                                  setActiveFieldKey(null);
                                }}
                                onMouseLeave={() => setActiveColumnKey(null)}
                              >
                                <div className="flex items-center gap-2">
                                  <div
                                    className="h-3 w-[3px] shrink-0 rounded-sm"
                                    style={{ backgroundColor: cell.color }}
                                  />
                                  <span>{cell.value || "—"}</span>
                                </div>
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {tableRows.length > 0 ? (
                    <div className="mt-3 text-xs text-[#6A82A3]">
                      {tableRows.length} row{tableRows.length !== 1 ? "s" : ""} ·
                      Hover a column header to highlight on document
                    </div>
                  ) : null}
                </div>
              </div>
            ) : fallbackLineItems.length > 0 ? (
              /* Fallback: old-style line items */
              <div className="rounded-[20px] border border-[#25344C] bg-[#182233]/70 p-4">
                <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                  Line Items
                </div>
                <div className="space-y-2">
                  {fallbackLineItems.map((item, index) => (
                    <div
                      key={`${item.row_number}-${index}`}
                      className="rounded-2xl border border-[#25344C] bg-[#121B2A] px-4 py-3"
                    >
                      <div className="text-sm text-[#AFC2DF]">
                        Row {item.row_number}
                        {item.fields.quantity ? ` · Qty ${item.fields.quantity}` : ""}
                        {item.fields.size ? ` · ${item.fields.size}` : ""}
                      </div>
                      <div className="mt-1 text-base font-medium text-ink">
                        {item.fields.product_name ?? "Line item"}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            {/* ── SUMMARY SECTION ──────────────────────────── */}
            {document.raw_content?.summary ? (
              <div className="mt-6 rounded-[20px] border border-[#25344C] bg-[#182233]/70 p-5">
                <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                  Document Summary
                </div>
                <p className="text-sm leading-relaxed text-[#D4E0F0]">
                  {document.raw_content.summary}
                </p>
              </div>
            ) : null}
          </div>
        </div>

        {/* Toast */}
        {toast ? (
          <div className="fixed bottom-6 right-6 rounded-2xl border border-[#2D3D59] bg-[#182233] px-4 py-3 text-sm text-ink shadow-panel">
            {toast}
          </div>
        ) : null}
      </div>
    </div>
  );
}
