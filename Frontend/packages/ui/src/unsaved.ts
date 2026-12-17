/**
 * Formulaire modifié non enregistré : on prévient avant de le quitter. La coque appelle `confirmLeave()` avant de naviguer ; le navigateur avertit aussi à l'actualisation
 * ou à la fermeture (web). Natif : seule la navigation de l'application est couverte.
 */
import React from 'react';
import { Alert, Platform } from 'react-native';
import { t } from './i18n';

let dirty = false;
const QUESTION = 'Des modifications ne sont pas enregistrées. Quitter sans les enregistrer ?';

/** `true` si on peut quitter (rien à perdre, ou l'utilisateur l'accepte). */
export function confirmLeave(): Promise<boolean> {
  if (!dirty) return Promise.resolve(true);
  if (Platform.OS === 'web') {
    const ok = (globalThis as { confirm?: (m: string) => boolean }).confirm?.(t(QUESTION)) ?? true;
    if (ok) dirty = false;
    return Promise.resolve(ok);
  }
  return new Promise((resolve) => Alert.alert(t(QUESTION), undefined, [
    { text: t('Rester'), style: 'cancel', onPress: () => resolve(false) },
    { text: t('Quitter'), style: 'destructive', onPress: () => { dirty = false; resolve(true); } },
  ]));
}

export function useUnsavedGuard(isDirty: boolean): void {
  React.useEffect(() => {
    dirty = isDirty;
    if (!isDirty || Platform.OS !== 'web') return () => { dirty = false; };
    const warn = (e: { preventDefault(): void; returnValue?: string }) => { e.preventDefault(); e.returnValue = ''; };
    const w = globalThis as unknown as { addEventListener(n: string, f: typeof warn): void; removeEventListener(n: string, f: typeof warn): void };
    w.addEventListener('beforeunload', warn);
    return () => { dirty = false; w.removeEventListener('beforeunload', warn); };
  }, [isDirty]);
}
