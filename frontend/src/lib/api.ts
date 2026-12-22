// Dynamic (not static) so the API base URL can be set as a runtime
// environment variable against the built Node server, rather than baked
// into the client bundle at Docker build time — lets frontend and backend
// run on different hosts without a rebuild.
import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { logger } from '#lib/logger.js';

export interface WidgetLayout {
	col: number;
	row: number;
	colSpan: number;
	rowSpan: number;
}

// Which viewport class a layout applies to, not which physical device — a
// user's tile positions are saved per (user, breakpoint), so they follow that
// user to every device rendering at the same class.
export type Breakpoint = 'wide' | 'narrow';

export interface WidgetSummaryMeta {
	id: string;
	type: string;
	name: string;
	layout: WidgetLayout;
	tab: string;
	refresh_interval_seconds: number;
}

export interface TileReportStats {
	chores_active: number;
	chores_total: number;
	shopping_active: number;
	shopping_total: number;
	alerts_active: number;
	photos_count: number;
	has_custom_settings: boolean;
	has_user_settings: boolean;
	has_layout_overrides: boolean;
}

export interface TileReportItem {
	id: string;
	type: string;
	type_name: string;
	name: string;
	custom_name: string | null;
	default_name: string;
	has_custom_name: boolean;
	source: 'builtin' | 'custom';
	tab_id: string;
	tab_name: string;
	layout: WidgetLayout;
	size_description: string;
	owner_user_id: string | null;
	owner_user_name: string;
	settings_scope: 'network' | 'personal';
	refresh_interval_seconds: number;
	network_integration: string | null;
	is_hidden: boolean;
	stats: TileReportStats;
	// Integration health since the backend started; admin-only (null otherwise
	// or when the widget hasn't been polled yet).
	health?: TileHealth | null;
	// Set when this tile is in a duplicate group (see TileDuplicateGroup).
	duplicate_group_id?: string | null;
}

// Tiles of one type the backend considers duplicates: "exact" = identical
// settings on the same tab (safe to remove), "likely" = same label or same
// settings on another tab (review only). tile_ids start with the suggested
// keep, then oldest to newest.
export interface TileDuplicateGroup {
	group_id: string;
	kind: 'exact' | 'likely';
	type: string;
	tile_ids: string[];
	suggested_keep_id: string;
}

export interface TileHealth {
	status: 'ok' | 'error';
	last_ok_at: number | null;
	last_error_at: number | null;
	last_error: string | null;
	last_error_code: string | null;
	consecutive_failures: number;
}

export interface TileReportSummary {
	total_tiles: number;
	custom_tiles: number;
	builtin_tiles: number;
	custom_named_tiles: number;
	hidden_tiles: number;
	tabs_count: number;
	duplicate_groups?: number;
	duplicate_tiles?: number;
}

export interface TileReportResponse {
	summary: TileReportSummary;
	tiles: TileReportItem[];
	duplicate_groups?: TileDuplicateGroup[];
}

export interface TabMeta {
	id: string;
	name: string;
}

export interface CityResult {
	name: string;
	admin1: string | null;
	country: string | null;
	latitude: number;
	longitude: number;
}

export interface LocationPreference {
	query: string;
	display_name: string;
	latitude: number;
	longitude: number;
}

export interface MapSearchResult {
	display_name: string;
	name: string;
	latitude: number;
	longitude: number;
	type: string | null;
	category: string | null;
}

export interface DirectionsStep {
	instruction: string;
	distance_meters: number;
	duration_seconds: number;
}

export interface DirectionsResult {
	origin: string;
	destination: string;
	mode: 'driving' | 'walking' | 'cycling';
	distance_meters: number;
	duration_seconds: number;
	geometry: [number, number][];
	steps: DirectionsStep[];
}

export interface NearbyPlace {
	name: string;
	category: string;
	latitude: number;
	longitude: number;
	distance_m: number;
	address: string | null;
	phone: string | null;
	website: string | null;
	opening_hours: string | null;
}

export interface MovieProvider {
	id: number;
	name: string;
	logo_url: string | null;
}

export interface AppSettings {
	ai_model: string;
	ai_reasoning_effort: string;
	ai_agent_name: string;
	searxng_url: string;
	timezone: string;
	has_anthropic_api_key: boolean;
	has_openai_api_key: boolean;
	has_gemini_api_key: boolean;
	openai_tts_enabled: string;
	openai_tts_model: string;
	openai_stt_enabled: string;
	openai_stt_model: string;
	piper_tts_enabled: string;
	piper_server_url: string;
	piper_voices: string;
	has_tmdb_api_key: boolean;
	has_artificial_analysis_api_key: boolean;
	has_nasa_api_key: boolean;
	has_adsb_lol_api_key: boolean;
	has_discord_bot_token: boolean;
	has_google_calendar_client_id: boolean;
	has_google_calendar_client_secret: boolean;
	has_microsoft_calendar_client_id: boolean;
	has_microsoft_calendar_client_secret: boolean;
	caldav_url: string;
	caldav_username: string;
	has_caldav_password: boolean;
}

export interface VersionInfo {
	current_version: string;
	/** "stable" (tagged releases) or "edge" (main). */
	channel: string;
	/** Short SHA of the running build, or "" when unknown. */
	commit: string;
	latest_version: string | null;
	update_available: boolean;
	release_url: string | null;
	install_method: string;
	update_running: boolean;
}

export type AlertSeverity = 'info' | 'warning' | 'critical';

export interface Alert {
	id: number;
	widget_id: string;
	severity: AlertSeverity;
	message: string;
	created_at: string;
	expires_at: string | null;
	dismissed: boolean;
}

export interface CalendarStatus {
	connected: boolean;
}

export interface CaldavCalendar {
	id: string;
	name: string;
	color: string;
}

export interface IcloudStatus {
	connected: boolean;
}

export interface IcloudAuthStartResult {
	connected: boolean;
	requires_2fa: boolean;
	error?: string | null;
}

export interface IcloudCredentials {
	username: string;
	has_password: boolean;
}

export interface JellyfinAudioStream {
	index: number;
	display_title: string;
	language: string;
	codec: string;
	channels: number;
	is_default: boolean;
}

export interface JellyfinSubtitleStream {
	index: number;
	display_title: string;
	language: string;
	codec: string;
	is_default: boolean;
	is_forced: boolean;
}

export interface JellyfinChapter {
	name: string;
	start_seconds: number;
}

export interface JellyfinVideoStream {
	codec: string;
	width: number | null;
	height: number | null;
	aspect_ratio: string;
	framerate: number | null;
	bitrate: number | null;
}

export interface JellyfinMediaDetail {
	id: string;
	name: string;
	type: string;
	overview: string | null;
	year: number | null;
	runtime_minutes: number | null;
	container: string | null;
	video_stream: JellyfinVideoStream | null;
	audio_streams: JellyfinAudioStream[];
	subtitle_streams: JellyfinSubtitleStream[];
	chapters: JellyfinChapter[];
}

export interface JellyfinItem {
	id: string;
	name: string;
	type: string;
	overview: string | null;
	year: number | null;
	is_folder: boolean;
	has_poster: boolean;
	/** The item whose poster to show: the item itself, or an episode's series. */
	poster_item_id?: string | null;
	series_name?: string | null;
	runtime_minutes: number | null;
}

