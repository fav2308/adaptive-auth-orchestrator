import type { SignalSettings } from '../signals/settings';

/**
 * After a login or a binding on this install: the permission explainers not yet shown here
 * (ONB-11, then ONB-12; LOG-15 "then the permission explainers"), then Home.
 */
export function afterLoginRoute(
  settings: SignalSettings,
): 'PermissionLocation' | 'PermissionRhythm' | 'Home' {
  const next = settings.pendingExplainer();
  if (next === 'location') return 'PermissionLocation';
  if (next === 'rhythm') return 'PermissionRhythm';
  return 'Home';
}
