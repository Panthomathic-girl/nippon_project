import { Eye, FileText, Globe, LoaderCircle, Sparkles, Trash2 } from "lucide-react";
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
              <div className="mt-5 w-full min-w-[320px] lg:min-w-[540px]">
                <div className="mb-2 flex items-center justify-between text-sm text-[#97ABC9]">
                  <span>Extracting document data...</span>
                  <span className="text-accent">{Math.round(item.progress)}%</span>
                </div>
                <div className="h-3 rounded-full bg-[#223149]">
                  <div
                    className="h-3 rounded-full bg-gradient-to-r from-[#5488FF] to-[#6CC2FF] transition-all"
                    style={{ width: `${item.progress}%` }}
                  />
                </div>
              </div>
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
  onProcess?: (document: DocumentRecord) => void;
};

export function DocumentRow({ document, highlighted, onView, onDelete, onProcess }: DocumentRowProps) {
  const confidence = getDocumentConfidence(document);
  const colorRegions = document.raw_content?.color_regions;
  const fieldsCount = colorRegions 
    ? (colorRegions.header_regions?.length ?? 0) + (colorRegions.table_rows?.length ?? 0)
    : (document.raw_content?.normalized_fields?.length ?? 0) +
      (document.raw_content?.dynamic_fields?.length ?? 0) +
      (document.raw_content?.line_items?.length ?? 0);

  const isPending = document.status === "pending";
  const isEmail = document.source === "email";

  return (
    <div
      className={clsx(
        "rounded-[24px] border bg-[#182233]/90 p-5 shadow-panel transition",
        highlighted ? "border-[#4E76B0] ring-1 ring-[#4E76B0]/40" : "border-[#24334A]",
      )}
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-start gap-4">
          <div className={clsx(
            "mt-1 rounded-full border p-2",
            isPending ? "border-orange-500/50 bg-orange-500/10 text-orange-400" : "border-[#2B7F75] bg-[#173B3B] text-[#61D2B3]"
          )}>
            <div className="h-6 w-6 rounded-full border-2 border-current" />
          </div>
          <div>
            <div className="flex items-center gap-3">
              <div className="text-2xl font-semibold text-ink">{document.original_filename}</div>
              {isEmail && (
                <span className="rounded-full bg-[#2A3B58] px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-[#7FA3FF]">
                  📥 Email
                </span>
              )}
            </div>
            <div className="mt-1 text-sm text-mist">{formatBytes(document.file_size_bytes)}</div>
            <div className="mt-4 text-base text-[#58C9B0]">
              {document.status === "parsed" ? (
                <span>
                  {`Extracted ${fieldsCount || 0} fields`}
                  {confidence ? ` — ${confidence}% confidence` : ""}
                  {document.category ? ` — ${formatCategory(document.category)}` : ""}
                </span>
              ) : isPending ? (
                <span className="text-[#F4B043]">Awaiting Review...</span>
              ) : (
                <span className="text-[#F4B043]">Processing…</span>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {isPending ? (
            <button
              type="button"
              onClick={() => onProcess?.(document)}
              className="inline-flex items-center gap-2 rounded-2xl bg-gradient-to-r from-[#5A9BFF] to-[#62D3C0] px-6 py-3 text-sm font-semibold text-white transition hover:opacity-90"
            >
              <Sparkles className="h-4 w-4" />
              Process Now
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onView(document)}
              className="inline-flex items-center gap-2 rounded-2xl border border-[#2D3D59] bg-[#1B2638] px-5 py-3 text-sm font-semibold text-ink transition hover:border-[#46648D]"
            >
              <Eye className="h-4 w-4" />
              View Results
            </button>
          )}
          <button type="button" onClick={() => onDelete(document)} className="text-[#8498B8]">
            <Trash2 className="h-5 w-5" />
          </button>
        </div>
      </div>
    </div>
  );
}