export interface JellyfinSection {
	label: string;
	items: JellyfinItem[];
}

export interface HDHomeRunGuideEntry {
	series_id?: string | null;
	title: string;
	episode_title: string | null;
	episode_number?: string | null;
	synopsis?: string | null;
	start: number | null;
	end: number | null;
	original_airdate?: number | string | null;
	image_url?: string | null;
	channel_number?: string;
}

export interface HDHomeRunRecordingRule {
	RecordingRuleID: string;
	SeriesID: string;
	Title: string;
	Synopsis?: string;
	ImageURL?: string;
	ChannelOnly?: string;
	DateTimeOnly?: number;
	Priority?: number;
	StartPadding?: number;
	EndPadding?: number;
	RecentOnly?: number | boolean;
}

export interface HDHomeRunFullGuideChannel {
	channel_number: string;
	channel_name: string;
	airings: HDHomeRunGuideEntry[];
}

export interface HDHomeRunChannel {
	channel_number: string;
	name: string;
	is_hd: boolean;
	is_drm: boolean;
	stream_url: string;
	playback_url: string | null;
	now: HDHomeRunGuideEntry | null;
	next: HDHomeRunGuideEntry | null;
}

export interface HDHomeRunTuner {
	index: number;
	in_use: boolean;
	channel_number: string | null;
	channel_name: string | null;
	signal_strength_percent: number | null;
	signal_quality_percent: number | null;
	symbol_quality_percent: number | null;
	network_rate_bps: number | null;
}

export interface HDHomeRunRecording {
	recording_id?: string | null;
	series_id?: string | null;
	title: string;
	episode_title?: string | null;
	episode_number?: string | null;
	synopsis?: string | null;
	channel_number?: string | null;
	channel_name: string | null;
	start: number | null;
	record_end: number | null;
	play_url?: string | null;
	image_url?: string | null;
	duration_seconds?: number | null;
	is_dvr_file?: boolean;
}

export interface HDHomeRunRecordingVideoInfo {
	codec: string | null;
	width: number | null;
	height: number | null;
	fps: number | null;
}

export interface HDHomeRunRecordingAudioInfo {
	index: number;
	codec: string | null;
	channels: number | null;
	language: string | null;
}

/** GET /api/hdhomerun/{id}/recording-detail — see backend/app/api/hdhomerun.py. */
export interface HDHomeRunRecordingDetail {
	is_in_progress: boolean;
	duration_seconds: number | null;
	video: HDHomeRunRecordingVideoInfo | null;
	audio: HDHomeRunRecordingAudioInfo[];
	has_captions: boolean;
}

export interface PiholeDomainStat {
	domain: string;
	count: number;
}

export interface PiholeSummary {
	connected: boolean;
	host: string;
	port: number;
	use_https: boolean;
	has_password: boolean;
	blocking_enabled?: boolean;
	blocking_timer?: number | null;
	queries_today?: number;
	blocked_today?: number;
	percent_blocked?: number;
	active_clients?: number | null;
	domains_blocked?: number | null;
	error?: string;
}

export interface PiholeDetail extends PiholeSummary {
	unique_clients: number;
	clients_total: number;
	domains_blocked: number;
	gravity_last_update: number | null;
	top_blocked_domains: PiholeDomainStat[];
	top_permitted_domains: PiholeDomainStat[];
}

export interface QBittorrentSummary {
	connected: boolean;
	host: string;
	port: number;
	use_https: boolean;
	username: string;
	has_password: boolean;
	torrent_count?: number;
	downloading_count?: number;
	seeding_count?: number;
	download_speed_bps?: number;
	upload_speed_bps?: number;
	free_space_bytes?: number | null;
	connection_status?: 'connected' | 'firewalled' | 'disconnected' | null;
	top_torrent?: {
		name: string;
		progress: number;
		eta_seconds: number | null;
		download_speed_bps: number;
	} | null;
	error?: string;
}

export interface QBittorrentTorrent {
	hash: string;
	name: string;
	state: string;
	progress: number;
	size_bytes: number;
	download_speed_bps: number;
	upload_speed_bps: number;
	eta_seconds: number | null;
}

export interface QBittorrentDetail extends QBittorrentSummary {
	torrents: QBittorrentTorrent[];
}

export interface QBittorrentTestConnectionResult {
	ok: boolean;
	version: string | null;
	error: string | null;
}

export interface SpeedtestSummary {
	title: string;
	ran_at: string | null;
	download_mbps: number | null;
	upload_mbps: number | null;
	ping_ms: number | null;
	server_name: string | null;
	recent?: { ran_at: string; download_mbps: number; upload_mbps: number }[];
}

export interface SpeedtestRun {
	ran_at: string;
	download_mbps: number;
	upload_mbps: number;
	ping_ms: number;
	server_name: string;
}

export interface SpeedtestDetail extends SpeedtestSummary {
	history: SpeedtestRun[];
	interval_minutes: number;
}

export interface SynologyVolumeSummary {
	name: string;
	used_percent: number;
	status: string;
	total_bytes?: number;
	used_bytes?: number;
}

export interface SynologyVolumeDetail extends SynologyVolumeSummary {
	total_bytes: number;
	used_bytes: number;
}

export interface SynologyDisk {
	name: string;
	model: string | null;
	status: string;
	smart_status: string | null;
	temperature_celsius: number | null;
	size_bytes: number;
}

export interface SynologyPool {
	name: string;
	raid_type: string | null;
	status: string;
}

export interface SynologySummary {
	connected: boolean;
	host: string;
	port: number;
	use_https: boolean;
	username: string;
	has_password: boolean;
	volumes: SynologyVolumeSummary[];
	error?: string;
	// Present once connected; each is null when DSM withholds it.
	disk_count?: number;
	disks_ok?: number;
	max_disk_temp_celsius?: number | null;
	cpu_percent?: number | null;
	mem_percent?: number | null;
	net_rx_bps?: number | null;
	net_tx_bps?: number | null;
	model?: string | null;
	uptime?: string | null;
	temperature_celsius?: number | null;
}

export interface SynologyDetail extends Omit<SynologySummary, 'volumes'> {
	volumes: SynologyVolumeDetail[];
	disks?: SynologyDisk[];
	pools?: SynologyPool[];
	model: string | null;
	uptime: string | null;
	temperature_celsius: number | null;
}

export interface AsusRouterClient {
	name: string;
	hostname?: string;
	alias?: string | null;
	ip: string;
	mac: string;
	online: boolean;
	connection_type: 'wired' | 'wireless' | 'unknown';
	wireless_band?: string | null;
	rssi?: number | null;
	tx_rate?: number | null;
	rx_rate?: number | null;
	vendor?: string | null;
	ip_type?: 'dhcp' | 'static' | 'unknown';
	internet_blocked?: boolean;
}

export interface AsusRouterPortInfo {
	port: number;
	service: string;
	protocol: 'tcp' | 'udp';
	is_web: boolean;
	web_url?: string | null;
	title?: string | null;
}

export interface AsusRouterPortScanResult {
	ip: string;
	open_ports: AsusRouterPortInfo[];
	web_url?: string | null;
	scanned_at: string;
}

