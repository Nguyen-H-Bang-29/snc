import { defineEnvVars } from '@sveltejs/kit/env';

export const variables = defineEnvVars({
	PUBLIC_GOOGLE_ENABLED: {
		public: true,
		// Build-time: a disabled Google button is dead-code-eliminated from the bundle.
		static: true,
		description:
			'"true" shows "Sign in with Google". Off this iteration (SPEC v0.11 §4): the API 404s when unconfigured.',
		schema: (value) => value === 'true'
	}
});
