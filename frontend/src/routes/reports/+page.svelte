<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import {
		api,
		type TileReportResponse,
		type TileReportItem,
		type TileDuplicateGroup,
		type HouseholdUser,
		type TabMeta,
		type WidgetLayout,
	} from '#lib/api.js';
	import { user } from '#lib/stores/user.js';
	import { _, locale } from 'svelte-i18n';

	const TYPE_ICONS: Record<string, string> = {
		weather: '☀️',
		ai_insights: '✨',
		photos: '🖼️',
		movies: '🎬',
		discord: '💬',
		clock: '🕒',
		date: '📅',
		message: '📝',
		rss: '📰',
		bookmarks: '🔖',
		alert: '⚠️',
		calendar: '📆',
		jellyfin: '🍿',
		hdhomerun: '📺',
		pihole: '🛡️',
		game2048: '🔢',
		wordle: '🔤',
		system_monitor: '💻',
		container: '📦',
		docker: '🐳',
		podman: '🦭',
		synology: '💽',
		asus_router: '📶',
		sports: '⚽',
		steam: '🎮',
		bf6: '🎯',
		goodreads: '📚',
		qbittorrent: '⬇️',
		speedtest: '⚡',
		chores: '📋',
		shopping: '🛒',
		nasa_apod: '🚀',
		space_watch: '☄️',
		epic_earth: '🌍',
		flights: '✈️',
	};

	let report = $state<TileReportResponse | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);

	// Filters
	let searchQuery = $state('');
	let selectedTab = $state('all');
	let selectedSource = $state('all');
	let selectedScope = $state('all');
	let selectedOwner = $state('all');

	// Admin-only data
	let householdUsers = $state<HouseholdUser[]>([]);
	let householdUsersInitialized = false;

	// Add Tile Modal State (admin-only)
	let addModalOpen = $state(false);
	let addWidgetTypeOptions = $state<
		{ type: string; name: string; default_layout: { colSpan: number; rowSpan: number } }[]
	>([]);
	let addTabOptions = $state<TabMeta[]>([]);
	let addSelectedType = $state('');
	let addSelectedTab = $state('');
	let addSelectedOwner = $state('');
	let addSaving = $state(false);
	let addError = $state<string | null>(null);

	// Rename Modal State
	let renameModalOpen = $state(false);
	let renamingTile = $state<TileReportItem | null>(null);
	let renameInput = $state('');
	let renameSaving = $state(false);
	let renameError = $state<string | null>(null);

	// Duplicate grouping
	let groupDuplicates = $state(true);
	let duplicatesOnly = $state(false);
	let dedupeGroup = $state<TileDuplicateGroup | null>(null);
	let dedupeKeepId = $state('');
	let dedupeInProgress = $state(false);
	let dedupeError = $state<string | null>(null);

	// Delete Modal State
	let deleteModalOpen = $state(false);
	let deletingTile = $state<TileReportItem | null>(null);
	let deleteInProgress = $state(false);
	let deleteError = $state<string | null>(null);

	async function loadReport() {
		loading = true;
		error = null;
		try {
			report = await api.tilesReport();
		} catch (err) {
			error = err instanceof Error ? err.message : String(err);
		} finally {
			loading = false;
		}
	}

	// Re-fetch without the loading state, after a change whose server-derived
	// consequences (duplicate groups) aren't worth reconstructing locally.
	async function refreshReportQuietly() {
		try {
			report = await api.tilesReport();
		} catch {
			// Keep the locally patched report; the next manual refresh retries.
		}
	}

	let groupsById = $derived(new Map((report?.duplicate_groups ?? []).map((g) => [g.group_id, g])));
	let tilesById = $derived(new Map((report?.tiles ?? []).map((t) => [t.id, t])));

	onMount(() => {
		loadReport();
	});

	// $user loads asynchronously (see +layout.svelte's gate), so fetch this
	// the first time it's actually available rather than in onMount, which
	// can otherwise race ahead of the layout's loadCurrentUser() and see
	// $user still null on a hard navigation straight to /reports.
	$effect(() => {
		if ($user?.role === 'admin' && !householdUsersInitialized) {
			householdUsersInitialized = true;
			api.listHouseholdUsers().then((users) => (householdUsers = users));
		}
	});

	// Derived filtered tiles
	let filteredTiles = $derived.by(() => {
		if (!report) return [];
		return report.tiles.filter((tile) => {
			if (duplicatesOnly && !tile.duplicate_group_id) return false;
			if (selectedTab !== 'all' && tile.tab_id !== selectedTab) return false;
			if (selectedSource !== 'all' && tile.source !== selectedSource) return false;
			if (selectedScope !== 'all' && tile.settings_scope !== selectedScope) return false;
			if (selectedOwner === 'unowned' && tile.owner_user_id !== null) return false;
			if (selectedOwner !== 'all' && selectedOwner !== 'unowned' && tile.owner_user_id !== selectedOwner) return false;
			if (searchQuery.trim()) {
				const query = searchQuery.trim().toLowerCase();
				const matchName = tile.name.toLowerCase().includes(query);
				const matchCustom = (tile.custom_name ?? '').toLowerCase().includes(query);
				const matchType = tile.type.toLowerCase().includes(query);
				const matchTypeName = tile.type_name.toLowerCase().includes(query);
				const matchId = tile.id.toLowerCase().includes(query);
				const matchTab = tile.tab_name.toLowerCase().includes(query);
				const matchOwnerUser = (tile.owner_user_name ?? '').toLowerCase().includes(query);
				if (!matchName && !matchCustom && !matchType && !matchTypeName && !matchId && !matchTab && !matchOwnerUser) {
					return false;
				}
			}
			return true;
		});
	});

	type ListItem =
		{ kind: 'tile'; tile: TileReportItem } | { kind: 'group'; group: TileDuplicateGroup; tiles: TileReportItem[] };

	// The filtered tiles, with each duplicate group's visible members pulled
	// together at the position of its first member (in the group's own
	// keep-first order) when grouping is on.
	let listItems = $derived.by((): ListItem[] => {
		if (!groupDuplicates) return filteredTiles.map((tile) => ({ kind: 'tile', tile }));
		const visible = new Set(filteredTiles.map((t) => t.id));
		const emitted = new Set<string>();
		const items: ListItem[] = [];
		for (const tile of filteredTiles) {
			const group = tile.duplicate_group_id ? groupsById.get(tile.duplicate_group_id) : undefined;
			if (!group) {
				items.push({ kind: 'tile', tile });
				continue;
			}
			if (emitted.has(group.group_id)) continue;
			emitted.add(group.group_id);
			const members = group.tile_ids
				.filter((id) => visible.has(id))
				.map((id) => tilesById.get(id))
				.filter((t): t is TileReportItem => t !== undefined);
			items.push({ kind: 'group', group, tiles: members });
		}
		return items;
	});

	function openDedupeModal(group: TileDuplicateGroup) {
		dedupeGroup = group;
		dedupeKeepId = group.suggested_keep_id;
		dedupeError = null;
	}

	function closeDedupeModal() {
		dedupeGroup = null;
		dedupeError = null;
	}

	async function handleConfirmDedupe() {
		if (!dedupeGroup || !dedupeKeepId) return;
		dedupeInProgress = true;
		dedupeError = null;
		try {
			const removeIds = dedupeGroup.tile_ids.filter((id) => id !== dedupeKeepId);
			const res = await api.removeDuplicates(dedupeKeepId, removeIds);
			const failed = Object.entries(res.results).filter(([, status]) => status === 'forbidden');
			await loadReport();
			if (failed.length > 0) {
				dedupeError = $_('reports.duplicates.some_forbidden', { values: { count: failed.length } });
				return;
			}
			closeDedupeModal();
		} catch (err) {
			dedupeError = err instanceof Error ? err.message : String(err);
		} finally {
			dedupeInProgress = false;
		}
	}

	// Available tabs for filter dropdown
	let availableTabs = $derived.by(() => {
		if (!report) return [];
		const map = new Map<string, string>();
		for (const t of report.tiles) {
			map.set(t.tab_id, t.tab_name);
		}
		return Array.from(map.entries()).map(([id, name]) => ({ id, name }));
	});

	function openRenameModal(tile: TileReportItem) {
		renamingTile = tile;
		renameInput = tile.custom_name ?? tile.name;
		renameError = null;
		renameModalOpen = true;
	}

	function closeRenameModal() {
		renameModalOpen = false;
		renamingTile = null;
		renameInput = '';
		renameError = null;
	}

	async function handleSaveRename(restoreDefault: boolean = false) {
		if (!renamingTile) return;
		renameSaving = true;
		renameError = null;
		const nameToSave = restoreDefault ? '' : renameInput.trim();

		try {
			const res = await api.renameWidget(renamingTile.id, nameToSave);
			if (report) {
				const updatedTiles = report.tiles.map((t) => {
					if (t.id === renamingTile!.id) {
						const hasCustom = Boolean(nameToSave);
						return {
							...t,
							name: res.name,
							custom_name: hasCustom ? nameToSave : null,
							has_custom_name: hasCustom,
						};
					}
					return t;
				});
				const customNamedCount = updatedTiles.filter((t) => t.has_custom_name).length;
				report = {
					...report,
					summary: {
						...report.summary,
						custom_named_tiles: customNamedCount,
					},
					tiles: updatedTiles,
				};
			}
			closeRenameModal();
		} catch (err) {
			renameError = err instanceof Error ? err.message : String(err);
		} finally {
			renameSaving = false;
		}
	}

	function openDeleteModal(tile: TileReportItem) {
		deletingTile = tile;
		deleteError = null;
		deleteModalOpen = true;
	}

	function closeDeleteModal() {
		deleteModalOpen = false;
		deletingTile = null;
		deleteError = null;
	}

	async function handleConfirmDelete() {
		if (!deletingTile) return;
		deleteInProgress = true;
		deleteError = null;

		try {
			const res = await api.removeWidget(deletingTile.id);
			if (report) {
				if (res.status === 'hidden') {
					// Shared widget was hidden for this user, on every device
					const updatedTiles = report.tiles.map((t) => (t.id === deletingTile!.id ? { ...t, is_hidden: true } : t));
					const hiddenCount = updatedTiles.filter((t) => t.is_hidden).length;
					report = {
						...report,
						summary: {
							...report.summary,
							hidden_tiles: hiddenCount,
						},
						tiles: updatedTiles,
					};
				} else {
					// Custom widget was deleted
					const updatedTiles = report.tiles.filter((t) => t.id !== deletingTile!.id);
					report = {
						...report,
						summary: {
							...report.summary,
							total_tiles: updatedTiles.length,
							custom_tiles: updatedTiles.filter((t) => t.source === 'custom').length,
							custom_named_tiles: updatedTiles.filter((t) => t.has_custom_name).length,
							hidden_tiles: updatedTiles.filter((t) => t.is_hidden).length,
						},
						tiles: updatedTiles,
					};
				}
			}
			closeDeleteModal();
			if (report?.duplicate_groups?.length) void refreshReportQuietly();
		} catch (err) {
			deleteError = err instanceof Error ? err.message : String(err);
		} finally {
			deleteInProgress = false;
		}
	}

	function clearFilters() {
		searchQuery = '';
		selectedTab = 'all';
		selectedSource = 'all';
		selectedScope = 'all';
		selectedOwner = 'all';
		duplicatesOnly = false;
	}

	async function openAddModal() {
		addError = null;
		addSelectedType = '';
		addSelectedOwner = $user?.id ?? '';
		addModalOpen = true;
		const [types, tabs] = await Promise.all([api.widgetTypes(), api.tabs()]);
		addWidgetTypeOptions = types;
		addTabOptions = tabs;
		addSelectedTab = tabs[0]?.id ?? '';
	}

	function closeAddModal() {
		addModalOpen = false;
	}

	async function handleAddTile() {
		if (!addSelectedType || !addSelectedTab) return;
		addSaving = true;
		addError = null;

		try {
			const option = addWidgetTypeOptions.find((o) => o.type === addSelectedType);
			if (!option) throw new Error('Unknown widget type');
			const tabTiles = (report?.tiles ?? []).filter((t) => t.tab_id === addSelectedTab);
			// Best-effort default placement (appended below existing tiles in
			// this tab) — not authoritative; the grid can be repositioned
			// afterward from the main dashboard's drag-to-rearrange.
			const maxRow = Math.max(0, ...tabTiles.map((t) => t.layout.row + t.layout.rowSpan - 1));
			const layout: WidgetLayout = { col: 1, row: maxRow + 1, ...option.default_layout };
			const ownerParam = addSelectedOwner && addSelectedOwner !== $user?.id ? addSelectedOwner : undefined;
			await api.addWidget(addSelectedType, layout, addSelectedTab, ownerParam);
			closeAddModal();
			// Refetch rather than local-patch: the server derives type_name,
			// size_description, owner labels, and stats that aren't cheap to
			// reconstruct client-side.
			await loadReport();
		} catch (err) {
			addError = err instanceof Error ? err.message : String(err);
		} finally {
			addSaving = false;
		}
	}

	// Health timestamps are epoch seconds from the backend.
	function timeAgo(epochSeconds: number): string {
		const seconds = Math.round(epochSeconds - Date.now() / 1000);
		const fmt = new Intl.RelativeTimeFormat($locale ?? undefined, { numeric: 'auto' });
		const abs = Math.abs(seconds);
		if (abs < 60) return fmt.format(seconds, 'second');
		if (abs < 3600) return fmt.format(Math.round(seconds / 60), 'minute');
		if (abs < 86400) return fmt.format(Math.round(seconds / 3600), 'hour');
		return fmt.format(Math.round(seconds / 86400), 'day');
	}