export interface AsusRouterPingResult {
	ip: string;
	alive: boolean;
	latency_ms?: number | null;
}

export interface AsusRouterSummary {
	connected: boolean;
	wan_connected: boolean;
	client_count: number;
	host: string;
	ssh_port: number;
	username: string;
	has_password: boolean;
	poll_interval_seconds: number;
	error?: string;
	// Present once connected.
	wan_ip?: string | null;
	model?: string | null;
	wired_count?: number;
	wireless_count?: number;
	bands?: { band: string; count: number }[];
	rx_rate_bps?: number | null;
	tx_rate_bps?: number | null;
	load_1m?: number | null;
	mem_percent?: number | null;
	uptime_seconds?: number | null;
	cpu_temp_celsius?: number | null;
	firmware?: string | null;
}

export interface AsusRouterDetail extends AsusRouterSummary {
	wan_ip: string | null;
	clients: AsusRouterClient[];
	rx_bytes: number;
	tx_bytes: number;
}

export interface GoodreadsBookSummary {
	title: string;
	link: string;
	book_image_url: string;
	author_name: string;
}

export interface GoodreadsBookDetail extends GoodreadsBookSummary {
	isbn: string;
	average_rating: string;
	user_rating: string;
	user_date_added: string;
	user_read_at: string;
}

export interface GoodreadsSummary {
	configured?: boolean;
	shelf: string;
	books: GoodreadsBookSummary[];
	error?: string;
	error_code?: string;
}

export interface GoodreadsDetail {
	configured?: boolean;
	shelf: string;
	user_id: string;
	books: GoodreadsBookDetail[];
	error?: string;
	error_code?: string;
}

export interface BookmarkItem {
	name: string;
	url: string;
	icon?: string;
}

export interface BookmarksData {
	title: string;
	bookmarks: BookmarkItem[];
}

export interface Chore {
	id: number;
	widget_id: string;
	user_id: string;
	text: string;
	completed: boolean;
	created_at: string;
	completed_at: string | null;
}

export interface ChoresData {
	title: string;
	chores: Chore[];
	open_count: number;
}

export interface ShoppingItem {
	id: number;
	widget_id: string;
	text: string;
	checked: boolean;
	added_by: string;
	checked_by: string | null;
	created_at: string;
	checked_at: string | null;
}

export interface ShoppingData {
	title: string;
	items: ShoppingItem[];
	open_count: number;
}

export interface RSSFeed {
	id: number;
	user_id: string;
	url: string;
	name: string | null;
	item_limit: number;
	created_at: string;
}

export interface RSSItem {
	title: string;
	link: string;
	comments?: string | null;
	published: string | null;
	source: string;
	summary?: string;
	image?: string | null;
}

export interface RSSFeedGroup {
	feed_id: number;
	name: string;
	items: RSSItem[];
	error?: string;
}

export interface RSSSummary {
	title: string;
	feed_groups: RSSFeedGroup[];
}

export interface RSSDetail extends RSSSummary {
	feed_ids: number[];
	all_feeds: RSSFeed[];
}

export interface NASAApodSummary {
	title: string;
	available: boolean;
	apod_title?: string;
	date?: string;
	media_type?: string;
	thumbnail_url?: string | null;
	stale?: boolean;
	fetched_at?: string;
	/** File name of the backend's own copy of the picture; see nasaApodImageUrl. */
	cached_image?: string | null;
	error?: string;
	error_code?: string;
}

export interface Asteroid {
	id: string;
	name: string;
	/** ISO time of closest approach (UTC). */
	close_approach_at: string | null;
	/** Miss distance in lunar distances (1 LD ≈ 384,400 km). */
	miss_lunar: number;
	miss_km: number | null;
	velocity_kps: number | null;
	diameter_m_min: number | null;
	diameter_m_max: number | null;
	hazardous: boolean;
	jpl_url: string | null;
}

export interface SolarFlare {
	class_type: string | null;
	begin_at: string | null;
	peak_at: string | null;
	source_location: string | null;
	link: string | null;
}

export interface SpaceWeatherSummary {
	days: number;
	flare_count: number;
	strongest_flare: SolarFlare | null;
	latest_flare: SolarFlare | null;
	cme_count: number;
	storm_count: number;
	max_kp: number | null;
	/** NOAA geomagnetic storm level, G1–G5; null below storm level. */
	g_scale: string | null;
	quiet: boolean;
}

export interface SpaceWatchSummary {
	title: string;
	configured: boolean;
	asteroids: Asteroid[];
	asteroid_count?: number;
	hazardous_count?: number;
	space_weather: SpaceWeatherSummary | null;
	asteroids_error?: string;
	space_weather_error?: string;
	error?: string;
	error_code?: string;
	error_detail?: string;
}

export interface SpaceWatchDetail extends SpaceWatchSummary {
	flares: SolarFlare[];
	cmes: {
		start_at: string | null;
		source_location: string | null;
		speed_kps: number | null;
		note: string | null;
		link: string | null;
	}[];
	storms: { start_at: string | null; max_kp: number | null; g_scale: string | null; link: string | null }[];
	notifications: { type: string | null; issued_at: string | null; url: string | null; summary: string }[];
	notifications_error?: string;
}

export interface EpicFrame {
	identifier: string;
	/** ISO time the frame was taken (UTC). */
	time: string;
	caption: string;
	lat: number | null;
	lon: number | null;
	image_url: string;
}

export interface EpicEarthSummary {
	title: string;
	collection: 'natural' | 'enhanced';
	cycle_seconds: number;
	date: string | null;
	images: EpicFrame[];
	error?: string;
	error_code?: string;
}

export interface NASAApodDetail {
	title: string;
	available: boolean;
	apod_title?: string;
	explanation?: string;
	url?: string;
	hdurl?: string | null;
	thumbnail_url?: string | null;
	media_type?: string;
	date?: string;
	copyright?: string | null;
	/** NASA's article page for the day; on video days, where the video plays. */
	page_url?: string | null;
	alt?: string | null;
	stale?: boolean;
	fetched_at?: string;
	/** File name of the backend's own copy of the picture; see nasaApodImageUrl. */
	cached_image?: string | null;
	error?: string;
	error_code?: string;
}

export interface SystemMonitorSummary {
	hostname: string;
	cpu_percent: number;
	memory_percent: number;
	disk_percent: number;
	cpu_count?: number;
	memory_used_gb?: number;
	memory_total_gb?: number;
	disk_used_gb?: number;
	disk_total_gb?: number;
	uptime_seconds?: number;
	load_1m?: number;
}

export interface SystemMonitorDetail extends SystemMonitorSummary {
	cpu_count: number;
	cpu_per_core: number[];
	memory_used_gb: number;
	memory_total_gb: number;
	disk_used_gb: number;
	disk_total_gb: number;
	network_sent_gb: number;
	network_recv_gb: number;
	uptime_seconds: number;
	load_average: [number, number, number];
}

export interface ContainerSummaryItem {
	name: string;
	state: string;
	status: string;
	image?: string;
}

export interface ContainerDetailItem extends ContainerSummaryItem {
	id: string;
	image: string;
}

