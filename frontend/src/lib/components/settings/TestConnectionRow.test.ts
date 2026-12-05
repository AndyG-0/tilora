import { fireEvent, render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import TestConnectionRow from './TestConnectionRow.svelte';

describe('TestConnectionRow', () => {
	it('shows the success detail', async () => {
		const run = vi.fn().mockResolvedValue({ ok: true, detail: 'Key accepted', error: null });
		render(TestConnectionRow, { props: { run } });

		await fireEvent.click(screen.getByRole('button', { name: 'Test connection' }));

		expect(await screen.findByText('✓ Key accepted')).toBeInTheDocument();
		expect(run).toHaveBeenCalledOnce();
	});

	it('shows the failure reason from the backend', async () => {
		const run = vi
			.fn()
			.mockResolvedValue({ ok: false, detail: null, error: 'OpenAI rejected the credentials (HTTP 401)' });
		render(TestConnectionRow, { props: { run } });

		await fireEvent.click(screen.getByRole('button', { name: 'Test connection' }));

		expect(await screen.findByText('✗ OpenAI rejected the credentials (HTTP 401)')).toBeInTheDocument();
	});

	it('says the backend is unreachable when the request itself fails', async () => {
		const run = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'));
		render(TestConnectionRow, { props: { run } });

		await fireEvent.click(screen.getByRole('button', { name: 'Test connection' }));

		expect(await screen.findByRole('status')).toHaveClass('fail');
	});
});
