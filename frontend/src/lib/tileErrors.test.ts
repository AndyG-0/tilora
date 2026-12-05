import { describe, expect, it } from 'vitest';
import { fetchFailure, summaryError } from './tileErrors';

describe('summaryError', () => {
	it('returns null when there is no error', () => {
		expect(summaryError(null)).toBeNull();
		expect(summaryError({ flights: [] })).toBeNull();
	});

	it('passes through a known code and message', () => {
		expect(summaryError({ error: 'Rate limited', error_code: 'rate_limited' })).toEqual({
			code: 'rate_limited',
			message: 'Rate limited',
		});
	});

	it('falls back to upstream_error for a legacy error string or unknown code', () => {
		expect(summaryError({ error: 'boom' })).toEqual({ code: 'upstream_error', message: 'boom' });
		expect(summaryError({ error: 'boom', error_code: 'weird' })?.code).toBe('upstream_error');
	});
});

describe('fetchFailure', () => {
	it('includes the HTTP status of an API error', () => {
		const err = Object.assign(new Error('Internal Server Error'), { status: 500 });
		expect(fetchFailure(err)).toEqual({ code: 'load_failed', message: 'HTTP 500: Internal Server Error' });
	});

	it('handles network errors and non-errors', () => {
		expect(fetchFailure(new TypeError('Failed to fetch'))).toEqual({ code: 'load_failed', message: 'Failed to fetch' });
		expect(fetchFailure('nope')).toEqual({ code: 'load_failed', message: null });
	});
});
