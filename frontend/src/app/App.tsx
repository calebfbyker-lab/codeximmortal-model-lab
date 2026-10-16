import { Button } from '@/design-system';
import { Providers } from './providers';

export function App() {
  return (
    <Providers>
      <main className="min-h-screen bg-canvas p-8 text-text-primary">
        <h1 className="text-xl font-semibold">SAM</h1>
        <p className="mt-1 text-sm text-text-secondary">
          Frontend scaffold only — no backend connection or generated API client yet.
        </p>
        <div className="mt-4 flex gap-2">
          <Button variant="primary">Primary</Button>
          <Button variant="secondary">Secondary</Button>
        </div>
      </main>
    </Providers>
  );
}