</script>

<svelte:head>
	<title>{$_('reports.title')} · Tilora</title>
</svelte:head>

{#snippet tileCard(tile: TileReportItem)}
	<article class="tile-row-card" class:is-hidden={tile.is_hidden}>
		<div class="card-main">
			<div class="tile-icon-badge" aria-hidden="true">
				{TYPE_ICONS[tile.type] ?? '🧩'}
			</div>

			<div class="tile-details">
				<div class="title-line">
					<h2 class="tile-name">{tile.name}</h2>
					{#if tile.has_custom_name}
						<span class="pill-badge custom-name-pill" title="Custom user-assigned name">
							{$_('reports.badge_custom_name')}
						</span>
					{/if}
					{#if tile.is_hidden}
						<span class="pill-badge hidden-pill">
							{$_('reports.badge_hidden')}
						</span>
					{/if}
					<span class="pill-badge source-pill" class:custom={tile.source === 'custom'}>
						{tile.source === 'custom' ? $_('reports.badge_custom') : $_('reports.badge_builtin')}
					</span>
				</div>

				<div class="meta-row">
					<span class="meta-item id-item">
						<span class="meta-label">ID:</span>
						<code>{tile.id}</code>
					</span>
					<span class="meta-item">
						<span class="meta-label">Type:</span>
						<strong>{tile.type_name}</strong>
					</span>
					<span class="meta-item">
						<span class="meta-label">Tab:</span>
						<span class="tab-chip">🏷️ {tile.tab_name}</span>
					</span>
					<span class="meta-item">
						<span class="meta-label">Size:</span>
						<span
							class="size-chip"
							title="Grid layout: col {tile.layout.col}, row {tile.layout.row}, {tile.layout.colSpan} cols × {tile
								.layout.rowSpan} rows"
						>
							📐 {tile.size_description}
						</span>
					</span>
					<span class="meta-item">
						<span class="meta-label">Scope:</span>
						<span>{tile.settings_scope === 'network' ? '🌐 Shared' : '🔒 Personal'}</span>
					</span>
					{#if tile.owner_user_name && tile.source === 'custom'}
						<span class="meta-item">
							<span class="meta-label">Created by:</span>
							<span>👤 {tile.owner_user_name}</span>
						</span>
					{/if}
				</div>

				{#if tile.health}
					<div class="health-row" class:failing={tile.health.status === 'error'}>
						<span class="meta-label">{$_('reports.health_label')}</span>
						<span class="health-dot" aria-hidden="true"></span>
						<strong>
							{tile.health.status === 'ok' ? $_('reports.health_ok') : $_('reports.health_error')}
						</strong>
						{#if tile.health.status === 'error'}
							<span class="health-meta">
								· {$_('reports.health_failures', { values: { count: tile.health.consecutive_failures } })}
								{#if tile.health.last_error_at}· {timeAgo(tile.health.last_error_at)}{/if}
								{#if tile.health.last_ok_at}
									· {$_('reports.health_last_ok', { values: { when: timeAgo(tile.health.last_ok_at) } })}
								{/if}
							</span>
							{#if tile.health.last_error}
								<code class="health-error">{tile.health.last_error}</code>
							{/if}
						{/if}
					</div>
				{/if}

				<!-- Database Statistics & Details -->
				<div class="db-details-grid">
					{#if tile.network_integration}
						<span class="db-stat-tag integration-tag">
							🔗 Integration: {tile.network_integration}
						</span>
					{/if}
					{#if tile.type === 'chores'}
						<span class="db-stat-tag stat-count-tag">
							📋 {$_('reports.stat_chores', {
								values: { active: tile.stats.chores_active, total: tile.stats.chores_total },
							})}
						</span>
					{/if}
					{#if tile.type === 'shopping'}
						<span class="db-stat-tag stat-count-tag">
							🛒 {$_('reports.stat_shopping', {
								values: { active: tile.stats.shopping_active, total: tile.stats.shopping_total },
							})}
						</span>
					{/if}
					{#if tile.stats.alerts_active > 0}
						<span class="db-stat-tag alert-tag">
							⚠️ {$_('reports.stat_alerts', { values: { count: tile.stats.alerts_active } })}
						</span>
					{/if}
					{#if tile.stats.photos_count > 0}
						<span class="db-stat-tag photo-tag">
							🖼️ {$_('reports.stat_photos', { values: { count: tile.stats.photos_count } })}
						</span>
					{/if}
					{#if tile.stats.has_custom_settings}
						<span class="db-stat-tag settings-tag">⚙️ {$_('reports.stat_custom_settings')}</span>
					{/if}
					{#if tile.stats.has_user_settings}
						<span class="db-stat-tag user-tag">👤 {$_('reports.stat_user_settings')}</span>
					{/if}
					{#if tile.stats.has_layout_overrides}
						<span class="db-stat-tag layout-tag">📐 {$_('reports.stat_layout_overrides')}</span>
					{/if}
				</div>
			</div>
		</div>

		<!-- Action Buttons -->
		<div class="card-actions">
			<button
				class="action-btn rename-btn"
				onclick={() => openRenameModal(tile)}
				aria-label="{$_('reports.action_rename')} {tile.name}"
			>
				<span class="btn-icon">✏</span>
				<span>{$_('reports.action_rename')}</span>
			</button>
			<button
				class="action-btn delete-btn"
				onclick={() => openDeleteModal(tile)}
				aria-label="{tile.source === 'custom' ? $_('reports.action_delete') : $_('reports.action_hide')} {tile.name}"
			>
				<span class="btn-icon">🗑</span>
				<span>{tile.source === 'custom' ? $_('reports.action_delete') : $_('reports.action_hide')}</span>
			</button>
		</div>
	</article>
{/snippet}

<div class="report-container">
	<!-- Top Navigation Header -->
	<header class="report-header">
		<div class="header-left">
			<button class="back-button" onclick={() => goto('/')} aria-label={$_('reports.back_to_dashboard')}>
				<span class="arrow">←</span>
				<span>{$_('reports.back_to_dashboard')}</span>
			</button>
			<div class="header-title-block">
				<h1>{$_('reports.title')}</h1>
				<p class="subtitle">{$_('reports.subtitle')}</p>
			</div>
		</div>
		<div class="header-right">
			{#if $user?.role === 'admin'}
				<button class="add-tile-button" onclick={openAddModal} aria-label={$_('reports.action_add_tile')}>
					<span class="btn-icon">+</span>
					<span>{$_('reports.action_add_tile')}</span>
				</button>
			{/if}
			<button class="refresh-button" onclick={loadReport} disabled={loading} aria-label={$_('reports.refresh')}>
				<span class="refresh-icon" class:spin={loading}>↻</span>
				<span class="refresh-label">{$_('reports.refresh')}</span>
			</button>
		</div>
	</header>

	{#if loading && !report}
		<div class="state-container">
			<div class="spinner"></div>
			<p>{$_('reports.loading')}</p>
		</div>
	{:else if error && !report}
		<div class="state-container error-state">
			<p class="error-msg">{$_('reports.load_error')}</p>
			<p class="error-detail">{error}</p>
			<button class="retry-button" onclick={loadReport}>{$_('reports.refresh')}</button>
		</div>
	{:else if report}
		<!-- Summary Metrics Bar -->
		<section class="summary-grid" aria-label="Summary Statistics">
			<div class="metric-card" title={$_('reports.summary_total_hint')}>
				<span class="metric-label">{$_('reports.summary_total')}</span>
				<span class="metric-value">{report.summary.total_tiles}</span>
			</div>
			<div class="metric-card" title={$_('reports.summary_builtin_hint')}>
				<span class="metric-label">{$_('reports.summary_builtin')}</span>
				<span class="metric-value">{report.summary.builtin_tiles}</span>
			</div>
			<div class="metric-card" title={$_('reports.summary_custom_hint')}>
				<span class="metric-label">{$_('reports.summary_custom')}</span>
				<span class="metric-value">{report.summary.custom_tiles}</span>
			</div>
			<div class="metric-card" title={$_('reports.summary_custom_named_hint')}>
				<span class="metric-label">{$_('reports.summary_custom_named')}</span>
				<span class="metric-value">{report.summary.custom_named_tiles}</span>
			</div>
			<div class="metric-card" title={$_('reports.summary_hidden_hint')}>
				<span class="metric-label">{$_('reports.summary_hidden')}</span>
				<span class="metric-value">{report.summary.hidden_tiles}</span>
			</div>
			<div class="metric-card" title={$_('reports.summary_tabs_hint')}>
				<span class="metric-label">{$_('reports.summary_tabs')}</span>
				<span class="metric-value">{report.summary.tabs_count}</span>
			</div>
			<button
				type="button"
				class="metric-card metric-button"
				class:has-duplicates={(report.summary.duplicate_groups ?? 0) > 0}
				class:active={duplicatesOnly}
				title={$_('reports.duplicates.summary_hint')}
				aria-pressed={duplicatesOnly}
				onclick={() => (duplicatesOnly = !duplicatesOnly)}
			>
				<span class="metric-label">{$_('reports.duplicates.summary')}</span>
				<span class="metric-value">{report.summary.duplicate_groups ?? 0}</span>
			</button>
		</section>

		<!-- Search & Filter Controls -->
		<section class="controls-bar" aria-label="Search and Filter Controls">
			<div class="search-input-wrapper">
				<span class="search-icon">🔍</span>
				<input
					type="search"
					bind:value={searchQuery}
					placeholder={$_('reports.search_placeholder')}
					aria-label={$_('reports.search_placeholder')}
				/>
				{#if searchQuery}
					<button class="clear-search" onclick={() => (searchQuery = '')} aria-label="Clear search">✕</button>
				{/if}
			</div>

			<div class="filters-group">
				<select bind:value={selectedTab} aria-label="Filter by tab">
					<option value="all">{$_('reports.filter_all_tabs')}</option>
					{#each availableTabs as tab (tab.id)}
						<option value={tab.id}>{tab.name}</option>
					{/each}
				</select>

				<select bind:value={selectedSource} aria-label="Filter by source">
					<option value="all">{$_('reports.filter_all_sources')}</option>
					<option value="builtin">{$_('reports.source_builtin')}</option>
					<option value="custom">{$_('reports.source_custom')}</option>
				</select>

				<select bind:value={selectedScope} aria-label="Filter by scope">
					<option value="all">{$_('reports.filter_all_scopes')}</option>
					<option value="network">{$_('reports.scope_network')}</option>
					<option value="personal">{$_('reports.scope_personal')}</option>
				</select>

				{#if $user?.role === 'admin'}
					<select bind:value={selectedOwner} aria-label="Filter by user">
						<option value="all">{$_('reports.filter_all_users')}</option>
						<option value="unowned">{$_('reports.filter_unowned')}</option>
						{#each householdUsers as u (u.id)}
							<option value={u.id}>{u.name}</option>
						{/each}
					</select>
				{/if}

				<label class="toggle-label">
					<input type="checkbox" bind:checked={groupDuplicates} />
					{$_('reports.duplicates.group_toggle')}
				</label>
			</div>
		</section>

		<!-- Tiles Inventory List -->
		{#if filteredTiles.length === 0}
			<div class="state-container empty-state">
				<p>{$_('reports.no_tiles_found')}</p>
				<button class="retry-button" onclick={clearFilters}>Clear Filters</button>
			</div>
		{:else}
			<section class="tiles-list" aria-label="Tiles inventory">
				{#each listItems as item (item.kind === 'tile' ? item.tile.id : item.group.group_id)}
					{#if item.kind === 'tile'}
						{@render tileCard(item.tile)}
					{:else}
						<div
							class="duplicate-group"
							class:exact={item.group.kind === 'exact'}
							role="group"
							aria-label={$_('reports.duplicates.group_aria', {
								values: { type: item.tiles[0]?.type_name ?? item.group.type },
							})}
						>
							<div class="duplicate-group-header">
								<span class="tile-icon-badge small" aria-hidden="true">{TYPE_ICONS[item.group.type] ?? '🧩'}</span>
								<span class="pill-badge duplicate-pill" class:exact={item.group.kind === 'exact'}>
									{item.group.kind === 'exact'
										? $_('reports.duplicates.exact_badge', { values: { count: item.group.tile_ids.length } })
										: $_('reports.duplicates.likely_badge', { values: { count: item.group.tile_ids.length } })}
								</span>
								<span class="duplicate-group-hint">
									{item.group.kind === 'exact'
										? $_('reports.duplicates.exact_hint')
										: $_('reports.duplicates.likely_hint')}
								</span>
								{#if item.group.kind === 'exact'}
									<button type="button" class="action-btn dedupe-btn" onclick={() => openDedupeModal(item.group)}>
										<span class="btn-icon">🧹</span>
										<span>{$_('reports.duplicates.remove_action')}</span>
									</button>
								{/if}
							</div>
							{#each item.tiles as tile (tile.id)}
								{@render tileCard(tile)}
							{/each}
						</div>
					{/if}
				{/each}
			</section>
		{/if}
	{/if}
</div>

<!-- Rename Modal -->
{#if renameModalOpen && renamingTile}
	<div class="modal-backdrop" role="presentation" onclick={closeRenameModal}>
		<!-- svelte-ignore a11y_click_events_have_key_events -->
		<div
			class="modal-box"
			role="dialog"
			tabindex="-1"
			aria-modal="true"
			aria-labelledby="rename-title"
			onclick={(e) => e.stopPropagation()}
		>
			<h3 id="rename-title">{$_('reports.rename_modal_title')}</h3>
			<p class="modal-hint">{$_('reports.rename_modal_hint')}</p>

			{#if renameError}
				<div class="modal-error" role="alert">{renameError}</div>
			{/if}

			<div class="form-group">
				<label for="rename-input">{$_('reports.rename_input_label')}</label>
				<input
					id="rename-input"
					type="text"
					bind:value={renameInput}
					placeholder={renamingTile.default_name || $_('reports.rename_input_placeholder')}
					maxlength="60"
					onkeydown={(e) => {
						if (e.key === 'Enter') handleSaveRename(false);
						if (e.key === 'Escape') closeRenameModal();
					}}
				/>
			</div>

			<div class="modal-buttons">
				{#if renamingTile.has_custom_name}
					<button
						type="button"
						class="btn secondary-btn"
						onclick={() => handleSaveRename(true)}
						disabled={renameSaving}
					>
						{$_('reports.rename_clear')}
					</button>
				{/if}
				<div class="modal-right-buttons">
					<button type="button" class="btn cancel-btn" onclick={closeRenameModal} disabled={renameSaving}>
						{$_('reports.rename_cancel')}
					</button>
					<button type="button" class="btn confirm-btn" onclick={() => handleSaveRename(false)} disabled={renameSaving}>
						{renameSaving ? $_('reports.rename_saving') : $_('reports.rename_save')}
					</button>
				</div>
			</div>
		</div>
	</div>
{/if}

<!-- Delete / Hide Modal -->
{#if deleteModalOpen && deletingTile}
	<div class="modal-backdrop" role="presentation" onclick={closeDeleteModal}>
		<!-- svelte-ignore a11y_click_events_have_key_events -->
		<div
			class="modal-box"
			role="dialog"
			tabindex="-1"
			aria-modal="true"
			aria-labelledby="delete-title"
			onclick={(e) => e.stopPropagation()}
		>
			<h3 id="delete-title">
				{deletingTile.source === 'custom' ? $_('reports.delete_modal_title') : $_('reports.hide_modal_title')}
			</h3>
			<p class="modal-hint">
				{deletingTile.source === 'custom'
					? $_('reports.delete_modal_text', { values: { name: deletingTile.name } })
					: $_('reports.hide_modal_text', { values: { name: deletingTile.name } })}
			</p>

			{#if deleteError}
				<div class="modal-error" role="alert">{deleteError}</div>
			{/if}

			<div class="modal-buttons modal-right-only">
				<button type="button" class="btn cancel-btn" onclick={closeDeleteModal} disabled={deleteInProgress}>
					{$_('reports.delete_cancel')}
				</button>
				<button type="button" class="btn danger-btn" onclick={handleConfirmDelete} disabled={deleteInProgress}>
					{deleteInProgress
						? $_('reports.delete_in_progress')
						: deletingTile.source === 'custom'
							? $_('reports.delete_confirm')
							: $_('reports.hide_confirm')}
				</button>
			</div>
		</div>
	</div>
{/if}

<!-- Remove Duplicates Modal -->
{#if dedupeGroup}
	<div class="modal-backdrop" role="presentation" onclick={closeDedupeModal}>
		<!-- svelte-ignore a11y_click_events_have_key_events -->
		<div
			class="modal-box"
			role="dialog"
			tabindex="-1"
			aria-modal="true"
			aria-labelledby="dedupe-title"
			onclick={(e) => e.stopPropagation()}
		>
			<h3 id="dedupe-title">{$_('reports.duplicates.modal_title')}</h3>
			<p class="modal-hint">{$_('reports.duplicates.modal_hint')}</p>

			{#if dedupeError}
				<div class="modal-error" role="alert">{dedupeError}</div>
			{/if}

			<fieldset class="keep-list">
				<legend>{$_('reports.duplicates.keep_legend')}</legend>
				{#each dedupeGroup.tile_ids as id (id)}
					{@const t = tilesById.get(id)}
					{#if t}
						<label class="keep-option" class:selected={dedupeKeepId === id}>
							<input type="radio" name="dedupe-keep" value={id} bind:group={dedupeKeepId} />
							<span class="keep-text">
								<strong>{t.name}</strong>
								<span class="keep-meta">
									<code>{t.id}</code> · 🏷️ {t.tab_name} ·
									{t.source === 'custom' ? $_('reports.badge_custom') : $_('reports.badge_builtin')}
									{#if t.source === 'custom'}· 👤 {t.owner_user_name}{/if}
									{#if id === dedupeGroup.suggested_keep_id}· {$_('reports.duplicates.suggested')}{/if}
								</span>
							</span>
							<span class="keep-outcome">
								{dedupeKeepId === id
									? $_('reports.duplicates.outcome_keep')
									: t.source === 'custom'
										? $_('reports.duplicates.outcome_delete')
										: $_('reports.duplicates.outcome_hide')}
							</span>
						</label>
					{/if}
				{/each}
			</fieldset>
			<p class="modal-hint small">{$_('reports.duplicates.hide_note')}</p>

			<div class="modal-buttons modal-right-only">
				<button type="button" class="btn cancel-btn" onclick={closeDedupeModal} disabled={dedupeInProgress}>
					{$_('reports.delete_cancel')}
				</button>
				<button type="button" class="btn danger-btn" onclick={handleConfirmDedupe} disabled={dedupeInProgress}>
					{dedupeInProgress
						? $_('reports.delete_in_progress')
						: $_('reports.duplicates.confirm', { values: { count: dedupeGroup.tile_ids.length - 1 } })}
				</button>
			</div>
		</div>
	</div>
{/if}

<!-- Add Tile Modal (admin-only) -->
{#if addModalOpen}
	<div class="modal-backdrop" role="presentation" onclick={closeAddModal}>
		<!-- svelte-ignore a11y_click_events_have_key_events -->
		<div
			class="modal-box"
			role="dialog"
			tabindex="-1"
			aria-modal="true"
			aria-labelledby="add-title"
			onclick={(e) => e.stopPropagation()}
		>
			<h3 id="add-title">{$_('reports.add_modal_title')}</h3>

			{#if addError}
				<div class="modal-error" role="alert">{addError}</div>
			{/if}

			<div class="form-group">
				<label for="add-type">{$_('reports.add_type_label')}</label>
				<select id="add-type" bind:value={addSelectedType}>
					<option value="" disabled>{$_('reports.add_type_placeholder')}</option>
					{#each addWidgetTypeOptions as opt (opt.type)}
						<option value={opt.type}>{opt.name}</option>
					{/each}
				</select>
			</div>

			<div class="form-group">
				<label for="add-tab">{$_('reports.add_tab_label')}</label>
				<select id="add-tab" bind:value={addSelectedTab}>
					{#each addTabOptions as tab (tab.id)}
						<option value={tab.id}>{tab.name}</option>
					{/each}
				</select>
			</div>

			<div class="form-group">
				<label for="add-owner">{$_('reports.add_owner_label')}</label>
				<select id="add-owner" bind:value={addSelectedOwner}>
					<option value={$user?.id}>{$_('reports.add_owner_self')}</option>
					{#each householdUsers.filter((u) => u.id !== $user?.id) as u (u.id)}
						<option value={u.id}>{u.name}</option>
					{/each}
				</select>
			</div>

			<div class="modal-buttons modal-right-only">
				<button type="button" class="btn cancel-btn" onclick={closeAddModal} disabled={addSaving}>
					{$_('reports.add_cancel')}
				</button>
				<button
					type="button"
					class="btn confirm-btn"
					onclick={handleAddTile}
					disabled={addSaving || !addSelectedType || !addSelectedTab}
				>
					{addSaving ? $_('reports.add_saving') : $_('reports.add_confirm')}
				</button>
			</div>
		</div>
	</div>
{/if}

<style>
	.report-container {
		max-width: 1200px;
		margin: 0 auto;
		padding: 1.5rem 1rem 4rem;
		display: flex;
		flex-direction: column;
		gap: 1.5rem;
	}

	/* Header */
	.report-header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 1rem;
		flex-wrap: wrap;
		padding-bottom: 1rem;
		border-bottom: 1px solid var(--color-border);
	}

	.header-left {
		display: flex;
		align-items: center;
		gap: 1.25rem;
		flex-wrap: wrap;
	}

	.header-right {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		flex-wrap: wrap;
	}

	.back-button {
		display: inline-flex;
		align-items: center;
		gap: 0.5rem;
		background: var(--color-surface);
		color: var(--color-text);
		border: 1px solid var(--color-border);
		border-radius: 0.5rem;
		padding: 0.5rem 0.85rem;
		font-size: 0.9rem;
		cursor: pointer;
		transition: background 0.15s ease;
	}

	.back-button:hover {
		background: var(--color-surface-hover);
	}

	.header-title-block h1 {
		margin: 0;
		font-size: 1.5rem;
		font-weight: 700;
		color: var(--color-text);
		letter-spacing: -0.01em;
	}

	.header-title-block .subtitle {
		margin: 0.2rem 0 0;
		font-size: 0.875rem;
		color: var(--color-text-muted);
	}

	.refresh-button {
		display: inline-flex;
		align-items: center;
		gap: 0.4rem;
		background: var(--color-surface);
		color: var(--color-text);
		border: 1px solid var(--color-border);
		border-radius: 0.5rem;
		padding: 0.5rem 0.85rem;
		font-size: 0.9rem;
		cursor: pointer;
		transition: background 0.15s ease;
	}

	.refresh-button:hover:not(:disabled) {
		background: var(--color-surface-hover);
	}

	.add-tile-button {
		display: inline-flex;
		align-items: center;
		gap: 0.4rem;
		background: var(--color-accent);
		color: var(--color-on-accent);
		border: none;
		border-radius: 0.5rem;
		padding: 0.5rem 0.85rem;
		font-size: 0.9rem;
		font-weight: 600;
		cursor: pointer;
		transition: opacity 0.15s ease;
	}

	.add-tile-button:hover {
		opacity: 0.9;
	}

	.refresh-icon.spin {
		display: inline-block;
		animation: spin 1s linear infinite;
	}

	@keyframes spin {
		from {
			transform: rotate(0deg);
		}
		to {
			transform: rotate(360deg);
		}
	}

	/* Summary Metrics */
	.summary-grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
		gap: 0.75rem;
	}

	.metric-card {
		background: var(--color-surface);
		border: 1px solid var(--color-border);
		border-radius: 0.75rem;
		padding: 0.85rem 1rem;
		display: flex;
		flex-direction: column;
		gap: 0.35rem;
		cursor: help;
		transition:
			border-color 0.15s ease,
			transform 0.15s ease;
	}

	.metric-card:hover {
		border-color: var(--color-accent);
	}

	.metric-label {
		font-size: 0.75rem;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--color-text-muted);
	}

	.metric-value {
		font-size: 1.5rem;
		font-weight: 700;
		color: var(--color-accent);
	}

	/* Search & Filters Controls */
	.controls-bar {
		display: flex;
		flex-wrap: wrap;
		gap: 0.75rem;
		align-items: center;
		justify-content: space-between;
	}

	.search-input-wrapper {
		position: relative;
		flex: 1 1 280px;
		display: flex;
		align-items: center;
	}

	.search-icon {
		position: absolute;
		left: 0.75rem;
		font-size: 0.85rem;
		pointer-events: none;
		color: var(--color-text-muted);
	}

	.search-input-wrapper input {
		width: 100%;
		padding: 0.55rem 2rem 0.55rem 2.2rem;
		border-radius: 0.5rem;
		border: 1px solid var(--color-border);
		background: var(--color-surface);
		color: var(--color-text);
		font-size: 0.9rem;
	}

	.search-input-wrapper input:focus {
		outline: 2px solid var(--color-accent);
	}

	.clear-search {
		position: absolute;
		right: 0.6rem;
		background: transparent;
		border: none;
		color: var(--color-text-muted);
		cursor: pointer;
		font-size: 0.85rem;
	}

	.filters-group {
		display: flex;
		gap: 0.5rem;
		flex-wrap: wrap;
	}

	.filters-group select {
		padding: 0.55rem 0.75rem;
		border-radius: 0.5rem;
		border: 1px solid var(--color-border);
		background: var(--color-surface);
		color: var(--color-text);
		font-size: 0.85rem;
		cursor: pointer;
	}

	.filters-group select:focus {
		outline: 2px solid var(--color-accent);
	}

	/* State Containers */
	.state-container {
		min-height: 250px;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 0.75rem;
		text-align: center;
		color: var(--color-text-muted);
		background: var(--color-surface);
		border: 1px dashed var(--color-border);
		border-radius: 0.75rem;
		padding: 2rem;
	}

	.error-state {
		color: var(--color-error);
	}

	.error-msg {
		font-weight: 600;
		margin: 0;
	}

	.error-detail {
		font-size: 0.85rem;
		color: var(--color-text-muted);
		margin: 0;
	}

	.spinner {
		width: 2rem;
		height: 2rem;
		border: 3px solid var(--color-border);
		border-top-color: var(--color-accent);
		border-radius: 50%;
		animation: spin 0.8s linear infinite;
	}

	.retry-button {
		background: var(--color-accent);
		color: var(--color-on-accent);
		border: none;
		border-radius: 0.5rem;
		padding: 0.5rem 1rem;
		cursor: pointer;
		font-size: 0.875rem;
		font-weight: 600;
	}

	/* Tiles List */
	.tiles-list {
		display: flex;
		flex-direction: column;
		gap: 0.75rem;
	}

	.tile-row-card {
		background: var(--color-surface);
		border: 1px solid var(--color-border);
		border-radius: 0.75rem;
		padding: 1rem 1.25rem;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 1rem;
		transition:
			border-color 0.15s ease,
			box-shadow 0.15s ease;
	}

	.tile-row-card:hover {
		border-color: var(--color-accent);
	}

	.tile-row-card.is-hidden {
		opacity: 0.65;
	}

	.card-main {
		display: flex;
		align-items: flex-start;
		gap: 1rem;
		flex: 1 1 auto;
		min-width: 0;
	}

	.tile-icon-badge {
		font-size: 1.75rem;
		line-height: 1;
		padding: 0.5rem;
		background: var(--color-bg);
		border-radius: 0.5rem;
		display: flex;
		align-items: center;
		justify-content: center;
		flex-shrink: 0;
	}

	.tile-details {
		display: flex;
		flex-direction: column;
		gap: 0.4rem;
		min-width: 0;
		flex: 1 1 auto;
	}

	.title-line {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		flex-wrap: wrap;
	}

	.tile-name {
		margin: 0;
		font-size: 1.1rem;
		font-weight: 600;
		color: var(--color-text);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}

	.pill-badge {
		font-size: 0.7rem;
		font-weight: 600;
		padding: 0.15rem 0.45rem;
		border-radius: 0.35rem;
		text-transform: uppercase;
		letter-spacing: 0.03em;
	}

	.custom-name-pill {
		background: rgba(91, 141, 250, 0.15);
		color: var(--color-accent);
		border: 1px solid rgba(91, 141, 250, 0.3);
	}

	.hidden-pill {
		background: rgba(224, 160, 90, 0.15);
		color: var(--color-warning);
		border: 1px solid rgba(224, 160, 90, 0.3);
	}

	.source-pill {
		background: var(--color-bg);
		color: var(--color-text-muted);
		border: 1px solid var(--color-border);
	}

	.source-pill.custom {
		background: rgba(76, 175, 125, 0.15);
		color: var(--color-success);
		border: 1px solid rgba(76, 175, 125, 0.3);
	}

	.meta-row {
		display: flex;
		flex-wrap: wrap;
		gap: 0.85rem;
		font-size: 0.825rem;
		color: var(--color-text-muted);
		align-items: center;
	}

	.health-row {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.4rem;
		font-size: 0.85rem;
		margin-top: 0.4rem;
		min-width: 0;
	}

	.health-dot {
		width: 0.6rem;
		height: 0.6rem;
		border-radius: 50%;
		background: var(--color-success, #22c55e);
	}

	.health-row.failing .health-dot {
		background: var(--color-error);
	}

	.health-row.failing strong {
		color: var(--color-error);
	}

	.health-meta {
		color: var(--color-text-muted);
	}

	.health-error {
		flex-basis: 100%;
		font-size: 0.8rem;
		color: var(--color-text-muted);
		overflow-wrap: anywhere;
		white-space: pre-wrap;
	}

	.meta-item {
		display: inline-flex;
		align-items: center;
		gap: 0.3rem;
	}

	.meta-item code {
		background: var(--color-bg);
		padding: 0.1rem 0.35rem;
		border-radius: 0.25rem;
		font-size: 0.775rem;
		color: var(--color-text);
		border: 1px solid var(--color-border);
	}

	.tab-chip,
	.size-chip {
		background: var(--color-bg);
		padding: 0.15rem 0.45rem;
		border-radius: 0.35rem;
		font-size: 0.8rem;
		color: var(--color-text);
		border: 1px solid var(--color-border);
	}

	.db-details-grid {
		display: flex;
		flex-wrap: wrap;
		gap: 0.4rem;
		margin-top: 0.2rem;
	}

	.db-stat-tag {
		font-size: 0.75rem;
		padding: 0.15rem 0.45rem;
		border-radius: 0.3rem;
		background: var(--color-bg);
		color: var(--color-text);
		border: 1px solid var(--color-border);
	}

	.stat-count-tag {
		background: rgba(91, 141, 250, 0.1);
		color: var(--color-accent);
		border-color: rgba(91, 141, 250, 0.25);
	}

	.alert-tag {
		background: rgba(224, 90, 90, 0.1);
		color: var(--color-error);
		border-color: rgba(224, 90, 90, 0.25);
	}

	.integration-tag {
		background: rgba(74, 158, 218, 0.1);
		color: var(--color-info);
		border-color: rgba(74, 158, 218, 0.25);
	}

	/* Card Actions */
	.card-actions {
		display: flex;
		align-items: center;
		gap: 0.5rem;
		flex-shrink: 0;
	}

	.action-btn {
		display: inline-flex;
		align-items: center;
		gap: 0.35rem;
		padding: 0.45rem 0.75rem;
		border-radius: 0.5rem;
		font-size: 0.85rem;
		font-weight: 500;
		cursor: pointer;
		border: 1px solid var(--color-border);
		background: var(--color-bg);
		color: var(--color-text);
		transition: all 0.15s ease;
	}

	.action-btn:hover {
		background: var(--color-surface-hover);
	}

	.rename-btn:hover {
		border-color: var(--color-accent);
		color: var(--color-accent);
	}

	.delete-btn:hover {
		border-color: var(--color-error);
		color: var(--color-error);
	}

	/* Modal Styles */
	.modal-backdrop {
		position: fixed;
		inset: 0;
		background: rgba(0, 0, 0, 0.6);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 1000;
		padding: 1rem;
	}

	.modal-box {
		background: var(--color-surface);
		border: 1px solid var(--color-border);
		border-radius: 0.85rem;
		padding: 1.5rem;
		width: 100%;
		max-width: 450px;
		display: flex;
		flex-direction: column;
		gap: 1rem;
		box-shadow: 0 8px 30px rgba(0, 0, 0, 0.35);
	}

	.modal-box h3 {
		margin: 0;
		font-size: 1.25rem;
		color: var(--color-text);
	}

	.modal-hint {
		margin: 0;
		font-size: 0.875rem;
		color: var(--color-text-muted);
		line-height: 1.4;
	}

	.modal-error {
		background: rgba(224, 90, 90, 0.15);
		color: var(--color-error);
		border: 1px solid var(--color-error);
		border-radius: 0.4rem;
		padding: 0.5rem 0.75rem;
		font-size: 0.85rem;
	}

	.form-group {
		display: flex;
		flex-direction: column;
		gap: 0.4rem;
	}

	.form-group label {
		font-size: 0.8rem;
		font-weight: 600;
		color: var(--color-text-muted);
	}

	.form-group input {
		padding: 0.6rem 0.75rem;
		border-radius: 0.5rem;
		border: 1px solid var(--color-border);
		background: var(--color-bg);
		color: var(--color-text);
		font-size: 0.95rem;
	}

	.form-group input:focus {
		outline: 2px solid var(--color-accent);
	}

	.modal-buttons {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 0.5rem;
		margin-top: 0.5rem;
		flex-wrap: wrap;
	}

	.modal-right-only {
		justify-content: flex-end;
	}

	.modal-right-buttons {
		display: flex;
		gap: 0.5rem;
		margin-left: auto;
	}

	.btn {
		padding: 0.5rem 0.9rem;
		border-radius: 0.5rem;
		font-size: 0.875rem;
		font-weight: 600;
		cursor: pointer;
		border: none;
		transition: opacity 0.15s ease;
	}

	.btn:disabled {
		opacity: 0.5;
		cursor: not-allowed;
	}

	.cancel-btn {
		background: var(--color-bg);
		color: var(--color-text);
		border: 1px solid var(--color-border);
	}

	.confirm-btn {
		background: var(--color-accent);
		color: var(--color-on-accent);
	}

	.secondary-btn {
		background: transparent;
		color: var(--color-text-muted);
		border: 1px solid var(--color-border);
		font-size: 0.8rem;
	}

	.secondary-btn:hover:not(:disabled) {
		color: var(--color-text);
		background: var(--color-surface-hover);
	}

	.danger-btn {
		background: var(--color-error);
		color: #ffffff;
	}

	@media (max-width: 768px) {
		.tile-row-card {
			flex-direction: column;
			align-items: stretch;
		}

		.card-actions {
			justify-content: flex-end;
			border-top: 1px solid var(--color-border);
			padding-top: 0.75rem;
		}
	}

	/* Duplicate grouping */
	.metric-button {
		font: inherit;
		color: inherit;
		text-align: left;
		cursor: pointer;
	}

	.metric-button.has-duplicates .metric-value {
		color: var(--color-warning);
	}

	.metric-button.active {
		border-color: var(--color-accent);
	}

	.toggle-label {
		display: inline-flex;
		align-items: center;
		gap: 0.4rem;
		font-size: 0.875rem;
		color: var(--color-text-muted);
		cursor: pointer;
	}

	.duplicate-group {
		display: flex;
		flex-direction: column;
		gap: 0.5rem;
		padding: 0.75rem;
		border: 1px dashed var(--color-border);
		border-radius: 1rem;
		background: rgba(224, 160, 90, 0.04);
	}

	.duplicate-group.exact {
		border-style: solid;
		border-color: rgba(224, 160, 90, 0.45);
		background: rgba(224, 160, 90, 0.07);
	}

	.duplicate-group-header {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: 0.6rem;
	}

	.tile-icon-badge.small {
		font-size: 1.1rem;
		padding: 0.3rem;
	}

	.duplicate-pill {
		background: rgba(91, 141, 250, 0.12);
		color: var(--color-accent);
		border: 1px solid rgba(91, 141, 250, 0.3);
	}

	.duplicate-pill.exact {
		background: rgba(224, 160, 90, 0.15);
		color: var(--color-warning);
		border-color: rgba(224, 160, 90, 0.35);
	}

	.duplicate-group-hint {
		flex: 1;
		font-size: 0.8rem;
		color: var(--color-text-muted);
	}

	.dedupe-btn:hover {
		border-color: var(--color-warning);
		color: var(--color-warning);
	}

	.keep-list {
		border: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 0.4rem;
	}

	.keep-list legend {
		font-size: 0.85rem;
		font-weight: 600;
		margin-bottom: 0.4rem;
	}

	.keep-option {
		display: flex;
		align-items: center;
		gap: 0.6rem;
		padding: 0.55rem 0.7rem;
		border: 1px solid var(--color-border);
		border-radius: 0.6rem;
		cursor: pointer;
	}

	.keep-option.selected {
		border-color: var(--color-accent);
	}

	.keep-text {
		display: flex;
		flex-direction: column;
		gap: 0.15rem;
		flex: 1;
		min-width: 0;
	}

	.keep-meta {
		font-size: 0.75rem;
		color: var(--color-text-muted);
		overflow-wrap: anywhere;
	}

	.keep-outcome {
		font-size: 0.75rem;
		font-weight: 600;
		text-transform: uppercase;
		color: var(--color-text-muted);
	}

	.keep-option.selected .keep-outcome {
		color: var(--color-accent);
	}

	.modal-hint.small {
		font-size: 0.78rem;
	}
</style>
