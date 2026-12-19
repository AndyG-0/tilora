import { defineConfig, devices } from '@playwright/test';

// Smoke tests for a running preview copy (see CONTRIBUTING.md, "Preview copies").
// BASE_URL is the frontend as a browser reaches it: the runner passes
// ${PREVIEW_URL_FRONTEND}; locally, wherever you started .preview/compose.yaml.
const baseURL = process.env.BASE_URL;
if (!baseURL) throw new Error('Set BASE_URL to the preview frontend, e.g. BASE_URL=http://127.0.0.1:13000');

export default defineConfig({
	testDir: './tests',
	// The tests share one preview (and its database) and log in as the same demo
	// profiles, so they run one at a time.
	fullyParallel: false,
	workers: 1,
	retries: 1,
	timeout: 60_000,
	expect: { timeout: 15_000 },
	// Plain text, so the log reads well in the PR comment the runner posts.
	reporter: [['list']],
	use: {
		baseURL,
		trace: 'off',
		screenshot: 'off',
		video: 'off',
	},
	projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});
