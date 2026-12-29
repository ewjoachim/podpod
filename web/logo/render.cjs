// Render an SVG to PNG with Playwright: node web/logo/render.cjs in.svg out.png SIZE
const { chromium } = require('playwright'); const fs = require('fs');
(async () => {
  const [svgPath, out, size, bg] = process.argv.slice(2);
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: +size, height: +size } });
  await p.setContent(`<html><body style="margin:0;background:${bg || 'transparent'}">${fs.readFileSync(svgPath, 'utf8').replace('<svg ', `<svg width="${size}" height="${size}" `)}</body></html>`);
  await p.screenshot({ path: out, omitBackground: !bg }); await b.close();
})();
