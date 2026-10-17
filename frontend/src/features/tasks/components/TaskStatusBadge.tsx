import { Badge, type BadgeTone } from '@/design-system';

const TONES: Record<string, BadgeTone> = {
  queued: 'neutral',
  running: 'info',
  cancelling: 'warning',
  completed: 'success',
  failed: 'error',
  cancelled: 'neutral',
};

export function TaskStatusBadge({ state }: { state: string }) {
  return <Badge tone={TONES[state] ?? 'neutral'}>{state}</Badge>;
}
