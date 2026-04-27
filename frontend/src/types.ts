export type BoundingBox = {
  page: number;
  x: number;
  y: number;
  width: number;
  height: number;
  normalized?: boolean;
  text?: string;
  label?: string;
  field_key?: string;
};

export type ExtractedField = {
  key: string;
  label: string;
  value: string;
  value_english?: string;
  value_original?: string;
  confidence: number;
  source: string;
  is_dynamic: boolean;
  data_type?: string;
  source_key?: string;
  bounding_boxes?: BoundingBox[];
};

export type LineItem = {
  row_number: number;
  fields: Record<string, string>;
  raw_row: Record<string, string>;
  confidence: number;
  source: string;
  field_regions?: Record<string, BoundingBox[]>;
  bounding_boxes?: BoundingBox[];
};

export type PageDimension = {
  page: number;
  width: number;
  height: number;
  unit: string;
};

/* ── Color-coded validation types ──────────────────────────────── */

export type RegionRect = {
  page: number;
  x: number;
  y: number;
  width: number;
  height: number;
};

export type HeaderRegion = {
  field_key: string;
  label: string;
  value: string;
  value_original: string;
  color: string;
  confidence: number;
  region: RegionRect | null;
  bboxes: RegionRect[];
  status: "mapped" | "unmapped";
};

export type TableColumn = {
  column_key: string;
  label: string;
  label_original?: string;
  color: string;
  region: RegionRect | null;
  bboxes: RegionRect[];
};

export type TableCell = {
  column_key: string;
  value: string;
  value_original?: string;
  color: string;
  bboxes?: RegionRect[];
};

export type TableRow = {
  row_number: number;
  cells: TableCell[];
  confidence: number;
};

export type ColorRegions = {
  header_regions: HeaderRegion[];
  table_columns: TableColumn[];
  table_rows: TableRow[];
};

/* ── Document data types ───────────────────────────────────────── */

export type RawContent = {
  text?: string;
  tables?: Array<Record<string, string>>;
  metadata?: Record<string, unknown> & {
    page_dimensions?: PageDimension[];
    source_regions?: {
      fields?: BoundingBox[];
      line_items?: Array<BoundingBox & { row_number?: number }>;
    };
  };
  page_dimensions?: PageDimension[];
  source_regions?: {
    fields?: BoundingBox[];
    line_items?: Array<BoundingBox & { row_number?: number }>;
  };
  normalized_fields?: ExtractedField[];
  dynamic_fields?: ExtractedField[];
  field_schema?: Array<{
    key: string;
    label: string;
    data_type?: string;
    is_dynamic: boolean;
    source: string;
  }>;
  line_items?: LineItem[];
  confidence_score?: number;
  language?: string;
  color_regions?: ColorRegions;
  summary?: string;
  preview_image_base64?: string;
};

export type DocumentRecord = {
  id: string;
  original_filename: string;
  file_type: string;
  mime_type?: string;
  file_size_bytes?: number;
  raw_content?: RawContent;
  status: string;
  source: string;
  category: string;
  classification_confidence?: number;
  classification_reason?: string;
  error_message?: string | null;
  created_at: string;
};

export type UploadResponse = {
  document_id: string;
  filename: string;
  file_type: string;
  status: string;
  category: string;
  message: string;
};

export type PendingUpload = {
  id: string;
  file: File;
  selectedType: "purchase_order" | "invoice" | "auto";
  targetLanguage: string;
  progress: number;
  status: "queued" | "uploading" | "done" | "error";
  error?: string;
};

/** Supported output languages for document translation */
export const SUPPORTED_LANGUAGES = [
  "English",
  "Japanese",
  "Chinese (Simplified)",
  "Chinese (Traditional)",
  "Korean",
  "Spanish",
  "French",
  "German",
  "Italian",
  "Portuguese",
  "Russian",
  "Arabic",
  "Hindi",
  "Thai",
  "Vietnamese",
  "Indonesian",
  "Malay",
  "Dutch",
  "Turkish",
  "Polish",
  "Swedish",
  "Danish",
  "Norwegian",
  "Finnish",
  "Czech",
  "Hungarian",
  "Romanian",
  "Greek",
  "Hebrew",
  "Tamil",
  "Bengali",
  "Urdu",
  "Filipino",
  "Ukrainian",
] as const;