export interface ContainerSummary {
	network_integration_id: string;
	network_integration_name: string | null;
	engine: 'docker' | 'podman';
	connected: boolean;
	connection: string;
	socket_path: string;
	host: string;
	port: number;
	containers: ContainerSummaryItem[];
	running_count: number;
	stopped_count: number;
	total_count: number;
	error?: string;
}

export interface ContainerDetail extends Omit<ContainerSummary, 'containers'> {
	containers: ContainerDetailItem[];
}

// Shared connection config for a LAN device, edited once at the network
// level instead of per-widget — see backend/app/api/network_settings.py.
// `settings` is loosely typed since its shape depends on `type` (Pi-hole's
// host/port/use_https/has_password vs. Jellyfin's auth_mode/api_key/... vs.
// Container's engine/connection/socket_path/host/port); each settings page
// section narrows it to the fields it actually renders.
export interface NetworkIntegration {
	id: string;
	type: string;
	name: string;
	settings: Record<string, unknown>;
}

export interface NetworkTestConnectionResult {
	ok: boolean;
	detail: string | null;
	error: string | null;
}

export interface SportsBroadcastLink {
	name: string;
	url: string | null;
}

export interface SportsGame {
	id: string;
	date: string | null;
	state: string;
	completed: boolean;
	status_detail: string;
	home_team: string;
	home_abbreviation: string;
	away_team: string;
	away_abbreviation: string;
	home_score: string | null;
	away_score: string | null;
	broadcasts: string[];
	broadcast_links: SportsBroadcastLink[];
	venue: string | null;
	is_home: boolean;
	opponent: string;
}

export interface SportsSummaryGame extends SportsGame {
	league: string;
	league_label: string;
	team: string;
	team_espn_url: string | null;
}

export interface SportsError {
	league: string;
	team: string;
	error: string;
}

export interface SportsTrendingError {
	league: string;
	error: string;
}

export interface SportsTrendingGame {
	id: string;
	league: string;
	league_label: string;
	date: string | null;
	state: string;
	completed: boolean;
	status_detail: string;
	home_team: string;
	home_abbreviation: string;
	home_rank: number | null;
	home_espn_url: string | null;
	away_team: string;
	away_abbreviation: string;
	away_rank: number | null;
	away_espn_url: string | null;
	home_score: string | null;
	away_score: string | null;
	broadcast_links: SportsBroadcastLink[];
	venue: string | null;
}

export interface SportsSummary {
	configured: boolean;
	todays_games: SportsSummaryGame[];
	trending: SportsTrendingGame[];
	upcoming_games: SportsSummaryGame[];
	errors?: SportsError[];
	trending_errors?: SportsTrendingError[];
}

export interface SportsTeamEntry {
	league: string;
	team: string;
}

export interface SportsTeamDetail {
	league: string;
	league_label: string;
	team: string;
	team_name: string;
	error?: string;
}

export interface SportsDetail {
	configured: boolean;
	teams: SportsTeamDetail[];
	todays_games: SportsSummaryGame[];
	trending: SportsTrendingGame[];
	upcoming_games: SportsSummaryGame[];
	trending_leagues: string[];
	trending_errors?: SportsTrendingError[];
}

export interface SportsTeamOption {
	abbreviation: string;
	display_name: string;
}

export interface SteamPlayer {
	steamid: string;
	name: string;
	avatar: string;
	status: string;
	online: boolean;
	current_game: string | null;
}

export interface SteamGame {
	appid: number;
	name: string;
	playtime_2weeks_minutes: number;
	playtime_forever_minutes: number;
	icon_url: string | null;
}

export type SteamFriend = SteamPlayer;

export interface SteamNewsItem {
	gid: string;
	title: string;
	url: string;
	author: string;
	contents: string;
	feedlabel: string;
	date: number; // unix seconds
	is_external_url: boolean;
	appid: number;
	game_name: string;
}

export interface SteamNewsError {
	appid: number;
	game_name: string;
	error: string;
}

export interface SteamSummary {
	configured: boolean;
	player: SteamPlayer | null;
	current_game: string | null;
	recent_games: SteamGame[];
	news: SteamNewsItem[];
	news_errors?: SteamNewsError[];
	steamid: string;
	has_api_key: boolean;
	error?: string;
}

export interface SteamDetail extends SteamSummary {
	friends: SteamFriend[];
}

export interface BF6Server {
	server_id: string;
	name: string;
	region: string;
	map: string;
	mode: string;
	player_count: number;
	max_players: number;
	owner_name: string | null;
}

export interface BF6PlayerStats {
	user_name: string;
	avatar: string | null;
	score: number;
	kills: number;
	deaths: number;
	wins: number;
	loses: number;
	assists: number;
	kill_death: number;
	win_percent: string | null;
	accuracy: string | null;
	headshots: string | null;
	kills_per_minute: number;
	kills_per_match: number;
	time_played: string | null;
	matches_played: number;
}

export interface BF6Summary {
	configured: boolean;
	server: BF6Server | null;
	player: BF6PlayerStats | null;
	server_name: string;
	player_name: string;
	platform: string;
	error?: string;
}

export type BF6Detail = BF6Summary;

export interface HDHomeRunTranscodePreset {
	id: string;
	label: string;
	description: string;
	input_args: string[];
	output_args: string[];
	hardware: boolean;
}

export interface HWAccelDevice {
	path: string;
	mode?: string;
	owner_uid?: number;
	owner_gid?: number;
	readable?: boolean;
	writable?: boolean;
	error?: string;
}

export interface HWAccelProbe {
	ok: boolean;
	command: string | null;
	exit_code: number | null;
	output: string;
}

/** Report from GET /api/hdhomerun/{id}/hwaccel-diagnostics — see backend/app/hwaccel.py. */
export interface HWAccelDiagnostics {
	device: string;
	process: { uid: number; gid: number; groups: number[] };
	dri: { dir_exists: boolean; devices: HWAccelDevice[] };
	ffmpeg: {
		version: string;
		hwaccels: string[];
		hardware_encoders: string[];
		ffmpeg_available: boolean;
	};
	vainfo: {
		ok: boolean;
		output: string;
		driver: string | null;
		profiles: Record<string, string[]>;
		can_decode_mpeg2: boolean;
		can_encode_h264: boolean;
	} | null;
	probes: Record<string, HWAccelProbe>;
	sample_error: string | null;
	summary: string[];
}

export interface DeviceInfo {
	id: string;
	name: string;
}

export interface DeviceListEntry extends DeviceInfo {
	last_seen_at: string;
}

export interface DeviceRegisterResult extends DeviceInfo {
	is_new: boolean;
}

export interface UserProfile {
	id: string;
	name: string;
	avatar: string | null;
	has_pin: boolean;
}

export type UserRole = 'admin' | 'member';

export interface CurrentUser {
	id: string;
	name: string;
	avatar: string | null;
	role: UserRole;
}

export interface UserPreferences {
	theme: string;
	voice_provider: string;
	voice_id: string;
	voice_name: string;
	locale: string;
	location: LocationPreference | null;
	always_on_mic: boolean;
}

export interface AssistantConfig {
	agent_name: string;
	stt_available?: boolean;
	stt_provider?: string | null;
}

export interface TTSVoice {
	id: string;
	label: string;
	provider: 'openai' | 'piper';
}

