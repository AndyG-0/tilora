<script lang="ts">
	import type { SpaceWatchDetail } from '#lib/api.js';
	import TileError from '#lib/components/tiles/TileError.svelte';
	import AsteroidRadar from '#lib/components/space/AsteroidRadar.svelte';
	import { summaryError } from '#lib/tileErrors.js';
	import { _, locale } from 'svelte-i18n';

	let { data }: { data: SpaceWatchDetail } = $props();

	const sourceError = $derived(summaryError(data));
	const weather = $derived(data.space_weather);

	// Shared with the radar: picking a dot highlights its row and vice versa.
	let selectedId = $state<string | null>(null);
	let tableBody = $state<HTMLTableSectionElement | null>(null);

	$effect(() => {
		const id = selectedId;
		if (!id || !tableBody) return;
		const row = [...tableBody.rows].find((r) => r.dataset.id === id);
		row?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
	});

	function pickRow(event: MouseEvent, id: string) {
		// The name links out to JPL; don't treat that click as a selection.
		if ((event.target as Element).closest('a')) return;
		selectedId = selectedId === id ? null : id;
	}

	function when(iso: string | null): string {
		if (!iso) return '—';
		const d = new Date(iso);
		if (Number.isNaN(d.getTime())) return iso;
		return d.toLocaleString($locale ?? undefined, {
			weekday: 'short',
			month: 'short',
			day: 'numeric',
			hour: 'numeric',
			minute: '2-digit',
		});
	}

	function km(value: number | null): string {
		return value == null ? '—' : Math.round(value).toLocaleString($locale ?? undefined);
	}
</script>

<h1>{data.title || $_('space_watch.tile.title')}</h1>

