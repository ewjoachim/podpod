// A dozen lines of routing: the app has four screens, not worth a dependency.
export const route = $state({ path: location.pathname, search: location.search });

export function navigate(to: string): void {
  history.pushState({}, '', to);
  sync();
}

function sync(): void {
  route.path = location.pathname;
  route.search = location.search;
}

addEventListener('popstate', sync);
