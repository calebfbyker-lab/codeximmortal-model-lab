import { useEffect, useState } from 'react';
import { subscribeTaskEvents, type TaskEvent } from '@/api/sse';
import { Button, Panel } from '@/design-system';
import { formatTime } from '@/shared/format';
import { useCancelTask, useTask } from '../api';
import { TaskStatusBadge } from './TaskStatusBadge';

export function TaskTimeline({ taskId }: { taskId: string | null }) {
  const task = useTask(taskId);
  const cancel = useCancelTask();
  const [events, setEvents] = useState<TaskEvent[]>([]);

  useEffect(() => {
    setEvents([]);
    if (taskId === null) return undefined;
    return subscribeTaskEvents(
      taskId,
      (event) => setEvents((current) => [...current, event]),
      () => {
        /* task.done: final state arrives through polling */
      },
    );
  }, [taskId]);

  if (taskId === null) {
    return (
      <Panel title="Task">
        <p className="text-sm text-text-secondary">Upload a CSV to start a task.</p>
      </Panel>
    );
  }

  const state = task.data?.state;

  return (
    <Panel title="Task" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {state ? <TaskStatusBadge state={state} /> : null}
          <span className="font-mono text-xs text-text-secondary">{taskId.slice(0, 8)}</span>
        </div>
        {state && !['completed', 'failed', 'cancelled'].includes(state) ? (
          <Button size="sm" variant="danger" onClick={() => cancel.mutate(taskId)}>
            Cancel
          </Button>
        ) : null}
      </div>
      {task.data?.error ? (
        <p className="text-xs text-status-error">error: {task.data.error.code}</p>
      ) : null}
      {task.data?.result?.verification?.passed === false ? (
        <p className="text-xs text-status-warning">verification failed</p>
      ) : null}
      <ol className="flex flex-col gap-1">
        {events.map((event) => (
          <li key={event.sequence} className="flex items-baseline gap-2 text-xs">
            <span className="text-text-secondary">{formatTime(event.created_at)}</span>
            <span className="font-mono text-text-primary">{event.kind}</span>
          </li>
        ))}
      </ol>
      {events.length === 0 ? (
        <p className="text-xs text-text-secondary">Waiting for events…</p>
      ) : null}
    </Panel>
  );
}
