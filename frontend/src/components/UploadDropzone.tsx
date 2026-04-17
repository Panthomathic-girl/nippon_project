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
        className="group rounded-[28px] border border-[#24334A] bg-[#182233]/85 p-8 text-left shadow-panel transition hover:border-[#355178]"
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          className="hidden"
          onChange={(event) => handleFiles(event.target.files)}
        />
        <div className="flex min-h-[220px] flex-col items-center justify-center rounded-[24px] border border-dashed border-[#2D3D59] bg-[#1B2638]/80 px-6 text-center transition group-hover:border-[#416798]">
          <UploadCloud className="mb-6 h-14 w-14 text-[#4D5F83]" />
          <h3 className="text-3xl font-semibold text-ink">Drag & drop your documents here</h3>
          <p className="mt-3 text-lg text-mist">or click to browse files</p>
          <p className="mt-6 text-sm text-[#657998]">
            PDF, Images, Word, Excel, CSV, XML, EDI up to 50MB
          </p>
        </div>
      </button>

      <button
        type="button"
        className="flex min-h-[220px] flex-col items-center justify-center rounded-[28px] border border-[#24334A] bg-[#182233]/85 p-6 text-center shadow-panel transition hover:border-[#355178]"
      >
        <div className="mb-4 rounded-full bg-[#26354F] p-5">
          <Camera className="h-9 w-9 text-[#8BA5CC]" />
        </div>
        <div className="text-xl font-semibold text-ink">Use Camera</div>
        <div className="mt-3 text-sm text-mist">Scan document</div>
      </button>
    </div>
  );
}
