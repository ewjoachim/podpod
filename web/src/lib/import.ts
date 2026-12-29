export type ImportEntry = { url: string | null; title: string | null };

/** One show per line, as the Shortcut writes them: `<feed URL> <title>`, no URL for Apple-only shows. */
export function parseFragment(hash: string): ImportEntry[] {
  if (!hash.startsWith('#feeds=')) return [];
  let text = hash.slice('#feeds='.length);
  try {
    text = decodeURIComponent(text);
  } catch {
    return [];
  }
  const entries = text.split(/\r?\n/).map((line) => {
    const [, url, title] = line.trim().match(/^(\S+:\/\/\S+)?\s*(.*)$/)!;
    return { url: url || null, title: title || null };
  });
  return unique(entries.filter((e) => e.url || e.title));
}

export function parseOpml(xml: string): ImportEntry[] {
  const outlines = new DOMParser().parseFromString(xml, 'text/xml').querySelectorAll('outline[xmlUrl]');
  return unique(
    [...outlines].map((o) => ({
      url: o.getAttribute('xmlUrl')!.trim() || null,
      title: o.getAttribute('title') || o.getAttribute('text'),
    })),
  );
}

function unique(entries: ImportEntry[]): ImportEntry[] {
  return [...new Map(entries.map((e) => [e.url ?? `title:${e.title}`, e])).values()];
}
