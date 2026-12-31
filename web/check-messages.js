// Paraglide falls back to English for a missing text. Here it's an error.
import { readFileSync } from 'node:fs';

const read = (name) => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'));
const { baseLocale, locales } = read('project.inlang/settings.json');
const texts = Object.fromEntries(locales.map((locale) => [locale, read(`messages/${locale}.json`)]));
for (const locale of locales) {
  const missing = Object.keys(texts[baseLocale]).filter((key) => !texts[locale][key]);
  if (missing.length) {
    console.error(`messages/${locale}.json has no text for: ${missing.join(', ')}`);
    process.exitCode = 1;
  }
}
