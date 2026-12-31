// A dozen lines of routing: the app has a handful of screens, not worth a dependency.
export const route = $state({ path: location.pathname, search: location.search, hash: location.hash });

let scroll: number | null = null;

export function navigate(to: string): void {
  history.replaceState({ ...history.state, scroll: scrollY }, '');
  history.pushState({ inside: true }, '', to);
  scroll = null;
  sync();
  scrollTo(0, 0);
}

/** Where I came from, or `home` when this is the first page. */
export function back(home: string): void {
  if (history.state?.inside) history.back();
  else navigate(home);
}

/** For a page that loads its content: goes back to where I left it. Only works once. */
export function restoreScroll(): void {
  if (scroll !== null) scrollTo(0, scroll);
  scroll = null;
}

function sync(): void {
  route.path = location.pathname;
  route.search = location.search;
  route.hash = location.hash;
}

addEventListener('popstate', (event) => {
  scroll = event.state?.scroll ?? null;
  sync();
});