{#if sourceError}
	<TileError error={sourceError} />
{:else}
	<section class="asteroids">
		<h2>{$_('space_watch.detail.asteroids_heading')}</h2>
		{#if data.asteroids_error}
			<TileError error={{ code: 'upstream_error', message: data.asteroids_error }} compact />
		{:else if data.asteroids.length}
			<div class="radar-large">
				<AsteroidRadar asteroids={data.asteroids} bind:selectedId />
			</div>
			<div class="table-wrap">
				<table>
					<thead>
						<tr>
							<th>{$_('space_watch.detail.name')}</th>
							<th>{$_('space_watch.detail.closest_approach')}</th>
							<th class="num">{$_('space_watch.detail.distance_ld')}</th>
							<th class="num">{$_('space_watch.detail.distance_km')}</th>
							<th class="num">{$_('space_watch.detail.speed')}</th>
							<th class="num">{$_('space_watch.detail.size')}</th>
						</tr>
					</thead>
					<tbody bind:this={tableBody}>
						{#each data.asteroids as a (a.id)}
							<tr
								class:hazardous={a.hazardous}
								class:selected={a.id === selectedId}
								data-id={a.id}
								aria-selected={a.id === selectedId}
								onclick={(e) => pickRow(e, a.id)}
							>
								<td>
									{#if a.jpl_url}
										<a href={a.jpl_url} target="_blank" rel="noopener noreferrer">{a.name}</a>
									{:else}
										{a.name}
									{/if}
									{#if a.hazardous}
										<span class="badge">{$_('space_watch.detail.hazardous')}</span>
									{/if}
								</td>
								<td>{when(a.close_approach_at)}</td>
								<td class="num">{a.miss_lunar.toFixed(2)}</td>
								<td class="num">{km(a.miss_km)}</td>
								<td class="num">{a.velocity_kps != null ? `${a.velocity_kps.toFixed(1)} km/s` : '—'}</td>
								<td class="num">
									{a.diameter_m_min != null && a.diameter_m_max != null
										? `${Math.round(a.diameter_m_min)}–${Math.round(a.diameter_m_max)} m`
										: '—'}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="hint">{$_('space_watch.detail.hazardous_hint')}</p>
		{:else}
			<p class="hint">{$_('space_watch.tile.no_asteroids')}</p>
		{/if}
	</section>

	<section>
		<h2>{$_('space_watch.detail.weather_heading', { values: { days: weather?.days ?? 7 } })}</h2>
		{#if data.space_weather_error}
			<TileError error={{ code: 'upstream_error', message: data.space_weather_error }} compact />
		{:else}
			{#if weather}
				<p class="hint">
					{weather.quiet ? $_('space_watch.detail.quiet_week') : $_('space_watch.detail.active_week')}
				</p>
			{/if}

			<h3>{$_('space_watch.detail.flares')}</h3>
			{#if data.flares.length}
				<ul class="events">
					{#each data.flares as flare, i (i)}
						<li>
							<strong>{flare.class_type ?? '?'}</strong>
							<span>{when(flare.peak_at)}</span>
							{#if flare.source_location}<span class="muted">{flare.source_location}</span>{/if}
							{#if flare.link}<a href={flare.link} target="_blank" rel="noopener noreferrer">DONKI</a>{/if}
						</li>
					{/each}
				</ul>
			{:else}
				<p class="hint">{$_('space_watch.detail.none')}</p>
			{/if}

			<h3>{$_('space_watch.detail.cmes')}</h3>
			{#if data.cmes.length}
				<ul class="events">
					{#each data.cmes as cme, i (i)}
						<li>
							<span>{when(cme.start_at)}</span>
							{#if cme.speed_kps != null}<strong>{Math.round(cme.speed_kps)} km/s</strong>{/if}
							{#if cme.source_location}<span class="muted">{cme.source_location}</span>{/if}
							{#if cme.link}<a href={cme.link} target="_blank" rel="noopener noreferrer">DONKI</a>{/if}
						</li>
					{/each}
				</ul>
			{:else}
				<p class="hint">{$_('space_watch.detail.none')}</p>
			{/if}

			<h3>{$_('space_watch.detail.storms')}</h3>
			{#if data.storms.length}
				<ul class="events">
					{#each data.storms as storm, i (i)}
						<li>
							<span>{when(storm.start_at)}</span>
							<strong>Kp {storm.max_kp != null ? storm.max_kp.toFixed(1) : '?'}</strong>
							{#if storm.g_scale}<span class="badge">{storm.g_scale}</span>{/if}
							{#if storm.link}<a href={storm.link} target="_blank" rel="noopener noreferrer">DONKI</a>{/if}
						</li>
					{/each}
				</ul>
			{:else}
				<p class="hint">{$_('space_watch.detail.none')}</p>
			{/if}
		{/if}
	</section>

	{#if data.notifications.length}
		<section>
			<h2>{$_('space_watch.detail.notifications')}</h2>
			<ul class="notes">
				{#each data.notifications as note, i (i)}
					<li>
						<div class="note-head">
							<span class="badge">{note.type ?? ''}</span>
							<span class="muted">{when(note.issued_at)}</span>
							{#if note.url}<a href={note.url} target="_blank" rel="noopener noreferrer">DONKI</a>{/if}
						</div>
						<p>{note.summary}</p>
					</li>
				{/each}
			</ul>
		</section>
	{/if}
{/if}

<style>
	section {
		margin-bottom: 1.5rem;
	}

	.radar-large {
		height: min(60vh, 26rem);
		margin-bottom: 1rem;
	}

	.table-wrap {
		overflow-x: auto;
	}

	table {
		width: 100%;
		border-collapse: collapse;
		font-size: 0.9rem;
	}

	th,
	td {
		padding: 0.35rem 0.5rem;
		border-bottom: 1px solid var(--color-border);
		text-align: left;
		white-space: nowrap;
	}

	th {
		color: var(--color-text-muted);
		font-weight: 500;
	}

	.num {
		text-align: right;
		font-variant-numeric: tabular-nums;
	}

	tbody tr {
		cursor: pointer;
	}

	tbody tr:hover td {
		background: var(--color-surface-hover);
	}

	tr.selected td {
		background: color-mix(in srgb, var(--color-accent) 16%, transparent);
	}

	tr.selected td:first-child {
		box-shadow: inset 3px 0 0 var(--color-accent);
	}

	tr.hazardous td:first-child {
		color: var(--color-error);
	}

	.badge {
		display: inline-block;
		margin-left: 0.35rem;
		padding: 0 0.4rem;
		border-radius: 999px;
		font-size: 0.7rem;
		border: 1px solid currentColor;
	}

	.events,
	.notes {
		list-style: none;
		padding: 0;
		margin: 0 0 0.75rem;
		display: flex;
		flex-direction: column;
		gap: 0.3rem;
	}

	.events li {
		display: flex;
		gap: 0.6rem;
		align-items: baseline;
		flex-wrap: wrap;
	}

	.notes li p {
		margin: 0.2rem 0 0.5rem;
	}

	.note-head {
		display: flex;
		gap: 0.6rem;
		align-items: baseline;
	}

	.note-head .badge {
		margin-left: 0;
	}

	.muted,
	.hint {
		color: var(--color-text-muted);
	}

	.hint {
		font-size: 0.85rem;
	}

	h3 {
		font-size: 0.95rem;
		margin: 0.75rem 0 0.35rem;
	}
</style>
