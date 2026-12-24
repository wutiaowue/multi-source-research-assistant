export type SettingsSection = 'general' | 'models' | 'services'
export type AppRoute = { view: 'primary' } | { view: 'settings'; section: SettingsSection }
export const SETTINGS_HASH = '#/settings'

export function settingsHash(section: SettingsSection): string {
  return SETTINGS_HASH + '/' + section
}

export function parseRoute(hash: string): AppRoute {
  const path = hash.split('?', 1)[0]
  if (path === SETTINGS_HASH || path === settingsHash('general')) return { view: 'settings', section: 'general' }
  if (path === settingsHash('models')) return { view: 'settings', section: 'models' }
  if (path === settingsHash('services')) return { view: 'settings', section: 'services' }
  return { view: 'primary' }
}
