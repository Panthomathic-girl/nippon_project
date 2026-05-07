import { CheckCircle2, FileUp, LoaderCircle, ShieldCheck, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState, useCallback } from "react";
import { api } from "./lib/api";
import { formatCategory } from "./lib/utils";
import type { DocumentRecord, PendingUpload } from "./types";
import { DocumentRow, PendingDocumentRow } from "./components/DocumentRow";
import { ResultsDrawer } from "./components/ResultsDrawer";
import { UploadDropzone } from "./components/UploadDropzone";
import { Sidebar } from "./components/Sidebar";

function uid() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
}

export default function App() {
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [pendingUploads, setPendingUploads] = useState<PendingUpload[]>([]);
  const [activeDocument, setActiveDocument] = useState<DocumentRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [toast, setToast] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [processingDocId, setProcessingDocId] = useState<string | null>(null);
  const [processingProgress, setProcessingProgress] = useState(0);

  const toggleSidebar = useCallback(() => setSidebarOpen((prev) => !prev), []);

  const refreshDocuments = async (focusId?: string) => {
    setRefreshing(true);
    try {
      const docs = await api.listDocuments();
      setDocuments(docs);
      if (focusId) {
        const doc = docs.find((entry) => entry.id === focusId);
        if (doc) setActiveDocument(doc);
      }
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Failed to refresh documents");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    void refreshDocuments();
  }, []);

  // Auto-refresh to pick up new email uploads
  useEffect(() => {
    const interval = window.setInterval(() => {
      if (!processingDocId) {
        void refreshDocuments();
      }
    }, 30000); // Refresh every 30 seconds
    return () => window.clearInterval(interval);
  }, [processingDocId]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 2400);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const stats = useMemo(() => {
    const done = documents.filter((document) => document.status === "parsed").length;
    const uploaded = documents.filter((document) => document.status === "uploaded").length;
    const pending = pendingUploads.filter((item) => item.status !== "done").length + uploaded;
    return { done, pending };
  }, [documents, pendingUploads]);

  const handleFilesSelected = (files: File[]) => {
    const next = files.map<PendingUpload>((file) => ({
      id: uid(),
      file,
      selectedType: "auto",
      targetLanguage: "English",
      progress: 0,
      status: "queued",
    }));
    setPendingUploads((current) => [...next, ...current]);
    setToast(`${files.length} file(s) uploaded — select document type and click Process`);
  };

  const handleTypeChange = (id: string, value: PendingUpload["selectedType"]) => {
    setPendingUploads((current) =>
      current.map((item) => (item.id === id ? { ...item, selectedType: value } : item)),
    );
  };

  const handleLanguageChange = (id: string, value: string) => {
    setPendingUploads((current) =>
      current.map((item) => (item.id === id ? { ...item, targetLanguage: value } : item)),
    );
  };

  const handleProcess = async (id: string) => {
    const pending = pendingUploads.find((item) => item.id === id);
    if (!pending) return;

    setPendingUploads((current) =>
      current.map((item) => (item.id === id ? { ...item, status: "uploading", progress: 8 } : item)),
    );

    let value = 8;
    const timer = window.setInterval(() => {
      value = Math.min(value + Math.random() * 14, 94);
      setPendingUploads((current) =>
        current.map((item) => (item.id === id ? { ...item, progress: value } : item)),
      );
    }, 380);

    try {
      const result = await api.uploadDocument(pending.file, pending.targetLanguage);
      window.clearInterval(timer);
      setPendingUploads((current) =>
        current.map((item) =>
          item.id === id ? { ...item, progress: 100, status: "done" } : item,
        ),
      );
      await refreshDocuments(result.document_id);
      setPendingUploads((current) => current.filter((item) => item.id !== id));
      setToast(`Processed as ${formatCategory(result.category)}`);
    } catch (error) {
      window.clearInterval(timer);
      setPendingUploads((current) =>
        current.map((item) =>
          item.id === id
            ? {
                ...item,
                status: "error",
                error: error instanceof Error ? error.message : "Upload failed",
              }
            : item,
        ),
      );
    }
  };

  /** Process an already-uploaded document (e.g., from email) */
  const handleProcessUploaded = async (document: DocumentRecord, targetLanguage: string) => {
    setProcessingDocId(document.id);
    setProcessingProgress(8);

    let value = 8;
    const timer = window.setInterval(() => {
      value = Math.min(value + Math.random() * 14, 94);
      setProcessingProgress(value);
    }, 380);

    try {
      const result = await api.processDocument(document.id, targetLanguage);
      window.clearInterval(timer);
      setProcessingProgress(100);
      await refreshDocuments(result.document_id);
      setToast(`Processed as ${formatCategory(result.category)}`);
    } catch (error) {
      window.clearInterval(timer);
      setToast(error instanceof Error ? error.message : "Processing failed");
    } finally {
      setProcessingDocId(null);
      setProcessingProgress(0);
    }
  };

  const handleRemovePending = (id: string) => {
    setPendingUploads((current) => current.filter((item) => item.id !== id));
  };

  const handleDeleteDocument = async (document: DocumentRecord) => {
    try {
      await api.deleteDocument(document.id);
      setDocuments((current) => current.filter((item) => item.id !== document.id));
      if (activeDocument?.id === document.id) setActiveDocument(null);
      setToast("Document removed");
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Delete failed");
    }
  };

  const openDocument = async (document: DocumentRecord) => {
    try {
      const fullDocument = await api.getDocument(document.id);
      setActiveDocument(fullDocument);
    } catch (error) {
      setToast(error instanceof Error ? error.message : "Failed to load details");
    }
  };

  return (
    <div className="flex min-h-screen">
      {/* Sidebar */}
      <Sidebar isOpen={sidebarOpen} onToggle={toggleSidebar} />

      {/* Main content — shifts right when sidebar is open */}
      <div
        className="flex-1 min-w-0 px-6 py-6 pl-14 lg:px-10 transition-all duration-300 ease-in-out"
        style={{ marginLeft: sidebarOpen ? 260 : 0 }}
      >
        <div className="mx-auto max-w-[1440px]">
          {/* ── Header ────────────────────────────────────────── */}
          <header className="mb-8 flex flex-col gap-4 glass rounded-2xl px-6 py-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-center gap-3">
              <div className="rounded-xl bg-accent/10 p-2.5">
                <FileUp className="h-5 w-5 text-accent" />
              </div>
              <div>
                <div className="text-xl font-bold text-ink tracking-tight">AI Document Processing</div>
                <div className="text-[11px] font-medium text-mist/40">Powered by NexFlow AI Engine</div>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="inline-flex items-center gap-2 rounded-xl bg-mint/10 px-3.5 py-2 text-xs font-semibold text-mint">
                <ShieldCheck className="h-3.5 w-3.5" />
                All Systems Operational
              </div>
              <button className="rounded-xl border border-white/[0.06] bg-white/[0.03] px-4 py-2.5 text-sm font-medium text-ink transition-all hover:bg-white/[0.06]">
                Export Report
              </button>
              <button className="rounded-xl bg-gradient-to-r from-accent to-mint px-5 py-2.5 text-sm font-semibold text-white shadow-glow transition-all hover:brightness-110">
                Process Document
              </button>
            </div>
          </header>

          {/* ── Main Section ─────────────────────────────────── */}
          <section className="glass rounded-3xl p-8">
            <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
              <div>
                <h1 className="text-2xl font-bold text-ink tracking-tight">Document Processing</h1>
                <p className="mt-1.5 text-sm text-mist/60">
                  Upload documents, use camera capture, or drag & drop. Documents are auto-translated to your preferred language.
                </p>
              </div>
              <div className="flex items-center gap-2.5 text-xs">
                <span className="rounded-lg bg-amber/10 px-3 py-1.5 font-semibold text-amber">
                  {stats.pending} pending
                </span>
                <span className="rounded-lg bg-mint/10 px-3 py-1.5 font-semibold text-mint">
                  {stats.done} done
                </span>
              </div>
            </div>

            <UploadDropzone onFilesSelected={handleFilesSelected} />

            <div className="mt-6 space-y-3">
              {pendingUploads.map((item) => (
                <PendingDocumentRow
                  key={item.id}
                  item={item}
                  onTypeChange={handleTypeChange}
                  onLanguageChange={handleLanguageChange}
                  onProcess={handleProcess}
                  onRemove={handleRemovePending}
                />
              ))}

              {loading ? (
                <div className="flex items-center gap-3 glass-card rounded-2xl p-6 text-mist/60">
                  <LoaderCircle className="h-4 w-4 animate-spin" />
                  <span className="text-sm font-medium">Loading uploaded documents…</span>
                </div>
              ) : (
                documents
                  .filter((doc) => {
                    // Hide documents with status "parsing" if a pending upload for the same file is active
                    if (doc.status === "parsing") {
                      const hasActivePending = pendingUploads.some(
                        (p) => p.status === "uploading" && p.file.name === doc.original_filename
                      );
                      if (hasActivePending) return false;
                    }
                    return true;
                  })
                  .map((document) => (
                  <DocumentRow
                    key={document.id}
                    document={document}
                    highlighted={activeDocument?.id === document.id}
                    onView={openDocument}
                    onDelete={handleDeleteDocument}
                    onProcess={handleProcessUploaded}
                    processingId={processingDocId}
                    processingProgress={processingProgress}
                  />
                ))
              )}
            </div>
          </section>

          {/* ── Refreshing indicator ─────────────────────────── */}
          {refreshing ? (
            <div className="pointer-events-none fixed bottom-6 left-1/2 -translate-x-1/2 glass rounded-xl px-4 py-2 text-xs font-medium text-mist/50">
              Refreshing document list…
            </div>
          ) : null}

          {/* ── Toast ────────────────────────────────────────── */}
          {toast ? (
            <div className="fixed bottom-6 right-6 animate-slide-up glass rounded-xl px-4 py-3 text-sm font-medium text-ink shadow-panel">
              <div className="flex items-center gap-2.5">
                <CheckCircle2 className="h-4 w-4 text-mint" />
                <span>{toast}</span>
              </div>
            </div>
          ) : null}

          {/* ── Status badge ─────────────────────────────────── */}
          <div className="fixed bottom-20 right-6 hidden glass rounded-xl px-4 py-3 text-sm font-medium text-ink lg:block">
            <div className="flex items-center gap-2.5">
              <Sparkles className="h-3.5 w-3.5 text-mint" />
              <span className="text-xs text-mist/50">{pendingUploads.length ? `${pendingUploads.length} file(s) uploaded — select document type and click Process` : "Ready for document intake"}</span>
            </div>
          </div>

          <ResultsDrawer
            document={activeDocument}
            onClose={() => setActiveDocument(null)}
            onRefresh={refreshDocuments}
          />
        </div>
      </div>
    </div>
  );
}
