interface StatusBadgeProps {
  status: 'loading' | 'online' | 'offline';
}

const LABELS: Record<StatusBadgeProps['status'], string> = {
  loading: 'Checking API…',
  online: 'API Connected',
  offline: 'API Offline',
};

export function StatusBadge({ status }: StatusBadgeProps) {
  return (
    <span className={`status-badge status-badge--${status}`} role="status" aria-live="polite">
      <span className="status-dot" aria-hidden="true" />
      {LABELS[status]}
    </span>
  );
}
