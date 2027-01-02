import { describe, expect, it, vi } from 'vitest';

const { onMount } = vi.hoisted(() => ({
	onMount: vi.fn((fn: () => void | (() => void)) => fn()),
}));
vi.mock('svelte', () => ({ onMount }));

import { pollWidget } from './polling';

describe('pollWidget', () => {
	it('calls refresh immediately, then again on each interval tick', () => {
		vi.useFakeTimers();
		try {
			const refresh = vi.fn();
			pollWidget(refresh, 5000);
			expect(refresh).toHaveBeenCalledTimes(1);

			vi.advanceTimersByTime(5000);
			expect(refresh).toHaveBeenCalledTimes(2);

			vi.advanceTimersByTime(10000);
			expect(refresh).toHaveBeenCalledTimes(4);
		} finally {
			vi.useRealTimers();
		}
	});

	it('clamps an interval below the floor up to 5000ms', () => {
		vi.useFakeTimers();
		try {
			const refresh = vi.fn();
			pollWidget(refresh, 1000);
			expect(refresh).toHaveBeenCalledTimes(1);

			vi.advanceTimersByTime(4999);
			expect(refresh).toHaveBeenCalledTimes(1);

			vi.advanceTimersByTime(1);
			expect(refresh).toHaveBeenCalledTimes(2);
		} finally {
			vi.useRealTimers();
		}
	});

	it('evaluates an interval getter inside onMount', () => {
		vi.useFakeTimers();
		try {
			let mountFn: (() => void | (() => void)) | undefined;
			onMount.mockImplementationOnce((fn: () => void | (() => void)) => {
				mountFn = fn;
			});

			const refresh = vi.fn();
			const getInterval = vi.fn(() => 6000);
			pollWidget(refresh, getInterval);

			expect(getInterval).not.toHaveBeenCalled();

			const cleanup = mountFn?.() as (() => void) | undefined;
			expect(getInterval).toHaveBeenCalledTimes(1);
			expect(refresh).toHaveBeenCalledTimes(1);

			vi.advanceTimersByTime(5999);
			expect(refresh).toHaveBeenCalledTimes(1);

			vi.advanceTimersByTime(1);
			expect(refresh).toHaveBeenCalledTimes(2);

			cleanup?.();
		} finally {
			vi.useRealTimers();
		}
	});

	it('stops polling once the onMount cleanup runs', () => {
		vi.useFakeTimers();
		try {
			let cleanup: (() => void) | undefined;
			onMount.mockImplementationOnce((fn: () => void | (() => void)) => {
				cleanup = fn() as (() => void) | undefined;
			});

			const refresh = vi.fn();
			pollWidget(refresh, 1000);
			cleanup?.();

			vi.advanceTimersByTime(5000);
			expect(refresh).toHaveBeenCalledTimes(1); // only the initial call
		} finally {
			vi.useRealTimers();
		}
	});
});
