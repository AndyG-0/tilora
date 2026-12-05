import { describe, expect, it } from 'vitest';
import { formatBitRate, formatBytes, formatDuration, formatRelativeTime } from './format';

describe('formatBytes', () => {
	it('scales through binary units', () => {
		expect(formatBytes(0)).toBe('0 B');
		expect(formatBytes(512)).toBe('512 B');
		expect(formatBytes(1536)).toBe('1.5 KB');
		expect(formatBytes(3.5 * 1024 ** 4)).toBe('3.5 TB');
	});
});

describe('formatBitRate', () => {
	it('converts bytes/s to bits', () => {
		expect(formatBitRate(125_000)).toBe('1.0 Mbps');
		expect(formatBitRate(100)).toBe('800 bps');
		expect(formatBitRate(250_000_000)).toBe('2.0 Gbps');
	});
});

describe('formatDuration', () => {
	it('picks the two largest units', () => {
		expect(formatDuration(90061)).toBe('1d 1h');
		expect(formatDuration(3720)).toBe('1h 2m');
		expect(formatDuration(59)).toBe('0m');
	});
});

describe('formatRelativeTime', () => {
	const now = Date.parse('2026-07-24T12:00:00Z');

	it('uses the largest whole unit', () => {
		expect(formatRelativeTime('2026-07-24T11:48:00Z', 'en', now)).toBe('12 minutes ago');
		expect(formatRelativeTime('2026-07-24T09:00:00Z', 'en', now)).toBe('3 hours ago');
		expect(formatRelativeTime('2026-07-23T12:00:00Z', 'en', now)).toBe('yesterday');
		expect(formatRelativeTime('2026-07-24T11:59:40Z', 'en', now)).toBe('this minute');
	});
});
