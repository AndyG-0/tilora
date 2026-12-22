import { expect, type Page } from '@playwright/test';

// The demo household from backend/app/preview/seed.py.
export const ADMIN = { name: 'Alex (demo)', pin: '1234' };
export const MEMBER = { name: 'Sam (demo)' };

/** A name no earlier run (the preview keeps its data between deploys) has used. */
export function unique(label: string): string {
	return `${label} ${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

/**
 * Every fresh browser is a new device, and the app asks once to name it, in a
 * modal over the page. Name it like a reviewer would (so e2e devices are easy
 * to spot in Settings), whenever it shows up.
 */
export async function nameNewDevices(page: Page): Promise<void> {
	const modal = page.locator('.device-modal');
	await page.addLocatorHandler(modal, async () => {
		await modal.locator('input').fill(unique('E2E browser'));
		await modal.locator('button.confirm').click();
		await expect(modal).toHaveCount(0);
	});
}

/** Log in through the real login screen, as a reviewer would. */
export async function login(page: Page, profile: { name: string; pin?: string }): Promise<void> {
	await nameNewDevices(page);
	await page.goto('/');
	await expect(page).toHaveURL(/\/login$/);
	await page.getByText(profile.name, { exact: true }).click();
	if (profile.pin) {
		for (const digit of profile.pin) await page.getByRole('button', { name: digit, exact: true }).click();
		await page.locator('button.pad-key.confirm').click();
	}
	await expect(page).toHaveURL(/\/$/);
	await expect(page.locator('[data-widget-id="chores"]')).toBeVisible();
}

/** Errors the page logs from now on: console.error calls and uncaught exceptions. */
export function collectErrors(page: Page): string[] {
	const errors: string[] = [];
	page.on('console', (msg) => {
		if (msg.type() === 'error') errors.push(`console: ${msg.text()}`);
	});
	page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));
	return errors;
}

/**
 * Forget the devices earlier tests registered (named "E2E browser ..." by
 * nameNewDevices), so a long-lived preview's device list doesn't fill up.
 * Needs a page logged in as an admin; the page's own device can't be forgotten.
 */
export async function forgetE2eDevices(page: Page): Promise<void> {
	// The browser calls the backend directly, so take its address from a real API request.
	const apiRequest = page.waitForRequest((req) => new URL(req.url()).pathname.startsWith('/api/'));
	await page.goto('/');
	const api = new URL((await apiRequest).url()).origin;

	const current = await (await page.request.get(`${api}/api/devices/me`)).json();
	const devices: { id: string; name: string }[] = await (await page.request.get(`${api}/api/devices`)).json();
	for (const device of devices) {
		if (device.name.startsWith('E2E browser') && device.id !== current.id) {
			await page.request.delete(`${api}/api/devices/${device.id}`);
		}
	}
}
