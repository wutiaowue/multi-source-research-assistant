export type AppRoute = 'primary' | 'settings'
export const SETTINGS_HASH = '#/settings'

export function parseRoute(hash: string): AppRoute {
  return hash.split('?', 1)[0] === SETTINGS_HASH ? 'settings' : 'primary'
}
