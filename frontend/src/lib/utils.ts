import type { DocumentRecord } from "../types";

export function formatBytes(bytes: number | undefined): string {
  if (bytes === undefined || bytes === 0) return "0 Bytes";
  const k = 1024;
  const sizes = ["Bytes", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i];
}

export function getDocumentConfidence(document: DocumentRecord): number {
  return document.raw_content?.confidence_score ?? 0;
}

export function formatCategory(category: string): string {
  if (!category) return "Unknown";
  return category
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

export function confidenceTone(score: number): string {
  if (score >= 90) return "text-[#69D5B8]";
  if (score >= 70) return "text-[#F4B043]";
  return "text-[#FF6B6B]";
}

export function downloadFile(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

export function toCsv(document: DocumentRecord): string {
  const rows: string[][] = [];
  
  // Header section
  rows.push(["Original Filename", document.original_filename]);
  rows.push(["Category", document.category]);
  rows.push(["Confidence", `${document.raw_content?.confidence_score ?? 0}%`]);
  rows.push([]);

  const regions = document.raw_content?.color_regions;
  if (regions) {
    // Header fields
    rows.push(["Field", "Value (Translated)", "Value (Original)", "Confidence"]);
    regions.header_regions.forEach((hr) => {
      rows.push([hr.label, hr.value, hr.value_original, `${hr.confidence}%`]);
    });
    rows.push([]);

    // Table
    if (regions.table_columns.length > 0) {
      const header = regions.table_columns.map((c) => c.label);
      rows.push(header);
      regions.table_rows.forEach((row) => {
        rows.push(row.cells.map((c) => c.value));
      });
    }
  }

  return rows.map((r) => r.map((c) => `"${c}"`).join(",")).join("\n");
}
