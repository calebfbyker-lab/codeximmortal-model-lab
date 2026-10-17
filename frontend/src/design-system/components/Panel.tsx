import type { HTMLAttributes } from 'react';
import { cn } from '../lib/cn';

export type PanelProps = HTMLAttributes<HTMLDivElement> & { title?: string };

export function Panel({ title, className, children, ...rest }: PanelProps) {
  return (
    <section
      className={cn(
        'rounded-panel border border-border-default bg-panel p-4 shadow-panel',
        className,
      )}
      {...rest}
    >
      {title ? <h2 className="mb-3 text-sm font-semibold text-text-primary">{title}</h2> : null}
      {children}
    </section>
  );
}
