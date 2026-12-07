import type { BookmarkItem } from '#lib/api.js';
import { apiUrl } from '#lib/api.js';

// Icon URLs to try for a bookmark, best first: a manually-set override, then
// the site's favicon as found by the backend (it reads the page's
// <link rel="icon"> and falls back to /favicon.ico, so the browser never
// hotlinks the site itself, and no third-party favicon service is involved).
// When every source fails, BookmarkIcon shows a generic icon instead.
export function iconSources(bookmark: BookmarkItem): string[] {
	const sources: string[] = [];
	const override = bookmark.icon?.trim();
	if (override) sources.push(override);

	try {
		const url = new URL(bookmark.url);
		if (url.protocol === 'http:' || url.protocol === 'https:') {
			sources.push(apiUrl(`/api/bookmarks/icon?url=${encodeURIComponent(url.href)}`));
		}
	} catch {
		// not a URL: nothing to look up
	}
	return sources;
}
