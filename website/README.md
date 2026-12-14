# BB10 VoLTE website

A static, bilingual website. The website explains the tool; it does not change the desktop app's interface language.

## Pages and languages

- Chinese: `/index.html`, `/guide.html`, `/guides.html`, `/mobile.html`, `/mobile-installer.html`, `/mobile-manual.html`, `/trials.html`, `/404.html`
- English: `/en/index.html`, `/en/guide.html`, `/en/guides.html`, `/en/mobile.html`, `/en/mobile-installer.html`, `/en/mobile-manual.html`, `/en/trials.html`, `/en/404.html`
- Language URLs are never automatically redirected by JavaScript so search crawlers (which render as `en-US`) can index both Chinese and English routes cleanly via `hreflang`. Neutral 404 pages still localize in place without redirecting.
- The language link preserves query parameters and the current section. Switching also works if storage is blocked.
- Pages, downloads and language links remain available without JavaScript. Appearance preferences use local storage when available.

Both languages use shared CSS and scripts, but each has complete HTML content and localized metadata. Keep section IDs and release data attributes identical between translations. When changing requirements or safety warnings, update both language versions. Do not describe an untested phone, carrier, desktop package or flashing workflow as verified.

## Development

Requires Node.js 20+ and npm.

```sh
npm ci
npm run check
npm test
npm run test:browser
npm run dev
```

`npm test` builds the site and checks static references, section links, release selection, language metadata and safety copy. Browser tests use Microsoft Edge and check both languages, narrow layouts, language preferences, deep links, themes, offline API fallbacks and no-JavaScript content. They start an isolated preview on port 4174 so an already-running development server cannot serve stale routing code. Override that port with `BB10_TEST_PORT` if needed.

`npm run dev` serves the built `dist` directory at `http://127.0.0.1:4173`; run `npm run build` again after source edits. A different local port can be selected with `PORT`.

## Exact-variant progress and tester instructions

`src/compatibility.json` records the open-catalog admission and dated evidence for 16 catalog suffixes, including the unconfirmed SQW100-2 entry. `tests/test_website_variant_matrix.py` compares all 48 carrier decisions with the actual desktop policy. The shared `materials/compatibility-matrix.json` distinguishes tested, untested and historical failed results. All these categories have an activation entry; Root, native-image, SIM and restore prerequisites still apply. Admission is not hardware acceptance.

`scripts/compatibility.mjs` renders the static homepage matrix and both trial pages during the build. It also creates 16 standalone instructions per language, plus two aggregate TXT downloads, under `dist/trials/`. Each copy button uses the same text as its download; no backend or automatic feedback upload is involved. Edit the source data/renderer, not generated `dist` files. The table and downloads work without JavaScript.

Browser checks cover 320–3840 px, both themes, containment of the SMS evidence note, keyboard table scrolling, copy/download equivalence, clipboard denial and no-script forwarding. Windows clipboard line endings are normalized for comparison.

## Publishing

Run `npm run build` and publish `dist` to the existing Cloudflare Pages project `bb10-volte`, production branch `main`. The official domain is https://bb10-volte.octoooo.com/; the Pages domain remains available. The output includes both languages, security headers, the sitemap and redacted `acceptance.json`.

Windows, source and checksum links are pinned to `v0.5.0-r67` in static HTML and `src/site.js`. Primary downloads use the dedicated R2 bucket `bb10-volte-releases` through https://bb10-downloads.octoooo.com/, with matching GitHub alternatives. Upload and anonymously verify all files and checksums before deploying a version update. The GitHub API must not downgrade the curated version or replace its matching R2 URLs. Update both translations, `RELEASE_TAG`, file names and checksums together for maintained platforms. macOS is frozen-updated to `v0.5.0-r66` with irregular follow-ups and is outside the default maintenance scope (phone app and Windows). `MACOS_RELEASE_TAG` currently tracks `v0.5.0-r66`; a later Windows release may keep these Mac links pinned, and releases need not contain a Mac asset. Keep the signed DMG, checksum and verification command in sync with the pinned tag.

No Cloudflare credentials or raw phone evidence belong in this directory. Local builds and browser tests do not publish the website or establish real-phone call compatibility.

## Acceptance illustration

The shared [carrier acceptance graphic](src/assets/carrier-acceptance.png) preserves earlier evidence for three original variants; it is not the complete current model list. It is an illustration, not a photograph of the test session. Exact historical revisions remain in `src/acceptance.json`; the accessible 16-model matrix and evidence links give the current admission and recorded test scope. The image opens at full size on small screens. The [Windows illustration](src/assets/windows-setup.jpg) is a real application screenshot with synthetic, identifier-free demonstration state.

Generated with the built-in image_gen tool. The [edit specification](src/assets/carrier-acceptance.prompt.txt) is included. Update the visual and text together if the acceptance scope changes.

## Rooted phone installation

The bilingual homepage leads to `mobile.html`, with the native BAR/system-installer route as the recommended approach. Mobile pages remain static for BB10 WebKit and separate native package installation, phone-only first installation, everyday standalone use and per-device acceptance. The r67 Windows package bundles mobile 0.2.10.0. macOS downloads are the frozen-updated r66 DMG (0.2.9.0). `guides.html` separates desktop and mobile documentation; `mobile-installer.html` and `mobile-manual.html` provide the two mobile installation entries. Upload and verify all immutable R2 application artifacts before publishing `mobile/latest.json` or deploying the site. Keep firmware on the existing Baidu Netdisk and ZSpace shares. All catalog Q10, Q20, Passport and P’9983 suffixes have an activation entry. Historical evidence remains version-specific; this release has no new phone acceptance and does not invent first-flash recipes for unverified hardware.
