import { createRoot, type Root } from 'react-dom/client';
import { flushSync } from 'react-dom';
import { RunReview } from './study/RunReview';
import { Overview, type OverviewProps } from './study/Overview';
import type { RunReviewProps, RunSelection, RunStatus } from './study/types';
import '@blueprintjs/core/lib/css/blueprint.css';
import './ui/theme.css';

type MountOptions = Omit<RunReviewProps, keyof RunStatus | 'onChange'> & { onChange?: (value: RunSelection) => void };
interface Handle { update: (value?: Partial<RunStatus>) => void; dispose: () => void }
const mounts = new WeakMap<HTMLElement, Handle>();

export function mountOverview(host: HTMLElement, props: OverviewProps): Handle {
  mounts.get(host)?.dispose();
  const root = createRoot(host);
  let disposed = false;
  const handle: Handle = {
    update(status = {}) {
      if (disposed) return;
      if (status.active !== undefined) props.busy = status.active;
      flushSync(() => root.render(<Overview {...props} />));
    },
    dispose() {
      if (disposed) return;
      disposed = true; root.unmount(); mounts.delete(host);
    },
  };
  mounts.set(host, handle); handle.update();
  return handle;
}

/** Temporary adapter: one React root owns its subtree; the existing controller owns jobs. */
export function mount(host: HTMLElement, options: MountOptions): Handle {
  mounts.get(host)?.dispose();
  const root: Root = createRoot(host);
  let status: RunStatus = { active: false, submitting: false };
  let disposed = false;
  const render = () => {
    if (disposed) return;
    flushSync(() => root.render(<RunReview {...options} {...status} onChange={selection => {
      Object.assign(options.selection, selection);
      render();
      options.onChange?.(selection);
    }} />));
  };
  const handle: Handle = {
    update(value = {}) { status = { ...status, ...value }; render(); },
    dispose() {
      if (disposed) return;
      disposed = true;
      root.unmount();
      mounts.delete(host);
    },
  };
  mounts.set(host, handle);
  render();
  return handle;
}
