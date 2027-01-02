<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api, type AsusRouterSummary } from '#lib/api.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { formatBitRate, formatDuration } from '#lib/format.js';
	import { _ } from 'svelte-i18n';

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<AsusRouterSummary | null>(null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<AsusRouterSummary>(widgetId);
		} catch {
			// keep showing the last known value on a failed poll
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);

	const healthParts = $derived(
		summary
			? [
					summary.load_1m != null
						? $_('asus_router.tile.load', { values: { load: summary.load_1m.toFixed(2) } })
						: null,
					summary.mem_percent != null
						? $_('asus_router.tile.ram', { values: { percent: Math.round(summary.mem_percent) } })
						: null,
					summary.cpu_temp_celsius != null ? `${Math.round(summary.cpu_temp_celsius)}°C` : null,
				].filter((part): part is string => part !== null)
			: [],
	);
	const infoParts = $derived(
		summary
			? [
					summary.model,
					summary.firmware,
					summary.uptime_seconds != null
						? $_('asus_router.tile.uptime', { values: { uptime: formatDuration(summary.uptime_seconds) } })
						: null,
				].filter((part): part is string => !!part)
			: [],
	);
</script>

<TileCard {widgetId}>
	<div class="title">Router</div>
	{#if !summary}
		<div class="hint">{$_('common.loading')}</div>
	{:else if !summary.connected}
		<div class="hint">{$_('common.not_connected')}</div>
	{:else if summary.error}
		<TileError error={summaryError(summary)!} />
	{:else}
		<div class="stats">
			<div class="wan">
				<span class="dot" class:down={!summary.wan_connected}></span>
				{summary.wan_connected ? $_('asus_router.tile.wan_up') : $_('asus_router.tile.wan_down')}
				{#if summary.wan_ip}
					<span class="muted ip tile-more-w">{summary.wan_ip}</span>
				{/if}
			</div>
			<div class="clients">{$_('asus_router.tile.clients', { values: { count: summary.client_count } })}</div>
			{#if summary.wired_count || summary.bands?.length}
				<ul class="chips" aria-label={$_('asus_router.tile.clients', { values: { count: summary.client_count } })}>
					{#if summary.wired_count}
						<li>{$_('asus_router.tile.wired')} <strong>{summary.wired_count}</strong></li>
					{/if}
					{#each summary.bands ?? [] as band (band.band)}
						<li>
							{band.band === 'other' ? $_('asus_router.tile.other_band') : band.band}
							<strong>{band.count}</strong>
						</li>
					{/each}
				</ul>
			{/if}
			{#if summary.rx_rate_bps != null && summary.tx_rate_bps != null}
				<div class="rate tile-more-h">
					<span>↓ {formatBitRate(summary.rx_rate_bps)}</span>
					<span>↑ {formatBitRate(summary.tx_rate_bps)}</span>
				</div>
			{/if}
			{#if healthParts.length}
				<div class="muted tile-more-h">{healthParts.join(' · ')}</div>
			{/if}
			{#if infoParts.length}
				<div class="muted small tile-more-wh">{infoParts.join(' · ')}</div>
			{/if}
		</div>
	{/if}
</TileCard>

<style>
	.title {
		font-size: 1rem;
		font-weight: 600;
		color: var(--color-text-muted);
		margin: 0 0 0.35rem;
	}

	.hint {
		color: var(--color-text-muted);
	}

	.stats {
		display: flex;
		flex-direction: column;
		gap: 0.2rem;
		font-size: 0.9rem;
	}

	.wan {
		display: flex;
		align-items: center;
		gap: 0.4rem;
	}

	.clients,
	.muted {
		color: var(--color-text-muted);
	}

	.ip {
		margin-left: auto;
		font-variant-numeric: tabular-nums;
	}

	.small {
		font-size: 0.8rem;
	}

	.chips {
		list-style: none;
		margin: 0.15rem 0 0;
		padding: 0;
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem;
		font-size: 0.75rem;
	}

	.chips li {
		padding: 0.1rem 0.45rem;
		border-radius: 999px;
		background: var(--color-surface-hover);
		color: var(--color-text-muted);
	}

	.chips strong {
		color: var(--color-text);
		margin-left: 0.15rem;
	}

	.rate {
		display: flex;
		gap: 0.75rem;
		margin-top: 0.3rem;
		font-size: 1.05rem;
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}

	.dot {
		width: 0.5rem;
		height: 0.5rem;
		border-radius: 50%;
		background: var(--color-success);
		flex-shrink: 0;
	}

	.dot.down {
		background: var(--color-error);
	}
</style>
