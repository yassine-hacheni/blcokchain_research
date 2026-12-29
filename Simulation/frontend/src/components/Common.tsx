import type { ReactNode } from 'react';
import type { ValidationIssue } from '../types';

export function Badge({
  children,
  className = 'badge-slate',
  title,
  testId,
}: {
  children: ReactNode;
  className?: string;
  title?: string;
  testId?: string;
}) {
  return (
    <span className={`badge ${className}`} title={title} data-testid={testId}>
      {children}
    </span>
  );
}

export function ErrorBox({
  children,
  onDismiss,
}: {
  children: ReactNode;
  onDismiss?: () => void;
}) {
  if (!children) return null;
  return (
    <div className="alert alert-error" role="alert">
      <div className="alert-body">{children}</div>
      {onDismiss && (
        <button type="button" className="alert-close" onClick={onDismiss} aria-label="Dismiss">
          ×
        </button>
      )}
    </div>
  );
}

export function InfoBox({ children }: { children: ReactNode }) {
  return <div className="alert alert-info">{children}</div>;
}

export function NoticeBox({
  children,
  onDismiss,
}: {
  children: ReactNode;
  onDismiss?: () => void;
}) {
  if (!children) return null;
  return (
    <div className="alert alert-success" role="status">
      <div className="alert-body">{children}</div>
      {onDismiss && (
        <button type="button" className="alert-close" onClick={onDismiss} aria-label="Dismiss">
          ×
        </button>
      )}
    </div>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="empty-state">{children}</div>;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="spinner-wrap">
      <span className="spinner" aria-hidden="true" />
      {label && <span>{label}</span>}
    </span>
  );
}

export function KpiCard({
  label,
  value,
  sub,
  tone,
  title,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: 'green' | 'red' | 'blue' | 'amber' | 'purple' | 'slate' | 'teal';
  title?: string;
}) {
  return (
    <div className={`kpi-card kpi-${tone || 'slate'}`} title={title}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {sub !== undefined && <div className="kpi-sub">{sub}</div>}
    </div>
  );
}

export function Card({
  title,
  subtitle,
  actions,
  children,
  className = '',
  bodyClassName = '',
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-head">
          <div className="card-head-text">
            {title && <h3 className="card-title">{title}</h3>}
            {subtitle && <div className="card-subtitle">{subtitle}</div>}
          </div>
          {actions && <div className="card-actions">{actions}</div>}
        </header>
      )}
      <div className={`card-body ${bodyClassName}`}>{children}</div>
    </section>
  );
}

export function describeIssue(issue: ValidationIssue): string {
  if (!issue || typeof issue !== 'object') return String(issue);
  const loc = Array.isArray(issue.loc)
    ? issue.loc.filter((p) => p !== '__root__' && p !== 'body' && p !== 'config').join('.')
    : '';
  const msg = typeof issue.msg === 'string' ? issue.msg : JSON.stringify(issue);
  return loc ? `${loc}: ${msg}` : msg;
}

export function ValidationErrors({ issues }: { issues: ValidationIssue[] }) {
  if (!issues.length) return null;
  return (
    <div className="validation-errors" role="alert">
      <strong>Configuration rejected by backend validation:</strong>
      <ul>
        {issues.slice(0, 12).map((issue, i) => (
          <li key={i}>{describeIssue(issue)}</li>
        ))}
        {issues.length > 12 && <li>… and {issues.length - 12} more</li>}
      </ul>
    </div>
  );
}
