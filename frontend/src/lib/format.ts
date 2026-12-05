/** Shared number formatting for tiles (binary units, matching what NAS and
 *  router UIs show). */

const BYTE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];

export function formatBytes(bytes: number, fractionDigits = 1): string {
	if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
	let value = bytes;
	let unit = 0;
	while (value >= 1024 && unit < BYTE_UNITS.length - 1) {
		value /= 1024;
		unit++;
	}
	return unit === 0 ? `${value} B` : `${value.toFixed(fractionDigits)} ${BYTE_UNITS[unit]}`;
}

/** Bytes per second → a compact bit rate ("12.3 Mbps"). */
export function formatBitRate(bytesPerSecond: number): string {
	const bits = Math.max(0, bytesPerSecond) * 8;
	if (bits >= 1e9) return `${(bits / 1e9).toFixed(1)} Gbps`;
	if (bits >= 1e6) return `${(bits / 1e6).toFixed(1)} Mbps`;
	if (bits >= 1e3) return `${(bits / 1e3).toFixed(0)} Kbps`;
	return `${bits.toFixed(0)} bps`;
}

/** Seconds → "3d 4h", "5h 12m" or "7m". */
export function formatDuration(totalSeconds: number): string {
	const s = Math.max(0, Math.floor(totalSeconds));
	const days = Math.floor(s / 86400);
	const hours = Math.floor((s % 86400) / 3600);
	const minutes = Math.floor((s % 3600) / 60);
	if (days > 0) return `${days}d ${hours}h`;
	if (hours > 0) return `${hours}h ${minutes}m`;
	return `${minutes}m`;
}

const RELATIVE_UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
	['day', 86400],
	['hour', 3600],
	['minute', 60],
];

/** ISO timestamp → "12 minutes ago" in the given locale. */
export function formatRelativeTime(iso: string, locale?: string | null, now: number = Date.now()): string {
	const seconds = Math.round((new Date(iso).getTime() - now) / 1000);
	const format = new Intl.RelativeTimeFormat(locale ?? undefined, { numeric: 'auto' });
	for (const [unit, size] of RELATIVE_UNITS) {
		if (Math.abs(seconds) >= size) return format.format(Math.trunc(seconds / size), unit);
	}
	return format.format(0, 'minute');
}
