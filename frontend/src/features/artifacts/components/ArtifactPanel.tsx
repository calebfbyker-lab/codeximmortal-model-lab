import { apiBase } from '@/api/client';
import { Panel } from '@/design-system';

const FILES = ['report.pdf', 'summary.csv', 'summary.json', 'manifest.json'] as const;

export function ArtifactPanel({ artifactId }: { artifactId: string | null }) {
  return (
    <Panel title="Artifacts">
      {artifactId === null ? (
        <p className="text-sm text-text-secondary">
          Verified artifacts appear here after a task completes.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {FILES.map((name) => (
            <li key={name} className="flex items-center justify-between gap-2">
              <span className="text-sm text-text-primary">{name}</span>
              <a
                className="text-sm text-accent-primary hover:underline"
                href={`${apiBase()}/artifacts/${artifactId}/download?name=${name}`}
                download
              >
                Download
              </a>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
