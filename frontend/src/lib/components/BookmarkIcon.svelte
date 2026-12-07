<script lang="ts">
	import type { BookmarkItem } from '#lib/api.js';
	import { iconSources } from '#lib/bookmarkIcons.js';

	let { bookmark }: { bookmark: BookmarkItem } = $props();

	const sources = $derived(iconSources(bookmark));
	const sourcesKey = $derived(sources.join('|'));
	// Which source failed last, tied to the sources it applied to, so a
	// different bookmark (or an edited one) starts again from its first.
	let failed = $state<{ key: string; count: number }>({ key: '', count: 0 });
	const index = $derived(failed.key === sourcesKey ? failed.count : 0);
	const src = $derived(sources[index]);

	function onError() {
		failed = { key: sourcesKey, count: index + 1 };
	}
</script>

{#if src}
	<img class="bookmark-icon" {src} alt="" loading="lazy" onerror={onError} />
{:else}
	<svg
		class="bookmark-icon generic"
		data-testid="generic-bookmark-icon"
		viewBox="0 0 24 24"
		fill="none"
		stroke="currentColor"
		stroke-width="1.75"
		stroke-linecap="round"
		stroke-linejoin="round"
		aria-hidden="true"
	>
		<circle cx="12" cy="12" r="9" />
		<path d="M3 12h18" />
		<path d="M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18z" />
	</svg>
{/if}

<style>
	.bookmark-icon {
		width: 1rem;
		height: 1rem;
		flex-shrink: 0;
		border-radius: 0.2rem;
		object-fit: contain;
	}

	.generic {
		color: var(--color-text-muted);
	}
</style>
