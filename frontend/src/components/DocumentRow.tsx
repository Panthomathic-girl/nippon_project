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
    <div className="rounded-[24px] border border-[#24334A] bg-[#182233]/90 p-5 shadow-panel">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-start gap-4">
          <div className="mt-1 rounded-full bg-[#2A3B58] p-3 text-[#7FA3FF]">
            {isUploading ? <LoaderCircle className="h-6 w-6 animate-spin" /> : <FileText className="h-6 w-6" />}
          </div>
          <div>
            <div className="text-2xl font-semibold text-ink">{item.file.name}</div>
            <div className="mt-1 text-sm text-mist">{formatBytes(item.file.size)}</div>
            {isUploading ? (
              <div className="mt-4 text-base font-semibold text-[#F4B043]">Processing...</div>
            ) : null}
            {item.error ? <div className="mt-2 text-sm text-[#FF8484]">{item.error}</div> : null}
          </div>
        </div>

        {!isUploading ? (
          <div className="flex flex-wrap items-center gap-3">
            <select
              value={item.selectedType}
              onChange={(event) => onTypeChange(item.id, event.target.value as PendingUpload["selectedType"])}
              className="rounded-2xl border border-[#2D3D59] bg-[#243147] px-4 py-3 text-sm text-ink outline-none"
            >
              <option value="auto">Auto Detect</option>
              <option value="purchase_order">Purchase Order</option>
              <option value="invoice">Invoice</option>
            </select>
            <div className="relative">
              <Globe className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8BA5CC]" />
              <select
                value={item.targetLanguage}
                onChange={(event) => onLanguageChange(item.id, event.target.value)}
                className="rounded-2xl border border-[#2D3D59] bg-[#243147] py-3 pl-9 pr-4 text-sm text-ink outline-none appearance-none min-w-[160px]"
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
              className="rounded-2xl bg-gradient-to-r from-[#5A9BFF] to-[#62D3C0] px-5 py-3 text-sm font-semibold text-white"
            >
              Process
            </button>
            <button type="button" onClick={() => onRemove(item.id)} className="text-[#8498B8]">
              <Trash2 className="h-5 w-5" />
            </button>
          </div>
        ) : (
          <button type="button" onClick={() => onRemove(item.id)} className="self-start text-[#8498B8]">
            <Trash2 className="h-5 w-5" />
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
        "rounded-[24px] border bg-[#182233]/90 p-5 shadow-panel transition",
        highlighted ? "border-[#4E76B0] ring-1 ring-[#4E76B0]/40" : "border-[#24334A]",
      )}
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-start gap-4">
          {isUploaded || isProcessing ? (
            <div className="mt-1 rounded-full bg-[#2A3B58] p-2 text-[#7FA3FF]">
              {isProcessing ? (
                <LoaderCircle className="h-6 w-6 animate-spin" />
              ) : isEmail ? (
                <Mail className="h-6 w-6" />
              ) : (
                <Upload className="h-6 w-6" />
              )}
            </div>
          ) : (
            <div className="mt-1 rounded-full border border-[#2B7F75] bg-[#173B3B] p-2 text-[#61D2B3]">
              <div className="h-6 w-6 rounded-full border-2 border-current" />
            </div>
          )}
          <div>
            <div className="flex items-center gap-3">
              <div className="text-2xl font-semibold text-ink">{document.original_filename}</div>
              {isEmail && (
                <span className="inline-flex items-center gap-1 rounded-full border border-[#3D4E6E] bg-[#1E2D45] px-2.5 py-0.5 text-xs font-medium text-[#8BA5CC]">
                  <Mail className="h-3 w-3" />
                  Email
                </span>
              )}
              {!isEmail && document.upload_source === "manual" && (
                <span className="inline-flex items-center gap-1 rounded-full border border-[#3D4E6E] bg-[#1E2D45] px-2.5 py-0.5 text-xs font-medium text-[#8BA5CC]">
                  <Upload className="h-3 w-3" />
                  Manual
                </span>
              )}
            </div>
            <div className="mt-1 text-sm text-mist">{formatBytes(document.file_size_bytes)}</div>

            {isProcessing ? (
              <div className="mt-4 text-base font-semibold text-[#F4B043]">Processing...</div>
            ) : (
              <div className="mt-4 text-base">
                {document.status === "parsed" ? (
                  <span className="text-[#58C9B0]">
                    {`Extracted ${fieldsCount || 0} fields`}
                    {confidence ? ` — ${confidence}% confidence` : ""}
                    {document.raw_content?.language && document.raw_content.language !== "en"
                      ? ` — ${document.raw_content.language.toUpperCase()}`
                      : ""}
                    {document.category ? ` — ${formatCategory(document.category)}` : ""}
                  </span>
                ) : document.status === "uploaded" ? (
                  <span className="text-[#F4B043]">Uploaded — Ready for processing</span>
                ) : document.status === "failed" ? (
                  <span className="text-[#FF8484]">Failed{document.error_message ? ` — ${document.error_message}` : ""}</span>
                ) : (
                  <span className="text-[#F4B043]">Processing…</span>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center gap-3">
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
                className="inline-flex items-center gap-2 rounded-2xl border border-[#2D3D59] bg-[#1B2638] px-5 py-3 text-sm font-semibold text-ink transition hover:border-[#46648D]"
              >
                <Eye className="h-4 w-4" />
                View Results
              </button>
              <button type="button" onClick={() => onDelete(document)} className="text-[#8498B8]">
                <Trash2 className="h-5 w-5" />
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
    <div className="flex flex-wrap items-center gap-3">
      <select
        value={selectedType}
        onChange={(e) => setSelectedType(e.target.value)}
        className="rounded-2xl border border-[#2D3D59] bg-[#243147] px-4 py-3 text-sm text-ink outline-none"
      >
        <option value="auto">Auto Detect</option>
        <option value="purchase_order">Purchase Order</option>
        <option value="invoice">Invoice</option>
      </select>
      <div className="relative">
        <Globe className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8BA5CC]" />
        <select
          value={targetLanguage}
          onChange={(e) => setTargetLanguage(e.target.value)}
          className="rounded-2xl border border-[#2D3D59] bg-[#243147] py-3 pl-9 pr-4 text-sm text-ink outline-none appearance-none min-w-[160px]"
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
        className="rounded-2xl bg-gradient-to-r from-[#5A9BFF] to-[#62D3C0] px-5 py-3 text-sm font-semibold text-white"
      >
        Process
      </button>
      <button type="button" onClick={() => onDelete(document)} className="text-[#8498B8]">
        <Trash2 className="h-5 w-5" />
      </button>
    </div>
  );
}
