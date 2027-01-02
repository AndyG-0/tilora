<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api } from '#lib/api.js';
	import { scrollFade } from '#lib/scrollFade.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import { _ } from 'svelte-i18n';
	import { orderSections } from '#lib/movieSections.js';

	interface Movie {
		id: number;
		title: string;
		poster_url: string | null;
		rating?: number | null;
	}

	interface MoviesSummary {
		configured?: boolean;
		order?: SectionKey[];
		popular_movies?: Movie[];
		popular_tv_shows?: Movie[];
		trending_movies?: Movie[];
		trending_tv_shows?: Movie[];
		on_streaming_movies?: Movie[];
		on_streaming_tv_shows?: Movie[];
	}

	type SectionKey =
		| 'popular_movies'
		| 'popular_tv_shows'
		| 'trending_movies'
		| 'trending_tv_shows'
		| 'on_streaming_movies'
		| 'on_streaming_tv_shows';

	const SECTIONS: { key: SectionKey; titleKey: string }[] = [
		{ key: 'popular_movies', titleKey: 'movies.section.popular_movies' },
		{ key: 'trending_movies', titleKey: 'movies.section.trending_movies' },
		{ key: 'popular_tv_shows', titleKey: 'movies.section.popular_tv_shows' },
		{ key: 'trending_tv_shows', titleKey: 'movies.section.trending_tv_shows' },
		{ key: 'on_streaming_movies', titleKey: 'movies.section.on_streaming_movies' },
		{ key: 'on_streaming_tv_shows', titleKey: 'movies.section.on_streaming_tv_shows' },
	];

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<MoviesSummary | null>(null);
	const sections = $derived(orderSections(SECTIONS, summary?.order));
	const hasItems = $derived(Boolean(summary && SECTIONS.some((section) => summary?.[section.key]?.length)));

	async function refresh() {
		try {
			summary = await api.widgetSummary<MoviesSummary>(widgetId);
		} catch {
			// keep showing the last known value on a failed poll
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);
</script>

<TileCard {widgetId}>
	<div class="widget">
		{#if summary && hasItems}
			<div class="scroll-wrap">
				<div class="list" use:scrollFade={summary}>
					{#each sections as section (section.key)}
						{@const items = summary[section.key]}
						{#if items?.length}
							<div class="section">
								<div class="title">{$_(section.titleKey)}</div>
								<div class="posters">
									{#each items as movie (movie.id)}
										{#if movie.poster_url}
											<div class="poster-wrap">
												<img class="poster" src={movie.poster_url} alt={movie.title} />
												{#if movie.rating}
													<span class="rating tile-more-w" title={$_('movies.tile.rating')}>
														★ {movie.rating.toFixed(1)}
													</span>
												{/if}
											</div>
										{/if}
									{/each}
								</div>
							</div>
						{/if}
					{/each}
				</div>
			</div>
		{:else if summary && summary.configured === false}
			<div class="title">Movies & Shows</div>
			<div class="condition">{$_('common.not_configured')}</div>
		{:else if summary}
			<div class="title">Movies & Shows</div>
			<div class="condition">{$_('common.no_data')}</div>
		{:else}
			<div class="title">Movies & Shows</div>
			<div class="condition">{$_('common.loading')}</div>
		{/if}
	</div>
</TileCard>

<style>
	.widget {
		display: flex;
		flex-direction: column;
		height: 100%;
		min-height: 0;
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

	.list {
		display: flex;
		flex-direction: column;
		gap: 0.75rem;
		height: 100%;
		overflow-y: auto;
	}

	.list::-webkit-scrollbar {
		width: 4px;
	}

	.list::-webkit-scrollbar-thumb {
		background: var(--color-border);
		border-radius: 2px;
	}

	.title {
		font-size: 1rem;
		font-weight: 600;
		color: var(--color-text-muted);
		margin: 0 0 0.35rem;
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

	.poster-wrap {
		position: relative;
		flex-shrink: 0;
	}

	.rating {
		position: absolute;
		left: 0.2rem;
		bottom: 0.2rem;
		padding: 0 0.25rem;
		border-radius: 0.25rem;
		background: rgb(0 0 0 / 0.7);
		color: #fff;
		font-size: 0.65rem;
		font-weight: 600;
		line-height: 1.4;
	}

	.poster {
		display: block;
		flex-shrink: 0;
		height: 4.5rem;
		border-radius: 0.5rem;
		object-fit: cover;
	}

	.condition {
		color: var(--color-text-muted);
	}
</style>
