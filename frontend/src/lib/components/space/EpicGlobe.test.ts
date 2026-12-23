import { describe, expect, it } from 'vitest';
import { stepIndex } from './EpicGlobe.svelte';

describe('stepIndex', () => {
	it('steps forward and back, wrapping at both ends', () => {
		expect(stepIndex(0, 1, 3)).toBe(1);
		expect(stepIndex(2, 1, 3)).toBe(0);
		expect(stepIndex(0, -1, 3)).toBe(2);
		expect(stepIndex(1, -1, 3)).toBe(0);
	});

	it('is 0 when there are no frames', () => {
		expect(stepIndex(0, 1, 0)).toBe(0);
		expect(stepIndex(0, -1, 0)).toBe(0);
	});
});
