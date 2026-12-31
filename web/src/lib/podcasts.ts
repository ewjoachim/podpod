import { getLocale } from '../paraglide/runtime.js';

/** Which of Apple's directories to look in. */
export const country = new Intl.Locale(navigator.language).region;

/** The details page of a podcast, followed or not. `name` is shown while its feed is opened. */
export function podcastPath(url: string, name: string): string {
  return `/podcast?${new URLSearchParams({ url, name })}`;
}

/** The other podcasts by whoever makes the one at `url`. */
export function creatorPath(name: string, url: string): string {
  return `/creator?${new URLSearchParams({ name, url })}`;
}

export function categoryName({ name, french }: { name: string; french?: string | null }): string {
  return (getLocale() === 'fr' && french) || name;
}
