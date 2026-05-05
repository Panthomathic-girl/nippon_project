import { useState } from "react";
import type { DocumentRecord } from "../types";

type DocumentViewerProps = {
  document: DocumentRecord;
  previewUrl: string;
};

/* ── Main viewer ───────────────────────────────────────────────── */
export function DocumentViewer({ document, previewUrl }: DocumentViewerProps) {
  const [isLoaded, setIsLoaded] = useState(false);

  return (
    <div className="overflow-auto rounded-[24px] bg-white p-4">
      <div className="relative mx-auto w-fit">
        {/* Document preview image */}
        <img
          src={previewUrl}
          alt={document.original_filename}
          className="max-w-full rounded-2xl transition-opacity duration-300"
          style={{ opacity: isLoaded ? 1 : 0 }}
          onLoad={() => setIsLoaded(true)}
        />
      </div>
    </div>
  );
}
