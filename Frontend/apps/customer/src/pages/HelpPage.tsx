/** Aide : réponses courtes sur le fonctionnement de la démonstration. */
import React from 'react';
import { useLocalSearchParams } from 'expo-router';
import { Card, Screen, Text, useLang } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';

const TOPICS: { id: string; title: string; text: string }[] = [
  { id: 'cart', title: 'Panier et réservation', text: "Ajouter une pièce au panier ne réserve pas le stock. Le stock est réservé 30 minutes seulement quand vous confirmez la commande, le temps du paiement." },
  { id: 'payment', title: 'Paiement', text: "Dans cet environnement de démonstration, le paiement est simulé : aucune carte n'est demandée ni débitée." },
  { id: 'compat', title: 'Compatibilité', text: "Seules les compatibilités marquées « Validée » sont garanties. Les autres sont données à titre indicatif : vérifiez la référence de votre équipement." },
  { id: 'delivery', title: 'Livraison', text: "Après confirmation du paiement, un ticket de livraison est émis et le suivi est visible dans « Mes commandes ». Cette démonstration ne calcule aucun frais de livraison et ne demande pas d'adresse à la commande." },
  { id: 'returns', title: 'Annulation et retours', text: "Une commande peut être annulée tant que le livreur n'a pas pris le colis : le paiement est alors remboursé (simulation). Aucun parcours de retour d'une pièce livrée n'est proposé dans cette version." },
  { id: 'images', title: 'Visuels', text: "Les photographies montrent des pièces de la même famille, pas la pièce vendue ; l'auteur et la licence sont indiqués. Sans photo adaptée : « Photo indisponible »." },
  { id: 'repairs', title: 'Réparations', text: "Dans « Mes réparations », décrivez votre panne : le service propose des pièces avec l'explication de la correspondance. Rien n'est réservé tant que vous n'avez pas accepté une proposition." },
  { id: 'account', title: 'Connexion', text: "La connexion est hébergée par Keycloak : l'application ne voit ni ne stocke votre mot de passe." },
];

export default function Help() {
  useLang();
  const { topic } = useLocalSearchParams<{ topic?: string }>();   // lien du pied de page : la rubrique demandée vient en tête   // réaffiche montants, dates et textes au changement de langue
  return (
    <Screen testID="help" scroll>
      <Text variant="small" muted>Réponses courtes sur le fonctionnement de la boutique de démonstration. Aucun support en ligne n'est branché : cette page ne propose donc ni chat ni formulaire de contact.</Text>
      {[...TOPICS].sort((a, b) => Number(b.id === topic) - Number(a.id === topic)).map((item) => (
        <Card key={item.id} testID={`help-${item.id}`} style={[{ gap: spacing.xs }, item.id === topic ? { borderColor: colors.accent, borderWidth: 2 } : null]}>
          <Text variant="heading">{item.title}</Text>
          <Text>{item.text}</Text>
        </Card>
      ))}
    </Screen>
  );
}
