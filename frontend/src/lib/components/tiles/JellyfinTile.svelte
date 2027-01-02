<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api } from '#lib/api.js';
	import { scrollFade } from '#lib/scrollFade.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import JellyfinPlayer from '#lib/components/JellyfinPlayer.svelte';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import { fetchFailure, summaryError, type TileErrorInfo } from '#lib/tileErrors.js';
	import type { JellyfinItem, JellyfinSection } from '#lib/api.js';
	import { _ } from 'svelte-i18n';

	interface JellyfinSummary {
		connected: boolean;
		sections: JellyfinSection[];
		error?: string;
		error_code?: string;
	}

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<JellyfinSummary | null>(null);
	let playingItem = $state<JellyfinItem | null>(null);
	let loadError = $state<TileErrorInfo | null>(null);
	const serverError = $derived(summaryError(summary));

	async function refresh() {
		try {
			summary = await api.widgetSummary<JellyfinSummary>(widgetId);
			loadError = null;
		} catch (err) {
			// keep showing the last known value on a failed poll
			if (!summary) loadError = fetchFailure(err);
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);

	// A poster tap should play that item, not fall through to TileCard's
	// button and maximize the whole widget — stop the click here so it never
	// bubbles up.
	function playItem(event: Event, item: JellyfinItem) {
		event.stopPropagation();
		playingItem = item;
	}
</script>

<TileCard {widgetId}>
	<div class="widget">
		<div class="title">Jellyfin</div>
		{#if !summary && loadError}
			<TileError error={loadError} />
		{:else if !summary}
			<div class="condition">{$_('common.loading')}</div>
		{:else if !summary.connected}
			<div class="condition">{$_('common.not_connected')}</div>
		{:else if summary.sections.some((section) => section.items.length > 0)}
			<div class="scroll-wrap">
				<div class="sections" use:scrollFade={summary}>
					{#each summary.sections as section (section.label)}
						{#if section.items.length > 0}
							<div class="section">
								{#if summary.sections.length > 1}
									<div class="section-label">{section.label}</div>
								{/if}
								<div class="posters">
									{#each section.items as item (item.id)}
										<span
											class="poster-btn"
											role="button"
											tabindex="0"
											aria-label={$_('jellyfin.tile.play_aria', { values: { name: item.name } })}
											onclick={(event) => playItem(event, item)}
											onkeydown={(event) => {
												if (event.key === 'Enter' || event.key === ' ') playItem(event, item);
											}}
										>
											{#if item.has_poster}
												<img
													class="poster"
													src={api.jellyfinImageUrl(widgetId, item.poster_item_id ?? item.id)}
													alt={item.name}
												/>
											{:else}
												<!-- No artwork at all: a title card, so the item still shows up. -->
												<span class="poster placeholder">{item.series_name ?? item.name}</span>
											{/if}
										</span>
									{/each}
								</div>
							</div>
						{/if}
					{/each}
				</div>
			</div>
		{:else if serverError}
			<TileError error={serverError} />
		{:else}
			<div class="condition">{$_('jellyfin.tile.nothing_to_show')}</div>
		{/if}
	</div>
</TileCard>

{#if playingItem}
	<JellyfinPlayer
		{widgetId}
		itemId={playingItem.id}
		title={playingItem.name}
		onClose={() => {
			playingItem = null;
			// Jellyfin's resume state updates as soon as the stop/progress
			// reports land server-side (see JellyfinPlayer), but the tile
			// itself only refetches on the poll interval — refresh now so
			// "Continue Watching" reflects this session immediately. A short
			// delay gives the (fire-and-forget) stop-playback report time to
			// reach Jellyfin first, so this refresh doesn't win the race and
			// fetch stale resume state.
			setTimeout(refresh, 500);
		}}
	/>
{/if}

<style>
	.widget {
		display: flex;
		flex-direction: column;
		height: 100%;
		min-height: 0;
	}

	.title {
		font-size: 1rem;
		font-weight: 600;
		color: var(--color-text-muted);
		margin: 0 0 0.35rem;
	}

	.scroll-wrap {
		position: relative;
		flex: 1;
		min-height: 0;
	}

	.scroll-wrap::before,
	.scroll-wrap::after {
		content: '';
		position: absolute;
		left: 0;
		right: 0;
		height: 1.25rem;
		pointer-events: none;
		opacity: 0;
		transition: opacity 0.15s ease;
	}

	.scroll-wrap::before {
		top: 0;
		background: linear-gradient(to bottom, var(--color-surface), transparent);
	}

	.scroll-wrap::after {
		bottom: 0;
		background: linear-gradient(to top, var(--color-surface), transparent);
	}

	.scroll-wrap:global(.fade-top)::before {
		opacity: 1;
	}

	.scroll-wrap:global(.fade-bottom)::after {
		opacity: 1;
	}

	.sections {
		display: flex;
		flex-direction: column;
		gap: 0.6rem;
		height: 100%;
		overflow-y: auto;
	}

	.sections::-webkit-scrollbar {
		width: 4px;
	}

	.sections::-webkit-scrollbar-thumb {
		background: var(--color-border);
		border-radius: 2px;
	}

	.section-label {
		font-size: 0.7rem;
		font-weight: 600;
		text-transform: uppercase;
		letter-spacing: 0.03em;
		color: var(--color-text-muted);
		margin: 0 0 0.3rem;
	}

	.posters {
		display: flex;
		gap: 0.5rem;
		overflow-x: auto;
		padding-bottom: 0.25rem;
	}

	.posters::-webkit-scrollbar {
		height: 4px;
	}

	.posters::-webkit-scrollbar-thumb {
		background: var(--color-border);
		border-radius: 2px;
	}

	.poster-btn {
		display: block;
		flex-shrink: 0;
		cursor: pointer;
		border-radius: 0.5rem;
	}

	.poster-btn:active .poster {
		opacity: 0.7;
	}

	.poster {
		height: 4.5rem;
		border-radius: 0.5rem;
		object-fit: cover;
		display: block;
	}

	.poster.placeholder {
		width: 3rem;
		padding: 0.25rem;
		box-sizing: border-box;
		background: var(--color-surface-hover);
		color: var(--color-text-muted);
		font-size: 0.6rem;
		line-height: 1.2;
		overflow: hidden;
		overflow-wrap: anywhere;
	}

	.condition {
		color: var(--color-text-muted);
	}
</style>
