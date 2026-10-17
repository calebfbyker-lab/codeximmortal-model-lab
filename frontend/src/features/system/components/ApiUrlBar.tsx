import { useState } from 'react';
import { apiBase, resetApiBase, setApiBase } from '@/api/client';
import { Button, Panel } from '@/design-system';

export function ApiUrlBar() {
  const [value, setValue] = useState(apiBase());

  return (
    <Panel title="Backend">
      <div className="flex gap-2">
        <input
          aria-label="Backend base URL"
          className="w-full rounded-control border border-border-default bg-panel-muted p-2 font-mono text-xs text-text-primary"
          value={value}
          onChange={(event) => setValue(event.target.value)}
        />
        <Button variant="secondary" onClick={() => setApiBase(value)}>
          Save
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            resetApiBase();
            setValue(apiBase());
          }}
        >
          Reset
        </Button>
      </div>
      <p className="mt-2 text-xs text-text-secondary">
        The API runs on your machine (default http://127.0.0.1:8765/api/v1); GitHub Pages
        hosts this UI only. Set the base URL of the machine running SAM.
      </p>
    </Panel>
  );
}
