import { useRef, useState } from 'react';
import { Button, Panel } from '@/design-system';
import { useUploadCsv } from '../api';

export function UploadDropzone({ onUploaded }: { onUploaded: (inputId: string) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const upload = useUploadCsv();
  const [fileName, setFileName] = useState<string | null>(null);

  function handle(file: File | undefined) {
    if (!file) return;
    setFileName(file.name);
    upload.mutate(file, { onSuccess: (result) => onUploaded(result.input_id) });
  }

  return (
    <Panel title="Upload CSV">
      <div
        className="flex flex-col items-center justify-center gap-2 rounded-control border border-dashed border-border-strong p-6"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          handle(event.dataTransfer.files[0]);
        }}
      >
        <p className="text-sm text-text-secondary">Drag a category,amount CSV here</p>
        <input
          ref={input}
          type="file"
          accept=".csv,text/csv"
          className="hidden"
          onChange={(event) => handle(event.target.files?.[0])}
        />
        <Button variant="secondary" loading={upload.isPending} onClick={() => input.current?.click()}>
          Choose file
        </Button>
        {fileName ? <p className="text-xs text-text-secondary">{fileName}</p> : null}
        {upload.isError ? (
          <p className="text-xs text-status-error">{String(upload.error)}</p>
        ) : null}
      </div>
    </Panel>
  );
}
