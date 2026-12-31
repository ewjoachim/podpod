/** Which of Apple's directories to look in. */
export const country = new Intl.Locale(navigator.language).region;

/** The details page of a podcast, followed or not. `name` is shown while its feed is opened. */
export function podcastPath(url: string, name: string): string {
  return `/podcast?${new URLSearchParams({ url, name })}`;
}
