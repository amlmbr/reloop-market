/** Groupe des écrans principaux : un seul écran monté à la fois (la navigation visible est dans la coque). */
import React from 'react';
import { Slot } from 'expo-router';

/** La navigation visible (latérale, rail, barre inférieure, tiroir) est portée par la coque de la racine ; ce groupe ne garde que le routage (un seul écran monté à la fois). */
export default function TabsLayout() {
  return <Slot />;
}
