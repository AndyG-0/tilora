import { describe, expect, it } from 'vitest';
import { isScreensaverControl } from './screensaverControls.js';

function eventOn(target: EventTarget | null): Event {
	const e = new Event('click');
	Object.defineProperty(e, 'target', { value: target });
	return e;
}

describe('isScreensaverControl', () => {
	it('is true for a marked element and its descendants', () => {
		const control = document.createElement('div');
		control.setAttribute('data-screensaver-control', '');
		const child = document.createElement('span');
		control.appendChild(child);
		expect(isScreensaverControl(eventOn(control))).toBe(true);
		expect(isScreensaverControl(eventOn(child))).toBe(true);
	});

	it('is false for unmarked elements and non-elements', () => {
		expect(isScreensaverControl(eventOn(document.createElement('div')))).toBe(false);
		expect(isScreensaverControl(eventOn(window))).toBe(false);
		expect(isScreensaverControl(eventOn(null))).toBe(false);
	});
});
