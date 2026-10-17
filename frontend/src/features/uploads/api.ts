import { useMutation } from '@tanstack/react-query';
import { apiBase } from '@/api/client';

export interface UploadResult {
  input_id: string;
}

export function useUploadCsv() {
  return useMutation({
    mutationFn: async (file: File): Promise<UploadResult> => {
      const form = new FormData();
      form.append('file', file);
      const response = await fetch(`${apiBase()}/uploads`, {
        method: 'POST',
        body: form,
        credentials: 'same-origin',
      });
      if (!response.ok) {
        const detail = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(detail?.detail ?? `Upload failed (${response.status})`);
      }
      return (await response.json()) as UploadResult;
    },
  });
}
