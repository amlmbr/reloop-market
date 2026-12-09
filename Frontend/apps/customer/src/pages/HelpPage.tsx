/** Aide : réponses courtes sur le fonctionnement de la démonstration. */
import React from 'react';
import { Card, Screen, Text } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';

const TOPICS: { id: string; title: string; text: string }[] = [
  { id: 'cart', title: 'Panier et réservation', text: "Ajouter une pièce au panier ne réserve pas le stock. Le stock est réservé 30 minutes seulement quand vous confirmez la commande, le temps du paiement." },
  { id: 'payment', title: 'Paiement', text: "Dans cet environnement de démonstration, le paiement est simulé : aucune carte n'est demandée ni débitée." },
  { id: 'compat', title: 'Compatibilité', text: "Seules les compatibilités marquées « Validée » sont garanties. Les autres sont données à titre indicatif : vérifiez la référence de votre équipement." },
  { id: 'images', title: 'Visuels', text: "Les images du catalogue de démonstration sont des illustrations indicatives, pas des photographies de la pièce." },
  { id: 'repairs', title: 'Réparations', text: "Dans « Mes réparations », décrivez votre panne : le service propose des pièces avec l'explication de la correspondance. Rien n'est réservé tant que vous n'avez pas accepté une proposition." },
  { id: 'account', title: 'Connexion', text: "La connexion est hébergée par Keycloak : l'application ne voit ni ne stocke votre mot de passe." },
];

export default function Help() {
  return (
    <Screen testID="help" scroll>
      <Text variant="small" muted>Réponses courtes sur le fonctionnement de la boutique de démonstration. Aucun support en ligne n'est branché : cette page ne propose donc ni chat ni formulaire de contact.</Text>
      {TOPICS.map((t) => (
        <Card key={t.id} testID={`help-${t.id}`} style={{ gap: spacing.xs }}>
          <Text variant="heading">{t.title}</Text>
          <Text>{t.text}</Text>
        </Card>
      ))}
    </Screen>
  );
}
