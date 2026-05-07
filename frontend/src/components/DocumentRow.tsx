import { useState } from "react";
import { Eye, FileText, Globe, LoaderCircle, Mail, Trash2, Upload } from "lucide-react";
import clsx from "clsx";
import type { DocumentRecord, PendingUpload } from "../types";
import { SUPPORTED_LANGUAGES } from "../types";
import { formatBytes, formatCategory, getDocumentConfidence } from "../lib/utils";

type PendingRowProps = {
  item: PendingUpload;
  onTypeChange: (id: string, value: PendingUpload["selectedType"]) => void;
  onLanguageChange: (id: string, value: string) => void;
  onProcess: (id: string) => void;
  onRemove: (id: string) => void;
};

export function PendingDocumentRow({ item, onTypeChange, onLanguageChange, onProcess, onRemove }: PendingRowProps) {
  const isUploading = item.status === "uploading";

  return (
    <div className="glass-card animate-fade-in rounded-2xl p-5">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-start gap-4">
          <div className="mt-1 rounded-xl bg-accent/10 p-3 text-accent/70">
            {isUploading ? <LoaderCircle className="h-5 w-5 animate-spin" /> : <FileText className="h-5 w-5" />}
          </div>
          <div>
            <div className="text-base font-semibold text-ink">{item.file.name}</div>
            <div className="mt-0.5 text-xs font-medium text-mist/50">{formatBytes(item.file.size)}</div>
            {isUploading ? (
              <div className="mt-3 text-sm font-semibold text-amber">Processing...</div>
            ) : null}
            {item.error ? <div className="mt-2 text-sm text-danger">{item.error}</div> : null}
          </div>
        </div>

        {!isUploading ? (
          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={item.selectedType}
              onChange={(event) => onTypeChange(item.id, event.target.value as PendingUpload["selectedType"])}
              className="rounded-xl border border-white/[0.06] bg-white/[0.04] px-3.5 py-2.5 text-sm text-ink outline-none transition-colors focus:border-accent/30"
            >
              <option value="auto">Auto Detect</option>
              <option value="purchase_order">Purchase Order</option>
              <option value="invoice">Invoice</option>
            </select>
            <div className="relative">
              <Globe className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-mist/40" />
              <select
                value={item.targetLanguage}
                onChange={(event) => onLanguageChange(item.id, event.target.value)}
                className="rounded-xl border border-white/[0.06] bg-white/[0.04] py-2.5 pl-8 pr-3.5 text-sm text-ink outline-none appearance-none min-w-[150px] transition-colors focus:border-accent/30"
              >
                {SUPPORTED_LANGUAGES.map((lang) => (
                  <option key={lang} value={lang}>
                    {lang}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              onClick={() => onProcess(item.id)}
              className="rounded-xl bg-gradient-to-r from-accent to-mint px-5 py-2.5 text-sm font-semibold text-white shadow-glow transition-all duration-200 hover:shadow-lg hover:brightness-110"
            >
              Process
            </button>
            <button type="button" onClick={() => onRemove(item.id)} className="text-mist/30 transition-colors hover:text-danger">
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        ) : (
          <button type="button" onClick={() => onRemove(item.id)} className="self-start text-mist/30 transition-colors hover:text-danger">
            <Trash2 className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  );
}

type DocumentRowProps = {
  document: DocumentRecord;
  highlighted?: boolean;
  onView: (document: DocumentRecord) => void;
  onDelete: (document: DocumentRecord) => void;
  onProcess?: (document: DocumentRecord, targetLanguage: string) => void;
  processingId?: string | null;
  processingProgress?: number;
};

export function DocumentRow({ document, highlighted, onView, onDelete, onProcess, processingId, processingProgress }: DocumentRowProps) {
  const confidence = getDocumentConfidence(document);
  const fieldsCount =
    (document.raw_content?.normalized_fields?.length ?? 0) +
    (document.raw_content?.dynamic_fields?.length ?? 0) +
    (document.raw_content?.line_items?.length ?? 0);

  const isUploaded = document.status === "uploaded";
  const isProcessing = processingId === document.id;
  const isEmail = document.upload_source === "email";

  return (
    <div
      className={clsx(
        "glass-card animate-slide-up rounded-2xl p-5 transition-all duration-200",
        highlighted && "ring-1 ring-accent/30 border-accent/20 shadow-glow",
      )}
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-start gap-4">
          {isUploaded || isProcessing ? (
            <div className="mt-1 rounded-xl bg-accent/10 p-2.5 text-accent/70">
              {isProcessing ? (
                <LoaderCircle className="h-5 w-5 animate-spin" />
              ) : isEmail ? (
                <Mail className="h-5 w-5" />
              ) : (
                <Upload className="h-5 w-5" />
              )}
            </div>
          ) : (
            <div className="mt-1 rounded-xl bg-mint/10 p-2.5 text-mint">
              <div className="h-5 w-5 rounded-full border-2 border-current flex items-center justify-center">
                <div className="h-2 w-2 rounded-full bg-current" />
              </div>
            </div>
          )}
          <div>
            <div className="flex items-center gap-2.5">
              <div className="text-base font-semibold text-ink">{document.original_filename}</div>
              {isEmail && (
                <span className="inline-flex items-center gap-1 rounded-lg border border-white/[0.06] bg-white/[0.03] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-mist/60">
                  <Mail className="h-2.5 w-2.5" />
                  Email
                </span>
              )}
              {!isEmail && document.upload_source === "manual" && (
                <span className="inline-flex items-center gap-1 rounded-lg border border-white/[0.06] bg-white/[0.03] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-mist/60">
                  <Upload className="h-2.5 w-2.5" />
                  Manual
                </span>
              )}
            </div>
            <div className="mt-0.5 text-xs font-medium text-mist/40">{formatBytes(document.file_size_bytes)}</div>

            {isProcessing ? (
              <div className="mt-3 text-sm font-semibold text-amber">Processing...</div>
            ) : (
              <div className="mt-3 text-sm font-medium">
                {document.status === "parsed" ? (
                  <span className="text-mint">
                    {`Extracted ${fieldsCount || 0} fields`}
                    {confidence ? ` — ${confidence}% confidence` : ""}
                    {document.raw_content?.language && document.raw_content.language !== "en"
                      ? ` — ${document.raw_content.language.toUpperCase()}`
                      : ""}
                    {document.category ? ` — ${formatCategory(document.category)}` : ""}
                  </span>
                ) : document.status === "uploaded" ? (
                  <span className="text-amber/80">Uploaded — Ready for processing</span>
                ) : document.status === "failed" ? (
                  <span className="text-danger">{document.error_message ? `Failed — ${document.error_message}` : "Failed"}</span>
                ) : (
                  <span className="text-amber/80">Processing…</span>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          {isUploaded && !isProcessing && onProcess ? (
            <UploadedDocumentActions
              document={document}
              onProcess={onProcess}
              onDelete={onDelete}
            />
          ) : (
            <>
              <button
                type="button"
                onClick={() => onView(document)}
                className="inline-flex items-center gap-2 rounded-xl border border-white/[0.06] bg-white/[0.03] px-4 py-2.5 text-sm font-medium text-ink transition-all duration-200 hover:bg-white/[0.06] hover:border-accent/20 hover:shadow-glow"
              >
                <Eye className="h-3.5 w-3.5" />
                View Results
              </button>
              <button type="button" onClick={() => onDelete(document)} className="text-mist/30 transition-colors hover:text-danger p-1">
                <Trash2 className="h-4 w-4" />
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/* ── Inline actions for uploaded-but-not-processed documents ── */

type UploadedActionsProps = {
  document: DocumentRecord;
  onProcess: (document: DocumentRecord, targetLanguage: string) => void;
  onDelete: (document: DocumentRecord) => void;
};

function UploadedDocumentActions({ document, onProcess, onDelete }: UploadedActionsProps) {
  const [selectedType, setSelectedType] = useState<string>("auto");
  const [targetLanguage, setTargetLanguage] = useState<string>("English");

  return (
    <div className="flex flex-wrap items-center gap-2.5">
      <select
        value={selectedType}
        onChange={(e) => setSelectedType(e.target.value)}
        className="rounded-xl border border-white/[0.06] bg-white/[0.04] px-3.5 py-2.5 text-sm text-ink outline-none transition-colors focus:border-accent/30"
      >
        <option value="auto">Auto Detect</option>
        <option value="purchase_order">Purchase Order</option>
        <option value="invoice">Invoice</option>
      </select>
      <div className="relative">
        <Globe className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-mist/40" />
        <select
          value={targetLanguage}
          onChange={(e) => setTargetLanguage(e.target.value)}
          className="rounded-xl border border-white/[0.06] bg-white/[0.04] py-2.5 pl-8 pr-3.5 text-sm text-ink outline-none appearance-none min-w-[150px] transition-colors focus:border-accent/30"
        >
          {SUPPORTED_LANGUAGES.map((lang) => (
            <option key={lang} value={lang}>
              {lang}
            </option>
          ))}
        </select>
      </div>
      <button
        type="button"
        onClick={() => onProcess(document, targetLanguage)}
        className="rounded-xl bg-gradient-to-r from-accent to-mint px-5 py-2.5 text-sm font-semibold text-white shadow-glow transition-all duration-200 hover:shadow-lg hover:brightness-110"
      >
        Process
      </button>
      <button type="button" onClick={() => onDelete(document)} className="text-mist/30 transition-colors hover:text-danger p-1">
        <Trash2 className="h-4 w-4" />
      </button>
    </div>
  );
}
