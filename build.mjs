// Builds the DLong MedTech website into docs/, which GitHub Pages serves.
// src/pages/*.html hold each page's main content; the shared head, header and footer
// are written here once. src/assets/ is copied as is. Run: node build.mjs
import { readFileSync, writeFileSync, readdirSync, rmSync, mkdirSync, cpSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, 'src');
const out = join(here, 'docs');

const NAV = [
  ['about-us.html', 'About Us'],
  ['products.html', 'Products'],
  ['clinical-needs.html', 'Clinical Needs'],
  ['technology-platform.html', 'Technology Platform'],
  ['news.html', 'News'],
  ['contact-us.html', 'Contact Us'],
];

// The stylesheet, script and hero video addresses carry a hash of the file, so a browser never pairs a
// newly published page with an older copy of one of them that it still has in its cache.
const stamped = (name) => `${name}?v=${createHash('sha256').update(readFileSync(join(src, 'assets', name))).digest('hex').slice(0, 10)}`;
const CSS = stamped('styles.css');
const JS = stamped('main.js');

const esc = (s) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
const current = (file, href) => (file === href ? ' aria-current="page"' : '');

const headerNav = (file) => NAV.map(([href, label], i) =>
  `        <li><a${i === NAV.length - 1 ? ' class="nav-cta"' : ''} href="${href}"${current(file, href)}>${label}</a></li>`).join('\n');

const footerNav = (file) => NAV.map(([href, label]) =>
  `        <li><a href="${href}"${current(file, href)}>${label}</a></li>`).join('\n');

const crumbs = (file) => {
  const label = (NAV.find(([href]) => href === file) || [])[1];
  return `<nav class="crumbs" aria-label="Breadcrumb"><a href="index.html">Home</a><span aria-hidden="true">/</span><span aria-current="page">${label}</span></nav>`;
};

const partials = {
  backdrop: '<canvas class="vessel" data-mode="calm" aria-hidden="true"></canvas>\n  <div class="hero-fade" aria-hidden="true"></div>',
  contact: readFileSync(join(src, 'partials', 'contact-list.html'), 'utf8').trim(),
};

function render(file, meta, body) {
  const main = body
    .replace(/@@backdrop/g, partials.backdrop)
    .replace(/@@contact/g, partials.contact)
    .replace(/@@crumbs/g, crumbs(file))
    .replace(/"(video\/[^"?]+\.\w+)"/g, (_, name) => `"${stamped(name)}"`)
    .trim();
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(meta.title)}</title>
<meta name="description" content="${esc(meta.description)}">
<meta name="theme-color" content="#040b1a">
<link rel="icon" type="image/png" href="img/logo.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,650&family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="${CSS}">
</head>
<body>

<a class="skip" href="#main">Skip to content</a>

<header class="site-header">
  <div class="wrap header-row">
    <a class="brand" href="index.html" aria-label="DLong MedTech home"><img src="img/logo.png" alt="DLong" width="640" height="325"><span>MedTech</span></a>
    <button class="menu-toggle" type="button" aria-expanded="false" aria-controls="site-nav"><span class="bars" aria-hidden="true"></span><span class="sr">Menu</span></button>
    <nav class="site-nav" id="site-nav" aria-label="Main">
      <ul>
${headerNav(file)}
      </ul>
    </nav>
  </div>
</header>

<main id="main">

${main}

</main>

<footer class="site-footer">
  <div class="wrap footer-grid">
    <div class="footer-brand">
      <img src="img/logo.png" alt="DLong" width="640" height="325" loading="lazy">
      <p>DLong MedTech Inc.<br>15042 Parkway Loop, Ste. A, Tustin, CA, 92780</p>
    </div>
    <nav class="footer-nav" aria-label="Footer">
      <ul>
${footerNav(file)}
      </ul>
    </nav>
  </div>
  <div class="wrap footer-row">
    <p>Copyright &copy; 2026 DLong MedTech - All Rights Reserved.</p>
  </div>
</footer>

<script src="${JS}" defer></script>

</body>
</html>
`;
}

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
cpSync(join(src, 'assets'), out, { recursive: true });
writeFileSync(join(out, '.nojekyll'), '');

const pagesDir = join(src, 'pages');
const files = readdirSync(pagesDir).filter((f) => f.endsWith('.html')).sort();
for (const file of files) {
  const text = readFileSync(join(pagesDir, file), 'utf8');
  const m = text.match(/^<!--\s*(\{[\s\S]*?\})\s*-->\s*/);
  if (!m) throw new Error(`${file}: missing the meta comment on the first line`);
  const meta = JSON.parse(m[1]);
  writeFileSync(join(out, file), render(file, meta, text.slice(m[0].length)));
  console.log('built', file);
}
