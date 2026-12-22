// Smoke tests of the main user paths against a demo preview (see CONTRIBUTING.md,
// "Preview copies"). The preview keeps its data across deploys and reviewers use it
// too, so every test creates what it needs under a unique name, never counts rows,
// and removes what it added.
import { test, expect } from '@playwright/test';
import { ADMIN, MEMBER, collectErrors, forgetE2eDevices, login, nameNewDevices, unique } from './helpers';

test('the app loads and offers the demo profiles', async ({ page }) => {
	await nameNewDevices(page);
	await page.goto('/');

	await expect(page).toHaveURL(/\/login$/);
	await expect(page.getByText(ADMIN.name, { exact: true })).toBeVisible();
	await expect(page.getByText(MEMBER.name, { exact: true })).toBeVisible();
});

test('a wrong PIN is rejected and the demo PIN logs in', async ({ page }) => {
	await nameNewDevices(page);
	await page.goto('/login');
	await page.getByText(ADMIN.name, { exact: true }).click();
	for (const digit of '0000') await page.getByRole('button', { name: digit, exact: true }).click();
	await page.locator('button.pad-key.confirm').click();
	await expect(page.locator('.pin-pad .error')).toBeVisible();
	await expect(page).toHaveURL(/\/login$/);

	for (const digit of ADMIN.pin) await page.getByRole('button', { name: digit, exact: true }).click();
	await page.locator('button.pad-key.confirm').click();

	await expect(page).toHaveURL(/\/$/);
	for (const id of ['clock', 'chores', 'shopping', 'alert']) {
		await expect(page.locator(`[data-widget-id="${id}"]`)).toBeVisible();
	}
});

test('the main pages log no errors', async ({ page }) => {
	await login(page, ADMIN);
	const errors = collectErrors(page);

	for (const path of ['/', '/widget/chores', '/widget/shopping', '/settings']) {
		await page.goto(path);
		await page.waitForLoadState('networkidle');
	}

	expect(errors).toEqual([]);
});

test('to-do: add, complete and remove an item', async ({ page }) => {
	await login(page, ADMIN);
	await page.goto('/widget/chores');
	const text = unique('E2E chore');

	await page.locator('form.add input').fill(text);
	await page.locator('form.add button[type="submit"]').click();
	const item = page.locator('ul.list li').filter({ hasText: text });
	await expect(item).toBeVisible();

	await item.locator('input[type="checkbox"]').check();
	await expect(item).toHaveClass(/completed/);

	await item.locator('button.remove').click();
	await expect(item).toHaveCount(0);
});

test('shopping list: an item one person adds is shared with the household', async ({ browser }) => {
	const text = unique('E2E groceries');
	const alex = await (await browser.newContext()).newPage();
	const sam = await (await browser.newContext()).newPage();

	await login(alex, ADMIN);
	await alex.goto('/widget/shopping');
	await alex.locator('form.add input').fill(text);
	await alex.locator('form.add button[type="submit"]').click();
	await expect(alex.locator('ul.list li').filter({ hasText: text })).toBeVisible();

	// Sam (no PIN) sees it on the shared list, ticks it off and removes it.
	await login(sam, MEMBER);
	await sam.goto('/widget/shopping');
	const item = sam.locator('ul.list li').filter({ hasText: text });
	await expect(item).toBeVisible();
	await item.locator('input[type="checkbox"]').check();
	await expect(item).toHaveClass(/checked/);
	await item.locator('button.remove').click();
	await expect(item).toHaveCount(0);

	await alex.context().close();
	await sam.context().close();
});

test("to-do lists are personal: one profile's item is not on another's", async ({ browser }) => {
	const text = unique('E2E private chore');
	const sam = await (await browser.newContext()).newPage();
	const alex = await (await browser.newContext()).newPage();

	await login(sam, MEMBER);
	await sam.goto('/widget/chores');
	await sam.locator('form.add input').fill(text);
	await sam.locator('form.add button[type="submit"]').click();
	const item = sam.locator('ul.list li').filter({ hasText: text });
	await expect(item).toBeVisible();

	await login(alex, ADMIN);
	await alex.goto('/widget/chores');
	await expect(alex.locator('form.add input')).toBeVisible();
	await expect(alex.locator('ul.list li').filter({ hasText: text })).toHaveCount(0);

	await item.locator('button.remove').click();
	await expect(item).toHaveCount(0);

	await sam.context().close();
	await alex.context().close();
});

test.afterAll(async ({ browser }) => {
	const page = await (await browser.newContext()).newPage();
	await login(page, ADMIN);
	await forgetE2eDevices(page);
	await page.context().close();
});
