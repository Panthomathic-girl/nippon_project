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
  const confidenceScore = document.raw_content?.confidence_score ?? 0;

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm animate-fade-in">
      <div className="flex h-full flex-col bg-surface">
        {/* ── Top bar ────────────────────────────────────────────── */}
        <div className="flex items-center justify-between border-b border-white/[0.06] px-6 py-4 bg-panel/80 backdrop-blur-md">
          <div>
            <div className="text-lg font-semibold text-ink">{document.original_filename}</div>
            <div className="text-xs font-medium text-mist/50">
              {totalFields.toLocaleString()} fields extracted
            </div>
          </div>
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={handleCopyJson}
              className="inline-flex items-center gap-2 rounded-xl border border-white/[0.06] bg-white/[0.03] px-3.5 py-2.5 text-sm font-medium text-ink transition-all hover:bg-white/[0.06]"
            >
              <Copy className="h-3.5 w-3.5" />
              Copy JSON
            </button>
            <button
              type="button"
              onClick={handleDownloadCsv}
              className="inline-flex items-center gap-2 rounded-xl border border-white/[0.06] bg-white/[0.03] px-3.5 py-2.5 text-sm font-medium text-ink transition-all hover:bg-white/[0.06]"
            >
              <Download className="h-3.5 w-3.5" />
              CSV
            </button>
            <button
              type="button"
              onClick={() => setToast("Routed to ERP queue")}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-accent to-mint px-4 py-2.5 text-sm font-semibold text-white shadow-glow transition-all hover:brightness-110"
            >
              <Send className="h-3.5 w-3.5" />
              Confirm & Route
            </button>
            <button type="button" onClick={onClose} className="ml-1 rounded-lg p-2 text-mist/40 transition-colors hover:text-ink hover:bg-white/[0.04]">
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* ── Two-column layout ───────────────────────────────────── */}
        <div className="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-[1.55fr_1fr]">
          {/* Left panel — Original Document */}
          <div className="min-h-0 overflow-auto p-6">
            <div className="mb-3 text-[10px] font-bold uppercase tracking-[0.2em] text-mist/40">
              Original Document
            </div>
            <DocumentViewer
              document={document}
              previewUrl={fileUrl}
            />
          </div>

          {/* Right panel — Extracted Data */}
          <div className="min-h-0 overflow-auto border-l border-white/[0.06] bg-panel/40 p-5">
            {/* Confidence bar */}
            <div className="mb-5 flex items-center gap-3">
              <span className="text-sm font-medium text-mist/60">Overall:</span>
              <span className={`text-lg font-bold ${confidenceTone(confidenceScore)}`}>
                {confidenceScore}%
              </span>
              <div className="h-2 flex-1 rounded-full bg-white/[0.04] overflow-hidden">
                <div
                  className="h-2 rounded-full bg-gradient-to-r from-accent to-mint transition-all duration-700"
                  style={{ width: `${confidenceScore}%` }}
                />
              </div>
              <span className="rounded-lg bg-mint/10 px-2.5 py-1 text-xs font-semibold text-mint">
                {formatCategory(document.category)}
              </span>
            </div>

            {/* ── EXTRACTED FIELDS ──────────────────────────── */}
            {allFields.length > 0 ? (
              <div className="mb-6 space-y-2">
                <div className="mb-3 text-[10px] font-bold uppercase tracking-[0.2em] text-mist/40">
                  Extracted Fields
                </div>
                {allFields.map((field, idx) => (
                  <div
                    key={`${field.key}-${idx}`}
                    className="glass-card animate-slide-up rounded-xl px-4 py-3"
                    style={{ animationDelay: `${idx * 30}ms` }}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-bold uppercase tracking-[0.15em] text-mist/50">
                        {field.label}
                      </span>
                      <span className="text-[11px] font-semibold text-mint/80">
                        {field.confidence}%
                      </span>
                    </div>
                    <div className="mt-1 text-sm font-semibold text-ink">
                      {field.value || "Not detected"}
                    </div>
                  </div>
                ))}
              </div>
            ) : null}

            {/* ── LINE ITEMS TABLE ──────────────────────────── */}
            {lineItems.length > 0 && columnKeys.length > 0 ? (
              <div className="glass-card rounded-2xl p-4">
                <div className="mb-3 text-[10px] font-bold uppercase tracking-[0.2em] text-mist/40">
                  Line Items
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-sm">
                    <thead>
                      <tr>
                        {columnKeys.map((col) => (
                          <th
                            key={`h-${col}`}
                            className="border-b border-white/[0.06] px-3 py-2.5 text-left"
                          >
                            <span className="text-[10px] font-bold uppercase tracking-wider text-mist/40">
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
                          className="border-b border-white/[0.03] transition-colors hover:bg-white/[0.02]"
                        >
                          {columnKeys.map((col, cellIdx) => (
                            <td
                              key={`${item.row_number}-${col}-${cellIdx}`}
                              className="px-3 py-2.5 text-sm text-ink/80"
                            >
                              {item.fields?.[col] || item.raw_row?.[col] || "—"}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="mt-3 text-[11px] font-medium text-mist/30">
                  {lineItems.length} row{lineItems.length !== 1 ? "s" : ""}
                </div>
              </div>
            ) : null}

            {/* ── SUMMARY SECTION ──────────────────────────── */}
            {document.raw_content?.summary ? (
              <div className="mt-5 glass-card rounded-2xl p-5">
                <div className="mb-3 text-[10px] font-bold uppercase tracking-[0.2em] text-mist/40">
                  Document Summary
                </div>
                <p className="text-sm leading-relaxed text-ink/70">
                  {document.raw_content.summary}
                </p>
              </div>
            ) : null}
          </div>
        </div>

        {/* Toast */}
        {toast ? (
          <div className="fixed bottom-6 right-6 animate-slide-up glass rounded-xl px-4 py-3 text-sm font-medium text-ink shadow-panel">
            {toast}
          </div>
        ) : null}
      </div>
    </div>
  );
}
