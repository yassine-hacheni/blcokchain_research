import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { JsonConfigEditor } from './JsonEditor';

describe('JsonConfigEditor', () => {
  it('pre-fills the textarea with the current config', () => {
    render(<JsonConfigEditor config={{ scenario: 's1', seed: 42 }} onApply={vi.fn()} />);
    const textarea = screen.getByRole('textbox', { name: 'JSON configuration' }) as HTMLTextAreaElement;
    expect(JSON.parse(textarea.value)).toEqual({ scenario: 's1', seed: 42 });
  });

  it('applies a valid edited config', () => {
    const onApply = vi.fn();
    render(<JsonConfigEditor config={{ a: 1 }} onApply={onApply} applyTestId="apply" />);
    const textarea = screen.getByTestId('apply-textarea') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '{"a": 2}' } });
    fireEvent.click(screen.getByTestId('apply'));
    expect(onApply).toHaveBeenCalledWith({ a: 2 });
  });

  it('shows a parse error instead of applying invalid JSON', () => {
    const onApply = vi.fn();
    render(<JsonConfigEditor config={{ a: 1 }} onApply={onApply} applyTestId="apply" />);
    const textarea = screen.getByTestId('apply-textarea') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '{oops' } });
    fireEvent.click(screen.getByTestId('apply'));
    expect(screen.getByText(/JSON parse error/i)).toBeInTheDocument();
    expect(onApply).not.toHaveBeenCalled();
  });

  it('rejects non-object JSON (arrays) with an inline error', () => {
    const onApply = vi.fn();
    render(<JsonConfigEditor config={{ a: 1 }} onApply={onApply} applyTestId="apply" />);
    const textarea = screen.getByTestId('apply-textarea') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '[1, 2, 3]' } });
    fireEvent.click(screen.getByTestId('apply'));
    expect(screen.getByText(/JSON parse error: Config must be a JSON object/)).toBeInTheDocument();
    expect(onApply).not.toHaveBeenCalled();
  });

  it('discards edits back to the authoritative config', () => {
    render(<JsonConfigEditor config={{ a: 1 }} onApply={vi.fn()} applyTestId="apply" />);
    const textarea = screen.getByTestId('apply-textarea') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '{"a": 99}' } });
    fireEvent.click(screen.getByRole('button', { name: 'Discard edits' }));
    expect(JSON.parse(textarea.value)).toEqual({ a: 1 });
  });

  it('shows backend validation issues', () => {
    render(
      <JsonConfigEditor
        config={{ a: 1 }}
        onApply={vi.fn()}
        issues={[{ loc: ['a'], msg: 'a must be a string' }]}
      />,
    );
    expect(screen.getByRole('alert')).toHaveTextContent('a must be a string');
  });
});
