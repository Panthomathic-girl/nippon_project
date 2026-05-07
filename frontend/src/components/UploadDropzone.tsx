import { Camera, UploadCloud } from "lucide-react";
import { useRef } from "react";

type UploadDropzoneProps = {
  onFilesSelected: (files: File[]) => void;
};

export function UploadDropzone({ onFilesSelected }: UploadDropzoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);

  const handleFiles = (files: FileList | null) => {
    if (!files?.length) return;
    onFilesSelected(Array.from(files));
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_180px]">
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          handleFiles(event.dataTransfer.files);
        }}
        className="group glass-card rounded-3xl p-6 text-left transition-all duration-300 hover:shadow-glow"
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          className="hidden"
          onChange={(event) => handleFiles(event.target.files)}
        />
        <div className="flex min-h-[200px] flex-col items-center justify-center rounded-2xl border border-dashed border-white/[0.08] bg-white/[0.02] px-6 text-center transition-all duration-300 group-hover:border-accent/30 group-hover:bg-accent/[0.03]">
          <div className="mb-5 rounded-2xl bg-accent/10 p-4 transition-all duration-300 group-hover:bg-accent/15 group-hover:shadow-glow">
            <UploadCloud className="h-10 w-10 text-accent/70 transition-colors group-hover:text-accent" />
          </div>
          <h3 className="text-xl font-semibold text-ink">Drag & drop your documents here</h3>
          <p className="mt-2 text-sm text-mist/70">or click to browse files</p>
          <p className="mt-5 text-xs font-medium text-mist/40">
            PDF, Images, Word, Excel, CSV, XML, EDI up to 50MB
          </p>
        </div>
      </button>

      <button
        type="button"
        className="group glass-card flex min-h-[200px] flex-col items-center justify-center rounded-3xl p-6 text-center transition-all duration-300 hover:shadow-glow"
      >
        <div className="mb-4 rounded-2xl bg-white/[0.04] p-5 transition-all duration-300 group-hover:bg-accent/10">
          <Camera className="h-8 w-8 text-mist/50 transition-colors group-hover:text-accent/70" />
        </div>
        <div className="text-base font-semibold text-ink">Use Camera</div>
        <div className="mt-2 text-xs text-mist/50">Scan document</div>
      </button>
    </div>
  );
}
