// Mirrors backend/app/plugins/health.py ERROR_CODES, plus `load_failed` for
// when the tile couldn't get a response from our own backend at all.
export type TileErrorCode =
	'unreachable' | 'auth' | 'rate_limited' | 'upstream_error' | 'misconfigured' | 'load_failed';

export interface TileErrorInfo {
	code: TileErrorCode;
	message: string | null;
}

const KNOWN_CODES: ReadonlySet<string> = new Set([
	'unreachable',
	'auth',
	'rate_limited',
	'upstream_error',
	'misconfigured',
	'load_failed',
]);

/** The error a summary/detail payload reports, if any (see the backend's
 * shared `error`/`error_code` contract). */
export function summaryError(data: unknown): TileErrorInfo | null {
	if (!data || typeof data !== 'object') return null;
	const { error, error_code } = data as { error?: unknown; error_code?: unknown };
	if (!error && !error_code) return null;
	const code = typeof error_code === 'string' && KNOWN_CODES.has(error_code) ? error_code : 'upstream_error';
	return { code: code as TileErrorCode, message: typeof error === 'string' ? error : null };
}

/** Describe a failed widget fetch (our own backend 500ing or unreachable). */
export function fetchFailure(err: unknown): TileErrorInfo {
	// Duck-typed rather than `instanceof ApiError` so this module doesn't
	// depend on api.ts (which tile tests mock out wholesale).
	const status = (err as { status?: unknown } | null)?.status;
	if (err instanceof Error && typeof status === 'number') {
		return { code: 'load_failed', message: `HTTP ${status}: ${err.message}` };
	}
	return { code: 'load_failed', message: err instanceof Error ? err.message : null };
}
