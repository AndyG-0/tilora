<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api, type QBittorrentSummary } from '#lib/api.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import { _ } from 'svelte-i18n';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { formatBytes, formatDuration } from '#lib/format.js';

	// qBittorrent reports 8640000 (100 days) for "no ETA".
	const NO_ETA_SECONDS = 8_640_000;

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<QBittorrentSummary | null>(null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<QBittorrentSummary>(widgetId);
		} catch {
			// keep showing the last known value on a failed poll
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);

	function formatSpeed(bps: number | undefined): string {
		const mbps = ((bps ?? 0) * 8) / 1_000_000;
		return `${mbps.toFixed(1)} Mbps`;
	}
</script>

<TileCard {widgetId}>
	{#if !summary}
		<div class="status">{$_('qbittorrent.tile.loading')}</div>
	{:else if !summary.connected}
		<div class="title">qBittorrent</div>
		<div class="status">{$_('common.not_connected')}</div>
	{:else if summary.error}
		<div class="title">qBittorrent</div>
		<TileError error={summaryError(summary)!} />
	{:else}
		<div class="header">
			<div class="title">qBittorrent</div>
			<div class="count">{$_('qbittorrent.tile.torrent_count', { values: { count: summary.torrent_count ?? 0 } })}</div>
		</div>
		<div class="speeds">
			<div class="speed down">↓ {formatSpeed(summary.download_speed_bps)}</div>
			<div class="speed up">↑ {formatSpeed(summary.upload_speed_bps)}</div>
		</div>
		<div class="status">
			{$_('qbittorrent.tile.status', {
				values: { downloading: summary.downloading_count ?? 0, seeding: summary.seeding_count ?? 0 },
			})}
		</div>
		{#if summary.connection_status === 'firewalled' || summary.connection_status === 'disconnected'}
			<div class="status warn">{$_(`qbittorrent.tile.${summary.connection_status}`)}</div>
		{/if}
		{#if summary.top_torrent}
			{@const top = summary.top_torrent}
			<div class="top tile-more-h">
				<div class="top-name" title={top.name}>{top.name}</div>
				<div class="bar" aria-hidden="true"><span style:width="{Math.round(top.progress * 100)}%"></span></div>
				<div class="top-meta">
					<span>{Math.round(top.progress * 100)}%</span>
					{#if top.eta_seconds != null && top.eta_seconds >= 0 && top.eta_seconds < NO_ETA_SECONDS}
						<span>{$_('qbittorrent.tile.eta', { values: { eta: formatDuration(top.eta_seconds) } })}</span>
					{/if}
				</div>
			</div>
		{/if}
		{#if summary.free_space_bytes != null}
			<div class="status tile-more-w">
				{$_('qbittorrent.tile.free_space', { values: { size: formatBytes(summary.free_space_bytes) } })}
			</div>
		{/if}
	{/if}
</TileCard>

<style>
	.warn {
		color: var(--color-warning);
	}

	.top {
		margin-top: 0.5rem;
		display: flex;
		flex-direction: column;
		gap: 0.2rem;
		font-size: 0.85rem;
	}

	.top-name {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.bar {
		height: 0.35rem;
		border-radius: 999px;
		background: var(--color-surface-hover);
		overflow: hidden;
	}

	.bar span {
		display: block;
		height: 100%;
		background: var(--color-accent);
	}

	.top-meta {
		display: flex;
		justify-content: space-between;
		color: var(--color-text-muted);
		font-size: 0.75rem;
	}

	.header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem;
	}

	.title {
		font-size: 1rem;
		font-weight: 600;
		color: var(--color-text-muted);
	}

	.count {
		font-size: 0.75rem;
		color: var(--color-text-muted);
	}

	.speeds {
		display: flex;
		gap: 1rem;
		font-size: 1.5rem;
		font-weight: 600;
		line-height: 1.1;
	}

	.speed.down {
		color: var(--color-accent);
	}

	.speed.up {
		color: var(--color-success);
	}

	.status {
		color: var(--color-text-muted);
	}
</style>
