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
  if (score >= 90) return "text-mint";
  if (score >= 70) return "text-amber";
  return "text-danger";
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

  // Extracted fields
  const allFields = [
    ...(document.raw_content?.normalized_fields ?? []),
    ...(document.raw_content?.dynamic_fields ?? []),
  ];
  if (allFields.length > 0) {
    rows.push(["Field", "Value", "Confidence"]);
    allFields.forEach((f) => {
      rows.push([f.label || f.key, f.value || "", `${f.confidence}%`]);
    });
    rows.push([]);
  }

  // Line items table
  const lineItems = document.raw_content?.line_items ?? [];
  if (lineItems.length > 0) {
    const colKeys = new Set<string>();
    lineItems.forEach((item) => {
      Object.keys(item.fields || {}).forEach((k) => colKeys.add(k));
    });
    const columns = Array.from(colKeys);
    rows.push(columns.map((c) => c.replace(/_/g, " ")));
    lineItems.forEach((item) => {
      rows.push(columns.map((col) => item.fields?.[col] || item.raw_row?.[col] || ""));
    });
  }

  return rows.map((r) => r.map((c) => `"${(c ?? "").replace(/"/g, '""')}"`).join(",")).join("\n");
}
