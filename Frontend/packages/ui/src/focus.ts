/**
 * Équivalent de :focus-visible pour react-native-web : l'anneau de focus n'apparaît que si le dernier geste est une touche (Tab, flèches…),
 * pas après un clic ou un toucher. Les champs de saisie gardent leur bordure de focus. Sans effet en natif (pas de `document`).
 */
let keyboardModality = true;
if (typeof document !== 'undefined') {
  document.addEventListener('keydown', () => { keyboardModality = true; }, true);
  document.addEventListener('pointerdown', () => { keyboardModality = false; }, true);
}
export const isKeyboardFocus = (): boolean => keyboardModality;
