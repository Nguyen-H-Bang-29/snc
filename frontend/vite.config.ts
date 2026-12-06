import { defineConfig } from 'vitest/config';
import { playwright } from '@vitest/browser-playwright';
import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';

export default defineConfig({
	plugins: [
		sveltekit({
			compilerOptions: {
				// Force runes mode for the project, except for libraries. Can be removed in svelte 6.
				runes: ({ filename }) =>
					filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},
			// SPA: every non-asset URL is served 200.html; Caddy does the same in prod (try_files).
			adapter: adapter({ fallback: '200.html' })
		})
	],
	server: {
		// Same-origin in prod (the API serves the SPA, SPEC §7); in dev, proxy /api to FastAPI.
		// /media: the backend's local media store in dev (QR images; a CDN origin in prod, SPEC §4 Media).
		proxy: {
			'/api': process.env.SNC_API_ORIGIN ?? 'http://localhost:8000',
			'/media': process.env.SNC_API_ORIGIN ?? 'http://localhost:8000'
		},
		// e2e builds write build/ while dev runs; watching it causes reload storms.
		watch: { ignored: ['**/build/**'] }
	},
	test: {
		expect: { requireAssertions: true },
		projects: [
			{
				extends: './vite.config.ts',
				test: {
					name: 'client',
					browser: {
						enabled: true,
						provider: playwright(),
						instances: [{ browser: 'chromium', headless: true }]
					},
					include: ['src/**/*.svelte.{test,spec}.{js,ts}'],
					exclude: ['src/lib/server/**']
				}
			},

			{
				extends: './vite.config.ts',
				test: {
					name: 'server',
					environment: 'node',
					include: ['src/**/*.{test,spec}.{js,ts}'],
					exclude: ['src/**/*.svelte.{test,spec}.{js,ts}']
				}
			}
		]
	}
});
