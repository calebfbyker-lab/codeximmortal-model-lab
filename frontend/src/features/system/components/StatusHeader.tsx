import { Badge, Panel, Spinner } from '@/design-system';
import { useCapabilities, useHealth } from '../api';

export function StatusHeader() {
  const health = useHealth();
  const capabilities = useCapabilities();

  return (
    <Panel className="flex flex-wrap items-center gap-2">
      <h1 className="mr-2 text-base font-semibold text-text-primary">SAM Control Plane</h1>
      {health.isPending ? <Spinner className="text-text-secondary" /> : null}
      {health.data ? (
        <>
          <Badge tone={health.data.status === 'ok' ? 'success' : 'error'}>{health.data.status}</Badge>
          <Badge>v{health.data.version}</Badge>
          <Badge tone="info">network: {health.data.network_mode}</Badge>
        </>
      ) : null}
      {health.isError ? <Badge tone="error">backend unreachable</Badge> : null}
      {capabilities.data ? (
        <Badge tone={capabilities.data.inference.available ? 'success' : 'warning'}>
          inference: {capabilities.data.inference.available ? 'configured' : 'unconfigured'}
        </Badge>
      ) : null}
      {capabilities.data?.operations.map((operation) => (
        <Badge key={operation.name} tone="info">
          {operation.name}
        </Badge>
      ))}
    </Panel>
  );
}