export interface ScreensaverSettings {
	enabled: boolean;
	idle_timeout_seconds: number;
	rotation_interval_seconds: number;
	widget_ids: string[];
	text_animation_style: 'marquee' | 'matrix' | 'flipboard' | 'led_dots' | 'plain';
	led_color: string;
	text_pause_seconds: number;
	flipboard_pattern: 'top_to_bottom' | 'random';
	screensaver_font_family: 'default' | 'sans' | 'mono' | 'serif';
	screensaver_font_scale: number;
	marquee_speed: number;
}

export interface SetupStatus {
	needs_setup: boolean;
}

export interface HouseholdUser {
	id: string;
	name: string;
	avatar: string | null;
	has_pin: boolean;
	role: UserRole;
	created_at: string;
}

// fetch() itself throws a TypeError before ever reaching a response — that's
// the one reliable signal that the request never made it to the server (CORS
// block, DNS failure, connection refused), as opposed to a server response
// that just wasn't `ok`. Used to tell "backend unreachable" apart from
// "backend responded with an error" in first-run/login error messaging.
export type FetchErrorKind = 'network' | 'server';

export function describeFetchError(error: unknown): FetchErrorKind {
	if (error instanceof TypeError) return 'network';
	// AbortSignal.timeout() rejects with a DOMException named 'TimeoutError';
	// a manually-triggered AbortController.abort() (not currently used
	// anywhere in this app) would be 'AbortError' — treat both as
	// unreachable-backend rather than a valid-but-failed server response.
	if (error instanceof DOMException && (error.name === 'TimeoutError' || error.name === 'AbortError')) {
		return 'network';
	}
	return 'server';
}

// Carries the HTTP status alongside the message so callers can distinguish
// e.g. a 502 (an upstream provider is down) from a 404 (nothing matched) --
// a generic Error loses that distinction.
export class ApiError extends Error {
	status: number;

	constructor(message: string, status: number) {
		super(message);
		this.name = 'ApiError';
		this.status = status;
	}
}

export function apiUrl(path: string): string {
	const base = PUBLIC_API_BASE_URL ?? '';
	return `${base}${path}`;
}

// Default bound on how long any single API call may hang before it's given
// up on and surfaces as a network-kind error, so a stalled backend request
// (e.g. one queued behind a stuck server-side thread pool slot) doesn't
// leave a tile or the screensaver waiting forever. Comfortably above what a
// normal round trip needs, since nearly every backend integration already
// enforces its own 10-20s timeout server-side.
const DEFAULT_TIMEOUT_MS = 20_000;

// `credentials: 'include'` on every request so the device/session cookies
// (set by the backend as httponly, so JS can't attach them manually) round-trip
// even when the frontend and backend are on different ports/origins.
async function _fetchWithTimeout(path: string, init: RequestInit, timeoutMs: number): Promise<Response> {
	return fetch(apiUrl(path), { ...init, signal: AbortSignal.timeout(timeoutMs) });
}

async function getJSON<T>(path: string, timeoutMs: number = DEFAULT_TIMEOUT_MS): Promise<T> {
	const response = await _fetchWithTimeout(path, { credentials: 'include' }, timeoutMs);
	if (!response.ok) {
		const message = await _errorMessage(path, response);
		logger.warn(`Request to ${path} failed: ${response.status}`);
		throw new ApiError(message, response.status);
	}
	return response.json();
}

