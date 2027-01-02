<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api } from '#lib/api.js';
	import type { GoodreadsSummary } from '#lib/api.js';
	import { scrollFade } from '#lib/scrollFade.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { _ } from 'svelte-i18n';

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<GoodreadsSummary | null>(null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<GoodreadsSummary>(widgetId);
		} catch {
			// keep showing the last known value on a failed poll
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);
</script>

<TileCard {widgetId}>
	<div class="widget">
		<div class="title">Goodreads</div>
		{#if !summary}
			<div class="hint">{$_('common.loading')}</div>
		{:else if !summary.configured}
			<div class="hint">{$_('common.not_configured')}</div>
		{:else if summary.books.length === 0 && summary.error}
			<TileError error={summaryError(summary)!} />
		{:else if summary.books.length > 0}
			<div class="frame">
				<div class="scroll-wrap">
					<ul class="more-books" use:scrollFade={summary}>
						{#each summary.books as book (book.link)}
							<li>
								{#if book.book_image_url}
									<img class="thumb" src={book.book_image_url} alt="" loading="lazy" decoding="async" />
								{/if}
								<div class="book-text">
									<div class="book-title">{book.title}</div>
									{#if book.author_name}
										<div class="author">{book.author_name}</div>
									{/if}
								</div>
							</li>
						{/each}
					</ul>
				</div>
			</div>
		{:else}
			<div class="empty">{$_('goodreads.tile.empty')}</div>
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

	.title {
		font-size: 1rem;
		font-weight: 600;
		color: var(--color-text-muted);
		margin: 0 0 0.35rem;
		flex-shrink: 0;
	}

	.hint {
		color: var(--color-text-muted);
	}

	.frame {
		position: relative;
		width: 100%;
		flex: 1;
		min-height: 0;
		display: flex;
		flex-direction: column;
		overflow: hidden;
	}

	.book-title {
		font-size: 0.95rem;
		font-weight: 600;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.author {
		font-size: 0.8rem;
		color: var(--color-text-muted);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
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

	.more-books {
		list-style: none;
		margin: 0;
		padding: 0;
		height: 100%;
		overflow-y: auto;
		display: flex;
		flex-direction: column;
		gap: 0.4rem;
	}

	.more-books::-webkit-scrollbar {
		width: 4px;
	}

	.more-books::-webkit-scrollbar-thumb {
		background: var(--color-border);
		border-radius: 2px;
	}

	.more-books li {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		flex-shrink: 0;
		padding-bottom: 0.4rem;
		border-bottom: 1px solid var(--color-border);
	}

	.more-books li:last-child {
		border-bottom: none;
		padding-bottom: 0;
	}

	.thumb {
		flex-shrink: 0;
		width: 2rem;
		height: 2.85rem;
		object-fit: cover;
		border-radius: 0.35rem;
	}

	.book-text {
		min-width: 0;
	}

	.empty {
		color: var(--color-text-muted);
	}
</style>
