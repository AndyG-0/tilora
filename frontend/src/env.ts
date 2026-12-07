import { defineEnvVars } from '@sveltejs/kit/env';

export const variables = defineEnvVars({
	PUBLIC_API_BASE_URL: {
		public: true,
		description:
			"Origin of the Tilora backend API, read when the frontend server starts. Empty or unset means the browser calls /api on the frontend's own origin.",
		// Optional: unset is fine (same-origin /api).
		schema: (value) => value,
	},
});
