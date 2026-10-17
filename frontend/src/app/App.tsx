import { useState } from 'react';
import { ArtifactPanel } from '@/features/artifacts';
import { GenerateBox } from '@/features/inference';
import { TaskTimeline, useSubmitTask, useTask } from '@/features/tasks';
import { UploadDropzone } from '@/features/uploads';
import { ApiUrlBar, StatusHeader } from '@/features/system';
import { Providers } from './providers';

function Dashboard() {
  const [taskId, setTaskId] = useState<string | null>(null);
  const submit = useSubmitTask();
  const task = useTask(taskId);

  function handleUploaded(inputId: string) {
    submit.mutate(
      { operation: 'csv_report', input_id: inputId, idempotency_key: crypto.randomUUID() },
      { onSuccess: (created) => setTaskId(created.task_id) },
    );
  }

  return (
    <main className="min-h-screen bg-canvas p-6">
      <div className="mx-auto flex max-w-6xl flex-col gap-4">
        <StatusHeader />
        <ApiUrlBar />
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="flex flex-col gap-4">
            <UploadDropzone onUploaded={handleUploaded} />
            <GenerateBox />
          </div>
          <TaskTimeline taskId={taskId} />
          <ArtifactPanel artifactId={task.data?.result?.candidate?.artifact_id ?? null} />
        </div>
      </div>
    </main>
  );
}

export function App() {
  return (
    <Providers>
      <Dashboard />
    </Providers>
  );
}
