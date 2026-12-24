# DLong MedTech website

Source of the DLong MedTech, Inc. website, published with GitHub Pages from the `docs/` folder on `main`.

## Layout

- `src/pages/` – the main content of each page, one file per page. The first line holds the page title and description.
- `src/partials/` – blocks used on more than one page.
- `src/assets/` – stylesheet, script and images, copied to `docs/` unchanged.
- `build.mjs` – wraps each page in the shared head, header and footer and writes `docs/`.
- `docs/` – generated output. Do not edit it by hand.
- `render/` – the Blender scene and the encode script behind the loop at the top of the home page; its finished files are in `src/assets/video/`. See `render/README.md`. `render/share-card.html` is the source of the picture shown when a link to the site is shared.

## Changing the site

1. Edit the files under `src/`.
2. Run `node build.mjs` (Node 18 or later).
3. Open `docs/index.html` in a browser and check the pages.
4. Commit `src/` and `docs/` together and push to `main`. GitHub Pages publishes the change within a few minutes.

## Content

The page text is taken from the former dlongmedtech.com site. Two deliberate differences: on the home page, the "Vascular Simulation Technology" item uses the Technology Platform page's sentence for the same item, because the old home page had template placeholder text there; and the old contact form is replaced by the email address and phone number, because a static site cannot receive form submissions. The address shown is dlong7@dlongmed.com (owner's choice, 2026-12-03).

## Domain

dlongmed.com is registered at Squarespace Domains. Its website records point to GitHub Pages: four A and four AAAA records for `@`, and `www` as a CNAME to `dlongmed.github.io`. `src/assets/CNAME` keeps the custom domain set on every build. The mail records (Google Workspace MX, SPF, DKIM, DMARC) and the verification TXT records in the same DNS zone belong to other services and must stay as they are.

## Search

`src/assets/google431fa7daf7fd68ea.html` proves to Google Search Console that the site belongs to the company. Keep it: the site stays verified only while the file is published.

## Microsoft 365

`src/assets/ms53222298.txt` proves to Microsoft 365 that the company owns dlongmed.com. It is only needed until the domain is verified there and can be removed afterwards.
