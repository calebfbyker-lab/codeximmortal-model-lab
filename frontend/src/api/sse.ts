import { apiBase } from '@/api/client';

export interface TaskEvent {
  sequence: number;
  kind: string;
  payload: Record<string, unknown>;
  created_at: number;
}

/**
 * Subscribes to a task's SSE stream. EventSource reconnects automatically and
 * resends Last-Event-ID, matching the backend's durable event log.
 */
export function subscribeTaskEvents(
  taskId: string,
  onEvent: (event: TaskEvent) => void,
  onDone: () => void,
): () => void {
  const source = new EventSource(`${apiBase()}/tasks/${taskId}/events`);
  source.addEventListener('task.event', (message) => {
    onEvent(JSON.parse((message as MessageEvent<string>).data) as TaskEvent);
  });
  source.addEventListener('task.done', () => {
    onDone();
    source.close();
  });
  return () => source.close();
}
