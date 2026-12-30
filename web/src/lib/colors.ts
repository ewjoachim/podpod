const HUES = 8;

/** Each show keeps one of the colours in app.css, picked from its id. */
export function hue(subscriptionId: string): string {
  let hash = 0;
  for (const char of subscriptionId) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return `hue-${hash % HUES}`;
}
