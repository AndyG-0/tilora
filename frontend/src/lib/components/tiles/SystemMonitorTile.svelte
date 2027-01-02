<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api, type SystemMonitorSummary } from '#lib/api.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import { _ } from 'svelte-i18n';
	import { formatDuration } from '#lib/format.js';

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<SystemMonitorSummary | null>(null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<SystemMonitorSummary>(widgetId);
		} catch {
			// keep showing the last known value on a failed poll
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);

	const footer = $derived(
		summary
			? [
					summary.load_1m != null
						? $_('system_monitor.tile.load', { values: { load: summary.load_1m.toFixed(2) } })
						: null,
					summary.cpu_count ? $_('system_monitor.tile.cores', { values: { count: summary.cpu_count } }) : null,
					summary.uptime_seconds != null
						? $_('system_monitor.tile.uptime', { values: { uptime: formatDuration(summary.uptime_seconds) } })
						: null,
				].filter((part): part is string => part !== null)
			: [],
	);
</script>

<TileCard {widgetId}>
	{#if !summary}
		<div class="status">{$_('system_monitor.tile.loading')}</div>
	{:else}
		<div class="title">{summary.hostname}</div>
		<div class="stats">
			<div class="stat">
				<div class="value">{Math.round(summary.cpu_percent)}%</div>
				<div class="label">{$_('system_monitor.tile.cpu')}</div>
			</div>
			<div class="stat">
				<div class="value">{Math.round(summary.memory_percent)}%</div>
				<div class="label">{$_('system_monitor.tile.ram')}</div>
				{#if summary.memory_total_gb}
					<div class="sub tile-more-w">
						{$_('system_monitor.tile.used_of', {
							values: { used: summary.memory_used_gb, total: summary.memory_total_gb },
						})}
					</div>
				{/if}
			</div>
			<div class="stat">
				<div class="value">{Math.round(summary.disk_percent)}%</div>
				<div class="label">{$_('system_monitor.tile.disk')}</div>
				{#if summary.disk_total_gb}
					<div class="sub tile-more-w">
						{$_('system_monitor.tile.used_of', {
							values: { used: summary.disk_used_gb, total: summary.disk_total_gb },
						})}
					</div>
				{/if}
			</div>
		</div>
		{#if footer.length}
			<div class="footer tile-more-w">{footer.join(' · ')}</div>
		{/if}
	{/if}
</TileCard>

<style>
	.title {
		font-size: 1rem;
		font-weight: 600;
		color: var(--color-text-muted);
		margin-bottom: 0.5rem;
	}

	.stats {
		display: flex;
		gap: 1.5rem;
	}

	.value {
		font-size: 1.6rem;
		font-weight: 600;
		line-height: 1.1;
	}

	.label {
		color: var(--color-text-muted);
		font-size: 0.8rem;
	}

	.sub {
		color: var(--color-text-muted);
		font-size: 0.75rem;
		white-space: nowrap;
	}

	.footer {
		margin-top: 0.6rem;
		color: var(--color-text-muted);
		font-size: 0.8rem;
	}

	.status {
		color: var(--color-text-muted);
	}
</style>
