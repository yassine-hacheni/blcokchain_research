import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import {
  Badge,
  Card,
  EmptyState,
  ErrorBox,
  InfoBox,
  KpiCard,
  NoticeBox,
  Spinner,
  ValidationErrors,
  describeIssue,
} from './Common';

describe('Badge', () => {
  it('renders children with the given tone class', () => {
    render(
      <Badge className="badge-green" testId="my-badge">
        done
      </Badge>,
    );
    const badge = screen.getByTestId('my-badge');
    expect(badge).toHaveTextContent('done');
    expect(badge.className).toContain('badge');
    expect(badge.className).toContain('badge-green');
  });
});

describe('Card', () => {
  it('renders title, subtitle, actions and body', () => {
    render(
      <Card title="Title" subtitle="Sub" actions={<button type="button">Act</button>}>
        body
      </Card>,
    );
    expect(screen.getByRole('heading', { name: 'Title' })).toBeInTheDocument();
    expect(screen.getByText('Sub')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Act' })).toBeInTheDocument();
    expect(screen.getByText('body')).toBeInTheDocument();
  });

  it('omits the header when no title or actions', () => {
    render(<Card>body</Card>);
    expect(screen.queryByRole('heading')).toBeNull();
  });
});

describe('alerts', () => {
  it('ErrorBox shows a dismissible alert', () => {
    const onDismiss = vi.fn();
    render(
      <ErrorBox onDismiss={onDismiss}>Something broke</ErrorBox>,
    );
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Something broke');
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('ErrorBox renders nothing without content', () => {
    const { container } = render(<ErrorBox>{null}</ErrorBox>);
    expect(container.innerHTML).toBe('');
  });

  it('InfoBox and NoticeBox render their content', () => {
    render(
      <>
        <InfoBox>info</InfoBox>
        <NoticeBox>ok</NoticeBox>
      </>,
    );
    expect(screen.getByText('info')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('ok');
  });

  it('EmptyState renders its children', () => {
    render(<EmptyState>nothing yet</EmptyState>);
    expect(screen.getByText('nothing yet')).toBeInTheDocument();
  });
});

describe('Spinner', () => {
  it('renders an optional label', () => {
    render(<Spinner label="Loading…" />);
    expect(screen.getByText('Loading…')).toBeInTheDocument();
  });
});

describe('KpiCard', () => {
  it('renders label/value/sub with a tone class', () => {
    render(<KpiCard label="Dropped" value="42" sub="of 100" tone="red" />);
    const card = screen.getByText('42').closest('.kpi-card');
    expect(card?.className).toContain('kpi-red');
    expect(card?.textContent).toContain('Dropped');
    expect(card?.textContent).toContain('of 100');
  });

  it('defaults to the slate tone and hides the sub block', () => {
    render(<KpiCard label="X" value="1" />);
    const card = screen.getByText('1').closest('.kpi-card');
    expect(card?.className).toContain('kpi-slate');
    expect(card?.querySelector('.kpi-sub')).toBeNull();
  });
});

describe('describeIssue', () => {
  it('joins location with the message', () => {
    expect(describeIssue({ loc: ['body', 'config', 'seed'], msg: 'too big' })).toBe(
      'seed: too big',
    );
  });

  it('falls back to the raw message', () => {
    expect(describeIssue({ msg: 'bad value' })).toBe('bad value');
  });
});

describe('ValidationErrors', () => {
  it('lists issues when present', () => {
    render(<ValidationErrors issues={[{ loc: ['config', 'x'], msg: 'bad' }]} />);
    expect(screen.getByRole('alert')).toHaveTextContent('bad');
  });

  it('renders nothing when there are no issues', () => {
    const { container } = render(<ValidationErrors issues={[]} />);
    expect(container.innerHTML).toBe('');
  });
});
