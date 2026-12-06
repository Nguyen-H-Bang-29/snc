import { self } from '$app/service-worker';
import { version } from '$app/env';
import { immutable, assets } from '$app/manifest';
import { resolve } from '$app/paths';

// Per-deploy cache; old caches are dropped on activate, so a deploy never serves stale JS.
const CACHE = `snc-${version}`;
const SHELL = resolve('/200.html' as '/');
const ASSETS = [...immutable, ...assets].map((a) => resolve(a.path as '/'));

self.addEventListener('install', (event) => {
	event.waitUntil(caches.open(CACHE).then((c) => c.addAll([...ASSETS, SHELL])));
});

self.addEventListener('activate', (event) => {
	event.waitUntil(
		caches
			.keys()
			.then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
	);
});

self.addEventListener('fetch', (event) => {
	const req = event.request;
	const url = new URL(req.url);
	// API data is private and must be fresh (payment status, RSVPs): never cache it.
	if (
		req.method !== 'GET' ||
		url.origin !== self.location.origin ||
		url.pathname.startsWith('/api/')
	)
		return;

	if (ASSETS.includes(url.pathname)) {
		event.respondWith(caches.match(url.pathname).then((r) => r ?? fetch(req)));
	} else if (req.mode === 'navigate') {
		// SPA: network first so a new deploy is picked up; offline falls back to the cached shell.
		event.respondWith(
			fetch(req).catch(async () => (await caches.match(SHELL)) ?? Response.error())
		);
	}
});
