import { useMutation } from '@tanstack/react-query';
import { samFetch } from '@/api/client';

export interface GenerateResult {
  text: string;
  model: string;
}

export function useGenerate() {
  return useMutation({
    mutationFn: (body: { prompt: string; max_new_tokens: number }) =>
      samFetch<GenerateResult>({ url: '/inference/generate', method: 'POST', data: body }),
  });
}
