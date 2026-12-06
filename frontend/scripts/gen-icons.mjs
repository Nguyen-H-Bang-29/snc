import { chromium } from 'playwright';
import { readFileSync } from 'node:fs';

// PNGs are full-bleed and opaque (FINDINGS F3): iOS paints transparent apple-touch-icon corners
// black, and a maskable icon must fill the square (the OS applies its own mask; the artwork stays
// inside the 40 %-radius safe circle). The SVG favicon keeps its rounded corners.
const svg = readFileSync('static/icon.svg', 'utf8').replace(/ rx="\d+"/, '');
const browser = await chromium.launch();
for (const size of [180, 192, 512]) {
	const page = await browser.newPage({ viewport: { width: size, height: size } });
	await page.setContent(
		'<style>html,body{margin:0}</style>' +
			svg.replace('<svg ', '<svg width="' + size + '" height="' + size + '" ')
	);
	await page.screenshot({ path: 'static/icon-' + size + '.png', omitBackground: false });
}
await browser.close();
