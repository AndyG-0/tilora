/**
 * The screensaver closes on any input. Elements marked with this attribute
 * (buttons, tappable asteroid dots, ...) are controls inside a screensaver
 * slide: input on them is handled by the slide and leaves the screensaver up.
 */
export const SCREENSAVER_CONTROL_ATTR = 'data-screensaver-control';

export function isScreensaverControl(event: Event): boolean {
	const target = event.target;
	return target instanceof Element && target.closest(`[${SCREENSAVER_CONTROL_ATTR}]`) !== null;
}
