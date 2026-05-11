import type { DocumentRecord, UploadResponse } from "../types";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

/**
 * Create a fetch request with a timeout.
 * If the server doesn't respond within the given time, the request is cancelled
 * and a clear error is thrown instead of hanging forever.
 */
function fetchWithTimeout(url: string, options: RequestInit = {}, timeoutMs: number = 15000): Promise<Response> {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  return fetch(url, {
    ...options,
    signal: controller.signal,
  })
    .catch((err) => {
      if (err.name === "AbortError") {
        throw new Error("Request timed out. The server may be busy — please try again.");
      }
      throw err;
    })
    .finally(() => clearTimeout(timeoutId));
}

export const api = {
  async listDocuments(): Promise<DocumentRecord[]> {
    const response = await fetchWithTimeout(`${API_BASE_URL}/documents/`);
    if (!response.ok) throw new Error("Failed to fetch documents");
    return response.json();
  },

  async getDocument(id: string): Promise<DocumentRecord> {
    const response = await fetchWithTimeout(`${API_BASE_URL}/documents/${id}`);
    if (!response.ok) throw new Error("Failed to fetch document details");
    return response.json();
  },

  async uploadDocument(file: File, targetLanguage: string = "English"): Promise<UploadResponse> {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("target_language", targetLanguage || "English");

    // Upload + AI processing can take longer, so use 120s timeout
    const response = await fetchWithTimeout(`${API_BASE_URL}/documents/upload`, {
      method: "POST",
      body: formData,
    }, 120000);

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Upload failed");
    }
    return response.json();
  },

  async deleteDocument(id: string): Promise<void> {
    const response = await fetchWithTimeout(`${API_BASE_URL}/documents/${id}`, {
      method: "DELETE",
    });
    if (!response.ok) throw new Error("Failed to delete document");
  },

  async processDocument(id: string, targetLanguage: string = "English"): Promise<UploadResponse> {
    const formData = new FormData();
    formData.append("target_language", targetLanguage);

    // Processing can take longer, so use 120s timeout
    const response = await fetchWithTimeout(`${API_BASE_URL}/documents/${id}/process`, {
      method: "POST",
      body: formData,
    }, 120000);

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Processing failed");
    }
    return response.json();
  },

  getDocumentPreviewUrl(id: string): string {
    return `${API_BASE_URL}/documents/${id}/preview`;
  },
};
