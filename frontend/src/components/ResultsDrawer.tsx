import { Copy, Download, Send, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import {
  confidenceTone,
  downloadFile,
  formatCategory,
  toCsv,
} from "../lib/utils";
import type { DocumentRecord } from "../types";
import { DocumentViewer } from "./DocumentViewer";

type ResultsDrawerProps = {
  document: DocumentRecord | null;
  onClose: () => void;
  onRefresh: (id: string) => Promise<void> | void;
};

export function ResultsDrawer({ document, onClose, onRefresh }: ResultsDrawerProps) {
  const [fileUrl, setFileUrl] = useState("");
  const [toast, setToast] = useState("");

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

  // ── Fields from backend ──────────────────────────────────────────
  const allFields = useMemo(() => {
    const n = document?.raw_content?.normalized_fields ?? [];
    const d = document?.raw_content?.dynamic_fields ?? [];
    return [...n, ...d];
  }, [document]);

  const lineItems = useMemo(() => {
    return document?.raw_content?.line_items ?? [];
  }, [document]);

  // Collect unique column keys from line items
  const columnKeys = useMemo(() => {
    const keys: string[] = [];
    const seen = new Set<string>();
    for (const item of lineItems) {
      for (const k of Object.keys(item.fields || {})) {
        if (!seen.has(k)) {
          keys.push(k);
          seen.add(k);
        }
      }
    }
    return keys;
  }, [lineItems]);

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

  const totalFields = allFields.length + lineItems.length;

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

            {/* ── EXTRACTED FIELDS ──────────────────────────── */}
            {allFields.length > 0 ? (
              <div className="mb-6 space-y-2">
                <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                  Extracted Fields
                </div>
                {allFields.map((field) => (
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

            {/* ── LINE ITEMS TABLE ──────────────────────────── */}
            {lineItems.length > 0 && columnKeys.length > 0 ? (
              <div className="rounded-[20px] border border-[#25344C] bg-[#182233]/70 p-4">
                <div className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#8BA0C0]">
                  Line Items
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-sm">
                    <thead>
                      <tr>
                        {columnKeys.map((col) => (
                          <th
                            key={`h-${col}`}
                            className="border-b border-[#2B3E58] px-3 py-2.5 text-left"
                          >
                            <span className="text-[11px] font-bold uppercase tracking-wider text-[#A0B6D3]">
                              {col.replace(/_/g, " ")}
                            </span>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {lineItems.map((item, rowIdx) => (
                        <tr
                          key={`row-${item.row_number}-${rowIdx}`}
                          className="border-b border-[#1E2D42] transition hover:bg-[#1B2940]"
                        >
                          {columnKeys.map((col, cellIdx) => (
                            <td
                              key={`${item.row_number}-${col}-${cellIdx}`}
                              className="px-3 py-2.5 text-[#D4E0F0]"
                            >
                              {item.fields?.[col] || item.raw_row?.[col] || "—"}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="mt-3 text-xs text-[#6A82A3]">
                  {lineItems.length} row{lineItems.length !== 1 ? "s" : ""}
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
