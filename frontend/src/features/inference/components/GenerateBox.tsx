import { useState } from 'react';
import { Button, Panel } from '@/design-system';
import { useGenerate } from '../api';

export function GenerateBox() {
  const [prompt, setPrompt] = useState('def ');
  const generate = useGenerate();

  return (
    <Panel title="Generate (SAM checkpoint)">
      <label className="sr-only" htmlFor="sam-prompt">
        Prompt
      </label>
      <textarea
        id="sam-prompt"
        rows={3}
        className="w-full rounded-control border border-border-default bg-panel-muted p-2 font-mono text-sm text-text-primary"
        value={prompt}
        onChange={(event) => setPrompt(event.target.value)}
      />
      <div className="mt-2 flex items-center gap-2">
        <Button
          variant="primary"
          loading={generate.isPending}
          disabled={!prompt.trim()}
          onClick={() => generate.mutate({ prompt, max_new_tokens: 32 })}
        >
          Generate
        </Button>
        {generate.data ? (
          <span className="text-xs text-text-secondary">model: {generate.data.model}</span>
        ) : null}
      </div>
      {generate.data ? (
        <pre className="mt-2 max-h-40 overflow-auto rounded-control bg-panel-muted p-2 font-mono text-xs text-text-primary">
          {generate.data.text}
        </pre>
      ) : null}
      {generate.isError ? (
        <p className="mt-2 text-xs text-status-error">{String(generate.error)}</p>
      ) : null}
    </Panel>
  );
}
