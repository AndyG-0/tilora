<script lang="ts">
	import { pollWidget } from '#lib/polling.js';
	import { api, type SynologySummary } from '#lib/api.js';
	import TileCard from '#lib/components/TileCard.svelte';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { formatBitRate, formatBytes } from '#lib/format.js';
	import { _ } from 'svelte-i18n';

	let { widgetId, refreshIntervalSeconds }: { widgetId: string; refreshIntervalSeconds: number } = $props();

	let summary = $state<SynologySummary | null>(null);

	async function refresh() {
		try {
			summary = await api.widgetSummary<SynologySummary>(widgetId);
		} catch {
			// keep showing the last known value on a failed poll
		}
	}

	pollWidget(refresh, () => refreshIntervalSeconds * 1000);

	const hasUsage = $derived(summary?.cpu_percent != null || summary?.mem_percent != null);
	const hasNet = $derived(summary?.net_rx_bps != null && summary?.net_tx_bps != null);
	const disksHealthy = $derived(!summary?.disk_count || summary.disks_ok === summary.disk_count);
</script>

<TileCard {widgetId}>
	<div class="title">Synology</div>
	{#if !summary}
		<div class="hint">{$_('common.loading')}</div>
	{:else if !summary.connected}
		<div class="hint">{$_('common.not_connected')}</div>
	{:else if summary.error}
		<TileError error={summaryError(summary)!} />
	{:else if summary.volumes.length === 0}
		<div class="hint">{$_('synology.tile.no_volumes')}</div>
	{:else}
		<ul class="volumes">
			{#each summary.volumes as volume (volume.name)}
				<li>
					<div class="row">
						<span class="dot" class:warn={volume.status !== 'normal'}></span>
						<span class="name">{volume.name}</span>
						{#if volume.total_bytes}
							<span class="size tile-more-w">
								{formatBytes(volume.used_bytes ?? 0)} / {formatBytes(volume.total_bytes)}
							</span>
						{/if}
						<span class="percent">{volume.used_percent}%</span>
					</div>
					<div class="bar" aria-hidden="true">
						<span
							class="fill"
							class:high={volume.used_percent >= 85}
							style:width="{Math.min(100, volume.used_percent)}%"
						></span>
					</div>
				</li>
			{/each}
		</ul>
		{#if summary.disk_count}
			<div class="line" class:warn-text={!disksHealthy}>
				{$_('synology.tile.disks', { values: { ok: summary.disks_ok ?? 0, count: summary.disk_count } })}
				{#if summary.max_disk_temp_celsius != null}
					<span class="muted">
						· {$_('synology.tile.disk_temp', { values: { temp: summary.max_disk_temp_celsius } })}
					</span>
				{/if}
			</div>
		{/if}
		{#if hasUsage}
			<div class="usage tile-more-h">
				{#each [{ label: $_('synology.tile.cpu'), value: summary.cpu_percent }, { label: $_('synology.tile.ram'), value: summary.mem_percent }] as metric (metric.label)}
					{#if metric.value != null}
						<div class="metric">
							<span class="metric-label">{metric.label}</span>
							<div class="bar" aria-hidden="true">
								<span class="fill" class:high={metric.value >= 85} style:width="{Math.min(100, metric.value)}%"></span>
							</div>
							<span class="metric-value">{Math.round(metric.value)}%</span>
						</div>
					{/if}
				{/each}
			</div>
		{/if}
		{#if hasNet}
			<div class="line muted tile-more-h">
				{$_('synology.tile.net')}: ↓ {formatBitRate(summary.net_rx_bps ?? 0)} · ↑ {formatBitRate(
					summary.net_tx_bps ?? 0,
				)}
			</div>
		{/if}
		{#if summary.model || summary.uptime}
			<div class="line muted tile-more-wh">
				{[
					summary.model,
					summary.uptime ? $_('synology.tile.uptime', { values: { uptime: summary.uptime } }) : null,
					summary.temperature_celsius != null ? `${summary.temperature_celsius}°C` : null,
				]
					.filter(Boolean)
					.join(' · ')}
			</div>
		{/if}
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

	.volumes {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 0.2rem;
		font-size: 0.9rem;
	}

	.volumes li {
		display: flex;
		flex-direction: column;
		gap: 0.15rem;
	}

	.row {
		display: flex;
		align-items: center;
		gap: 0.4rem;
		min-width: 0;
	}

	.size {
		color: var(--color-text-muted);
		font-size: 0.8rem;
		white-space: nowrap;
	}

	.bar {
		flex: 1;
		height: 0.3rem;
		border-radius: 999px;
		background: var(--color-border);
		overflow: hidden;
	}

	.fill {
		display: block;
		height: 100%;
		background: var(--color-accent, var(--color-success));
		border-radius: inherit;
	}

	.fill.high {
		background: var(--color-warning);
	}

	.line {
		margin-top: 0.4rem;
		font-size: 0.85rem;
	}

	.muted {
		color: var(--color-text-muted);
	}

	.warn-text {
		color: var(--color-warning);
	}

	.usage {
		margin-top: 0.4rem;
		display: flex;
		flex-direction: column;
		gap: 0.25rem;
		font-size: 0.85rem;
	}

	.metric {
		display: flex;
		align-items: center;
		gap: 0.5rem;
	}

	.metric-label {
		width: 2.5rem;
		color: var(--color-text-muted);
	}

	.metric-value {
		width: 2.5rem;
		text-align: right;
	}

	.name {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.size {
		margin-left: auto;
	}

	.size + .percent {
		margin-left: 0.4rem;
	}

	.percent {
		margin-left: auto;
		color: var(--color-text-muted);
	}

	.dot {
		width: 0.5rem;
		height: 0.5rem;
		border-radius: 50%;
		background: var(--color-success);
		flex-shrink: 0;
	}

	.dot.warn {
		background: var(--color-warning);
	}
</style>