async function patchJSON<T>(
	path: string,
	body: Record<string, unknown>,
	timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<T> {
	const response = await _fetchWithTimeout(
		path,
		{
			method: 'PATCH',
			credentials: 'include',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify(body),
		},
		timeoutMs,
	);
	if (!response.ok) {
		const message = await _errorMessage(path, response);
		logger.warn(`Request to ${path} failed: ${response.status}`);
		throw new Error(message);
	}
	return response.json();
}

// Reads a failed response's `{detail: string}` body (FastAPI's HTTPException
// shape), if present, so callers can surface the server's actual reason
// (e.g. why an HDHomeRun DVR recording rule was rejected) instead of just a
// bare status code. Falls back to the status-only message when the body
// isn't JSON or has no `detail`.
async function _errorMessage(path: string, response: Response): Promise<string> {
	try {
		const body = await response.json();
		if (body && typeof body.detail === 'string' && body.detail) {
			return body.detail;
		}
		if (body && Array.isArray(body.detail) && body.detail.length > 0) {
			const first = body.detail[0];
			if (typeof first === 'object' && first !== null && typeof first.msg === 'string') {
				return first.msg.replace(/^Value error,\s*/i, '');
			}
		}
	} catch {
		// Not JSON, or already consumed — fall through to the generic message.
	}
	return `Request to ${path} failed: ${response.status}`;
}

async function postJSON<T>(
	path: string,
	body?: Record<string, unknown>,
	timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<T> {
	const response = await _fetchWithTimeout(
		path,
		{
			method: 'POST',
			credentials: 'include',
			...(body !== undefined && {
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify(body),
			}),
		},
		timeoutMs,
	);
	if (!response.ok) {
		const message = await _errorMessage(path, response);
		logger.warn(`Request to ${path} failed: ${response.status}`);
		throw new Error(message);
	}
	return response.json();
}

async function postFormData<T>(path: string, formData: FormData, timeoutMs: number = DEFAULT_TIMEOUT_MS): Promise<T> {
	const response = await _fetchWithTimeout(
		path,
		{
			method: 'POST',
			credentials: 'include',
			body: formData,
		},
		timeoutMs,
	);
	if (!response.ok) {
		const message = await _errorMessage(path, response);
		logger.warn(`Request to ${path} failed: ${response.status}`);
		throw new Error(message);
	}
	return response.json();
}

// Like postJSON, but for an endpoint that returns raw audio bytes rather
// than JSON (/api/tts/synthesize) — used to fetch cloud/Piper speech audio
// for playback via an <audio> element.
async function postForBlob(
	path: string,
	body: Record<string, unknown>,
	timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<Blob> {
	const response = await _fetchWithTimeout(
		path,
		{
			method: 'POST',
			credentials: 'include',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify(body),
		},
		timeoutMs,
	);
	if (!response.ok) {
		logger.warn(`Request to ${path} failed: ${response.status}`);
		throw new Error(`Request to ${path} failed: ${response.status}`);
	}
	return response.blob();
}

async function deleteJSON<T>(path: string, timeoutMs: number = DEFAULT_TIMEOUT_MS): Promise<T> {
	const response = await _fetchWithTimeout(
		path,
		{
			method: 'DELETE',
			credentials: 'include',
		},
		timeoutMs,
	);
	if (!response.ok) {
		const message = await _errorMessage(path, response);
		logger.warn(`Request to ${path} failed: ${response.status}`);
		throw new Error(message);
	}
	return response.json();
}

async function putJSON<T>(
	path: string,
	body: Record<string, unknown>,
	timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<T> {
	const response = await _fetchWithTimeout(
		path,
		{
			method: 'PUT',
			credentials: 'include',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify(body),
		},
		timeoutMs,
	);
	if (!response.ok) {
		logger.warn(`Request to ${path} failed: ${response.status}`);
		throw new Error(`Request to ${path} failed: ${response.status}`);
	}
	return response.json();
}

export const api = {
	listWidgets: (breakpoint: Breakpoint) => getJSON<WidgetSummaryMeta[]>(`/api/widgets?breakpoint=${breakpoint}`),
	widgetSummary: <T = Record<string, unknown>>(id: string) => getJSON<T>(`/api/widgets/${id}/summary`),
	widgetDetail: <T = Record<string, unknown>>(id: string) => getJSON<T>(`/api/widgets/${id}/detail`),
	updateWidgetSettings: <T = Record<string, unknown>>(id: string, settings: Record<string, unknown>) =>
		patchJSON<T>(`/api/widgets/${id}/settings`, settings),
	renameWidget: (id: string, name: string) =>
		patchJSON<{ id: string; name: string }>(`/api/widgets/${id}/name`, { name }),
	updateWidgetsLayout: (widgets: { id: string; layout: WidgetLayout }[], breakpoint: Breakpoint) =>
		putJSON<{ status: string }>('/api/widgets/layout', { widgets, breakpoint }),
	runAiWidget: <T = Record<string, unknown>>(id: string) => postJSON<T>(`/api/widgets/${id}/run`),
	searchCities: (query: string) => getJSON<CityResult[]>(`/api/weather/search?q=${encodeURIComponent(query)}`),
	mappingSearch: (query: string) => getJSON<MapSearchResult[]>(`/api/mapping/search?q=${encodeURIComponent(query)}`),
	mappingReverse: (lat: number, lon: number) =>
		getJSON<MapSearchResult | null>(`/api/mapping/reverse?lat=${lat}&lon=${lon}`),
	mappingDirections: (
		destination: string,
		origin: string,
		mode: 'driving' | 'walking' | 'cycling' = 'driving',
		coords?: { destinationLat?: number; destinationLon?: number; originLat?: number; originLon?: number },
	) => {
		const params = new URLSearchParams({ destination, origin, mode });
		if (coords?.destinationLat !== undefined) params.set('destination_lat', String(coords.destinationLat));
		if (coords?.destinationLon !== undefined) params.set('destination_lon', String(coords.destinationLon));
		if (coords?.originLat !== undefined) params.set('origin_lat', String(coords.originLat));
		if (coords?.originLon !== undefined) params.set('origin_lon', String(coords.originLon));
		return getJSON<DirectionsResult>(`/api/mapping/directions?${params}`);
	},
	mappingNearby: (lat: number, lon: number, category: string, radiusM = 40234) =>
		getJSON<NearbyPlace[]>(
			`/api/mapping/nearby?lat=${lat}&lon=${lon}&category=${encodeURIComponent(category)}&radius_m=${radiusM}`,
		),
	movieProviders: (region: string) =>
		getJSON<MovieProvider[]>(`/api/movies/providers?region=${encodeURIComponent(region)}`),
	themes: () => getJSON<{ themes: { id: string; name: string }[]; default: string }>('/api/theme'),
	tabs: () => getJSON<TabMeta[]>('/api/tabs'),
	settings: () => getJSON<AppSettings>('/api/settings'),
	updateSettings: (partial: Record<string, string>) => patchJSON<AppSettings>('/api/settings', partial),
	version: () => getJSON<VersionInfo>('/api/version'),
	health: () => getJSON<{ status: string }>('/api/health'),
	triggerUpdate: () => postJSON<{ status: string }>('/api/system/update', {}),
	createAlert: (alert: { message: string; severity?: AlertSeverity; expires_in_minutes?: number }) =>
		postJSON<Alert>('/api/alerts', alert),
	dismissAlert: (id: number) => postJSON<{ status: string }>(`/api/alerts/${id}/dismiss`),
	createChore: (widgetId: string, text: string) => postJSON<Chore>('/api/chores', { widget_id: widgetId, text }),
	completeChore: (id: number) => postJSON<Chore>(`/api/chores/${id}/complete`),
	removeChore: (id: number) => deleteJSON<{ status: string }>(`/api/chores/${id}`),
	createShoppingItem: (widgetId: string, text: string) =>
		postJSON<ShoppingItem>('/api/shopping', { widget_id: widgetId, text }),
	checkShoppingItem: (id: number) => postJSON<ShoppingItem>(`/api/shopping/${id}/check`),
	removeShoppingItem: (id: number) => deleteJSON<{ status: string }>(`/api/shopping/${id}`),
	listRSSFeeds: () => getJSON<RSSFeed[]>('/api/rss/feeds'),
	addRSSFeed: (url: string, name?: string, item_limit?: number) =>
		postJSON<RSSFeed>('/api/rss/feeds', { url, ...(name && { name }), ...(item_limit && { item_limit }) }),
	updateRSSFeed: (id: number, name: string | null, item_limit: number) =>
		patchJSON<RSSFeed>(`/api/rss/feeds/${id}`, { name, item_limit }),
	deleteRSSFeed: (id: number) => deleteJSON<{ status: string }>(`/api/rss/feeds/${id}`),
	calendarStatus: () => getJSON<CalendarStatus>('/api/calendar/status'),
	listCaldavCalendars: () => getJSON<CaldavCalendar[]>('/api/calendar/caldav/calendars'),
	sportsTeams: (league: string) => getJSON<SportsTeamOption[]>(`/api/sports/${encodeURIComponent(league)}/teams`),
	icloudStatus: () => getJSON<IcloudStatus>('/api/icloud/status'),
	startIcloudAuth: () => postJSON<IcloudAuthStartResult>('/api/icloud/auth/start'),
	verifyIcloudAuth: (code: string) => postJSON<IcloudStatus>('/api/icloud/auth/verify', { code }),
	icloudCredentials: () => getJSON<IcloudCredentials>('/api/icloud/credentials'),
	setIcloudCredentials: (username: string, password?: string) =>
		putJSON<IcloudCredentials>('/api/icloud/credentials', { username, ...(password && { password }) }),
	clearIcloudCredentials: () => deleteJSON<{ status: string }>('/api/icloud/credentials'),
	askAssistant: (text: string) =>
		postJSON<{
			text: string;
			action: { widget_id: string; panel: string | null; destination?: string; origin?: string } | null;
		}>('/api/assistant/ask', { text }, 60_000),
	transcribeAudio: (audioBlob: Blob, filename = 'audio.webm') => {
		const fd = new FormData();
		fd.append('file', audioBlob, filename);
		return postFormData<{ text: string }>('/api/assistant/transcribe', fd, 60_000);
	},
	assistantConfig: () => getJSON<AssistantConfig>('/api/assistant/config'),
	assistantTopics: () => getJSON<{ id: string; name: string }[]>('/api/assistant/topics'),
	widgetTypes: () =>
		getJSON<{ type: string; name: string; default_layout: { colSpan: number; rowSpan: number } }[]>(
			'/api/widgets/types',
		),
	addWidget: (type: string, layout: WidgetLayout, tab?: string, ownerUserId?: string) =>
		postJSON<WidgetSummaryMeta>('/api/widgets', {
			type,
			layout,
			...(tab !== undefined && { tab }),
			...(ownerUserId !== undefined && { owner_user_id: ownerUserId }),
		}),
	removeWidget: (id: string) => deleteJSON<{ status: string }>(`/api/widgets/${id}`),
	tilesReport: () => getJSON<TileReportResponse>('/api/reports/tiles'),
	removeDuplicates: (keepId: string, removeIds: string[]) =>
		postJSON<{ results: Record<string, 'ok' | 'hidden' | 'forbidden' | 'missing'> }>('/api/widgets/remove-duplicates', {
			keep_id: keepId,
			remove_ids: removeIds,
		}),
	jellyfinChildren: (id: string, parentId?: string) =>
		getJSON<JellyfinItem[]>(
			parentId
				? `/api/jellyfin/${id}/items?parent_id=${encodeURIComponent(parentId)}`
				: `/api/jellyfin/${id}/libraries`,
		),
	jellyfinItemDetail: (id: string, itemId: string) =>
		getJSON<JellyfinMediaDetail>(`/api/jellyfin/${id}/detail/${itemId}`),
	jellyfinSubtitleUrl: (id: string, itemId: string, streamIndex: number) =>
		apiUrl(`/api/jellyfin/${id}/subtitles/${itemId}/${streamIndex}.vtt`),
	jellyfinImageUrl: (id: string, itemId: string) => apiUrl(`/api/jellyfin/${id}/images/${itemId}`),
	nasaApodImageUrl: (name: string) => apiUrl(`/api/nasa_apod/images/${encodeURIComponent(name)}`),
	jellyfinStreamUrl: (id: string, itemId: string, options?: { audioStreamIndex?: number }) => {
		const base = apiUrl(`/api/jellyfin/${id}/stream/${itemId}`);
		if (options?.audioStreamIndex !== undefined) {
			return `${base}?audio_stream_index=${options.audioStreamIndex}`;
		}
		return base;
	},
	jellyfinHlsMasterUrl: (id: string, itemId: string, options: { playSessionId: string; audioStreamIndex?: number }) => {
		const params = new URLSearchParams({ play_session_id: options.playSessionId });
		if (options.audioStreamIndex !== undefined) {
			params.set('audio_stream_index', String(options.audioStreamIndex));
		}
		return apiUrl(`/api/jellyfin/${id}/hls/${itemId}/master.m3u8?${params.toString()}`);
	},
	jellyfinReportPlaybackStart: (id: string, itemId: string, playSessionId: string) =>
		postJSON<{ status: string }>(
			`/api/jellyfin/${id}/playback-started/${itemId}?play_session_id=${encodeURIComponent(playSessionId)}`,
		),
	jellyfinReportPlaybackProgress: (
		id: string,
		itemId: string,
		playSessionId: string,
		positionSeconds: number,
		isPaused = false,
	) =>
		postJSON<{ status: string }>(
			`/api/jellyfin/${id}/playback-progress/${itemId}?play_session_id=${encodeURIComponent(playSessionId)}&position_seconds=${positionSeconds}&is_paused=${isPaused}`,
		),
	jellyfinStopPlayback: (id: string, itemId: string, playSessionId: string, positionSeconds = 0) =>
		postJSON<{ status: string }>(
			`/api/jellyfin/${id}/playback-stopped/${itemId}?play_session_id=${encodeURIComponent(playSessionId)}&position_seconds=${positionSeconds}`,
		),
	hdhomerunTranscodePresets: () => getJSON<HDHomeRunTranscodePreset[]>('/api/hdhomerun/transcode-presets'),
	// Channel playback_url is a backend-relative proxy path — resolve it
	// against the API base the same way jellyfinImageUrl/jellyfinStreamUrl do.
	hdhomerunPlaybackUrl: (url: string) => (url.startsWith('/') ? apiUrl(url) : url),
	hdhomerunRecordingStreamUrl: (id: string, playUrl: string, options?: { start?: number; audioIndex?: number }) => {
		const params = new URLSearchParams({ url: playUrl });
		if (options?.start !== undefined) params.set('start', String(options.start));
		if (options?.audioIndex !== undefined) params.set('audio_index', String(options.audioIndex));
		return apiUrl(`/api/hdhomerun/${id}/recording-stream?${params.toString()}`);
	},
	hdhomerunRecordingDetail: (
		id: string,
		options: { url: string; recordingId: string; start?: number | null; recordEnd?: number | null },
	) => {
		const params = new URLSearchParams({ url: options.url, recording_id: options.recordingId });
		if (options.start !== undefined && options.start !== null) params.set('start', String(options.start));
		if (options.recordEnd !== undefined && options.recordEnd !== null) {
			params.set('record_end', String(options.recordEnd));
		}
		return getJSON<HDHomeRunRecordingDetail>(`/api/hdhomerun/${id}/recording-detail?${params.toString()}`);
	},
	hdhomerunRecordingCaptionsUrl: (
		id: string,
		options: { url: string; recordingId: string; recordEnd?: number | null },
	) => {
		const params = new URLSearchParams({ url: options.url, recording_id: options.recordingId });
		if (options.recordEnd !== undefined && options.recordEnd !== null) {
			params.set('record_end', String(options.recordEnd));
		}
		return apiUrl(`/api/hdhomerun/${id}/recording-captions.vtt?${params.toString()}`);
	},
	hdhomerunRecordingThumbnailSpriteUrl: (
		id: string,
		options: { url: string; recordingId: string; recordEnd?: number | null },
	) => {
		const params = new URLSearchParams({ url: options.url });
		if (options.recordEnd !== undefined && options.recordEnd !== null) {
			params.set('record_end', String(options.recordEnd));
		}
		return apiUrl(`/api/hdhomerun/${id}/recording-thumbnails/${options.recordingId}.jpg?${params.toString()}`);
	},
	hdhomerunRecordingThumbnailVttUrl: (
		id: string,
		options: { url: string; recordingId: string; recordEnd?: number | null },
	) => {
		const params = new URLSearchParams({ url: options.url });
		if (options.recordEnd !== undefined && options.recordEnd !== null) {
			params.set('record_end', String(options.recordEnd));
		}
		return apiUrl(`/api/hdhomerun/${id}/recording-thumbnails/${options.recordingId}.vtt?${params.toString()}`);
	},
	hdhomerunPlaylistUrl: (id: string, channelNumber: string) => apiUrl(`/api/hdhomerun/${id}/playlist/${channelNumber}`),
	// Admin-only, and slow by design: it test-encodes a short clip through
	// each plausible preset, so budget several seconds.
	hdhomerunHwaccelDiagnostics: (id: string, device?: string) =>
		getJSON<HWAccelDiagnostics>(
			`/api/hdhomerun/${id}/hwaccel-diagnostics${device ? `?device=${encodeURIComponent(device)}` : ''}`,
		),
	addHDHomeRunRecordingRule: (
		id: string,
		rule: {
			series_id: string;
			date_time?: number;
			channel?: string;
			recent_only?: boolean;
			start_padding?: number;
			end_padding?: number;
		},
	) => postJSON<HDHomeRunRecordingRule[]>(`/api/hdhomerun/${id}/recording-rules`, rule),
	deleteHDHomeRunRecordingRule: (id: string, ruleId: string) =>
		deleteJSON<HDHomeRunRecordingRule[]>(`/api/hdhomerun/${id}/recording-rules/${ruleId}`),
	getHDHomeRunGuide: (id: string) => getJSON<HDHomeRunFullGuideChannel[]>(`/api/hdhomerun/${id}/guide`),
	piholeSetBlocking: (id: string, enabled: boolean, timer?: number | null) =>
		postJSON<{ blocking: string; timer: number | null }>(`/api/pihole/${id}/blocking`, {
			enabled,
			timer: timer ?? null,
		}),
	// Network-level integration settings (Pi-hole, Jellyfin, Synology, Asus
	// Router, HDHomeRun, Container) — shared per-device connection config
	// edited once, not per widget instance. See backend/app/api/network_settings.py.
	listNetworkIntegrations: () => getJSON<NetworkIntegration[]>('/api/network-settings'),
	getNetworkIntegration: (type: string) => getJSON<NetworkIntegration>(`/api/network-settings/${type}`),
	listContainerIntegrations: () => getJSON<NetworkIntegration[]>('/api/network-settings/container'),
	updateNetworkIntegration: (type: string, settings: Record<string, unknown>) =>
		patchJSON<NetworkIntegration>(`/api/network-settings/${type}`, settings),
	testNetworkIntegrationConnection: (type: string, settings: Record<string, unknown>) =>
		postJSON<NetworkTestConnectionResult>(`/api/network-settings/${type}/test-connection`, settings),
	// Global (Admin → Settings) integrations; blank values fall back to the
	// stored ones server-side, so a saved secret can be tested as-is.
	testSettingsConnection: (service: string, settings: Record<string, unknown>) =>
		postJSON<NetworkTestConnectionResult>(`/api/settings/${service}/test-connection`, settings),
	testHDHomeRunTunerConnection: (settings: Record<string, unknown>) =>
		postJSON<NetworkTestConnectionResult>('/api/network-settings/hdhomerun/test-tuner-connection', settings),
	testHDHomeRunDvrConnection: (settings: Record<string, unknown>) =>
		postJSON<NetworkTestConnectionResult>('/api/network-settings/hdhomerun/test-dvr-connection', settings),
	createContainerIntegration: (name: string, settings: Record<string, unknown>) =>
		postJSON<NetworkIntegration>('/api/network-settings/container', { name, ...settings }),
	updateContainerIntegration: (id: string, settings: Record<string, unknown>) =>
		patchJSON<NetworkIntegration>(`/api/network-settings/container/${id}`, settings),
	deleteContainerIntegration: (id: string) => deleteJSON<{ status: string }>(`/api/network-settings/container/${id}`),
	testContainerIntegrationConnection: (id: string, settings: Record<string, unknown>) =>
		postJSON<NetworkTestConnectionResult>(`/api/network-settings/container/${id}/test-connection`, settings),
	qbittorrentTestConnection: (id: string, settings: Record<string, unknown>) =>
		postJSON<QBittorrentTestConnectionResult>(`/api/qbittorrent/${id}/test-connection`, settings),
	asusRouterScanPorts: (widgetId: string, ip: string, ports?: number[]) =>
		postJSON<AsusRouterPortScanResult>(`/api/asus-router/${widgetId}/scan-ports`, { ip, ports }),
	asusRouterWakeOnLan: (widgetId: string, mac: string) =>
		postJSON<{ ok: boolean; mac: string; message: string }>(`/api/asus-router/${widgetId}/wake-on-lan`, { mac }),
	asusRouterSetClientBlock: (widgetId: string, mac: string, blocked: boolean) =>
		postJSON<{ ok: boolean; mac: string; blocked: boolean }>(`/api/asus-router/${widgetId}/client-block`, {
			mac,
			blocked,
		}),
	asusRouterSetClientAlias: (widgetId: string, mac: string, alias: string) =>
		postJSON<{ ok: boolean; mac: string; alias: string }>(`/api/asus-router/${widgetId}/client-alias`, {
			mac,
			alias,
		}),
	asusRouterSetStaticLease: (widgetId: string, mac: string, ip: string, name: string, enabled: boolean) =>
		postJSON<{ ok: boolean; mac: string; static: boolean }>(`/api/asus-router/${widgetId}/dhcp-static-lease`, {
			mac,
			ip,
			name,
			enabled,
		}),
	asusRouterPing: (widgetId: string, ip: string) =>
		postJSON<AsusRouterPingResult>(`/api/asus-router/${widgetId}/ping`, { ip }),
	registerDevice: () => postJSON<DeviceRegisterResult>('/api/devices/register'),
	currentDevice: () => getJSON<DeviceInfo>('/api/devices/me'),
	renameDevice: (name: string) => patchJSON<DeviceInfo>('/api/devices/me', { name }),
	listDevices: () => getJSON<DeviceListEntry[]>('/api/devices'),
	deleteDevice: (id: string) => deleteJSON<{ status: string }>(`/api/devices/${id}`),
	listUsers: () => getJSON<UserProfile[]>('/api/users'),
	createUser: (name: string, avatar?: string, pin?: string) =>
		postJSON<CurrentUser>('/api/users', {
			name,
			...(avatar !== undefined && { avatar }),
			...(pin !== undefined && { pin }),
		}),
	loginUser: (id: string, pin?: string) => postJSON<CurrentUser>(`/api/users/${id}/login`, { pin }),
	logoutUser: () => postJSON<{ status: string }>('/api/users/logout'),
	currentUser: () => getJSON<CurrentUser>('/api/users/me'),
	updateUser: (partial: { name?: string; avatar?: string; pin?: string }) =>
		patchJSON<CurrentUser>('/api/users/me', partial),
	deleteUser: () => deleteJSON<{ status: string }>('/api/users/me'),
	getPreferences: () => getJSON<UserPreferences>('/api/users/me/preferences'),
	updatePreferences: (partial: Partial<UserPreferences>) =>
		patchJSON<UserPreferences>('/api/users/me/preferences', partial),
	getScreensaverSettings: () => getJSON<ScreensaverSettings>('/api/screensaver/settings'),
	updateScreensaverSettings: (partial: Partial<ScreensaverSettings>) =>
		patchJSON<ScreensaverSettings>('/api/screensaver/settings', partial),
	ttsVoices: () => getJSON<TTSVoice[]>('/api/tts/voices'),
	synthesizeSpeech: (provider: 'openai' | 'piper', voiceId: string, text: string) =>
		postForBlob('/api/tts/synthesize', { provider, voice_id: voiceId, text }, 45_000),
	setupStatus: () => getJSON<SetupStatus>('/api/setup/status'),
	createSetupAdmin: (name: string, avatar?: string, pin?: string, includeStarterTiles: boolean = true) =>
		postJSON<CurrentUser>('/api/setup/admin', {
			name,
			...(avatar !== undefined && { avatar }),
			...(pin !== undefined && { pin }),
			include_starter_tiles: includeStarterTiles,
		}),
	listHouseholdUsers: () => getJSON<HouseholdUser[]>('/api/admin/users'),
	updateUserRole: (id: string, role: UserRole) => patchJSON<HouseholdUser>(`/api/admin/users/${id}/role`, { role }),
	removeHouseholdUser: (id: string) => deleteJSON<{ status: string }>(`/api/admin/users/${id}`),
};
