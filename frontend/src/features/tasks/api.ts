import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { samFetch } from '@/api/client';

export interface TaskView {
  task_id: string;
  state: string;
  attempt: number;
  created_at: number;
  updated_at: number;
  result: {
    candidate?: { artifact_id?: string; input_id?: string };
    verification?: { passed?: boolean };
  } | null;
  error: { code?: string } | null;
}

export interface SubmitTaskBody {
  operation: string;
  input_id: string;
  idempotency_key: string;
}

const TERMINAL = new Set(['completed', 'failed', 'cancelled']);

export function isTerminal(state: string | undefined): boolean {
  return state !== undefined && TERMINAL.has(state);
}

export function useTask(taskId: string | null) {
  return useQuery({
    queryKey: ['task', taskId],
    queryFn: () => samFetch<TaskView>({ url: `/tasks/${taskId}`, method: 'GET' }),
    enabled: taskId !== null,
    refetchInterval: 1000,
  });
}

export function useSubmitTask() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: SubmitTaskBody) =>
      samFetch<TaskView>({ url: '/tasks', method: 'POST', data: body }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['task'] });
    },
  });
}

export function useCancelTask() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (taskId: string) =>
      samFetch<TaskView>({ url: `/tasks/${taskId}/cancel`, method: 'POST' }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['task'] });
    },
  });
}
