// A dozen lines of routing: the app has a handful of screens, not worth a dependency.
export const route = $state({ path: location.pathname, search: location.search, hash: location.hash });

export function navigate(to: string): void {
  history.pushState({}, '', to);
  sync();
}

function sync(): void {
  route.path = location.pathname;
  route.search = location.search;
  route.hash = location.hash;
}

addEventListener('popstate', sync);
