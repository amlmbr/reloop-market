/** Pages d'information : fonctionnement, confidentialité, conditions, crédits des médias. Elles décrivent ce que le code fait réellement et disent ce qui manque. */
import React from 'react';
import { Linking, Pressable } from 'react-native';
import { router } from 'expo-router';
import { Button, Card, Screen, Text, useLang } from '@reloop/ui';
import { colors, spacing } from '@reloop/design-tokens';
import { MEDIA_CREDITS } from '../services/mediaCredits';

function Topics({ testID, intro, topics, children }: { testID: string; intro: string; topics: [string, string][]; children?: React.ReactNode }) {
  useLang();
  return (
    <Screen testID={testID} scroll>
      <Text muted>{intro}</Text>
      {topics.map(([title, text]) => (
        <Card key={title} style={{ gap: spacing.xs }}>
          <Text variant="heading">{title}</Text>
          <Text>{text}</Text>
        </Card>
      ))}
      {children}
    </Screen>
  );
}

export function AboutPage() {
  return (
    <Topics testID="about" intro="ReLoop Market aide à remettre un équipement en service avec des pièces de réemploi ou reconditionnées."
      topics={[
        ['1. Rechercher', 'Par désignation, référence, référence fabricant, secteur ou catégorie. Le catalogue publié se consulte sans compte.'],
        ['2. Consulter les informations', 'La fiche indique la nature et l’état, le prix, les caractéristiques connues, les compatibilités documentées et l’origine de chaque photo. Une information inconnue est dite « Non renseigné ».'],
        ['3. Commander', 'Avec un compte : la disponibilité réelle est affichée et le stock est réservé au moment de la confirmation, le temps du paiement.'],
        ['4. Suivre', 'L’espace personnel suit les commandes, les livraisons et les demandes de réparation.'],
        ['Réparation et assistance', 'Une demande de réparation propose des pièces compatibles et disponibles, à accepter une par une. Un assistant répond aux questions sur vos données ; il ne commande et ne paie rien à votre place.'],
      ]}>
      <Button testID="about-catalog" label="Explorer le catalogue" onPress={() => router.navigate('/catalog')} />
    </Topics>
  );
}

export function PrivacyPage() {
  return (
    <Topics testID="privacy" intro="Ce que cette application de démonstration enregistre. Aucune politique de confidentialité juridique n'a été rédigée ni validée."
      topics={[
        ['Identité et connexion', 'Gérées par Keycloak : identifiant, mot de passe et adresse e-mail de connexion. L’application ne voit jamais le mot de passe.'],
        ['Compte client', 'La fiche client (nom ou entreprise, e-mail de contact, téléphone, adresse), les commandes, les paiements simulés ou de test, les livraisons et les demandes de réparation. Aucune donnée de carte n’est saisie dans ReLoop.'],
        ['Activité', 'Connecté, le contenu du panier (sans prix) est signalé au serveur pour repérer les paniers abandonnés. Les conversations avec l’assistant sont enregistrées.'],
        ['Sur cet appareil', 'Panier, favoris, langue et thème sont conservés dans le navigateur.'],
        ['Destinataires', 'Les e-mails de démonstration sont captés localement et ne partent pas sur Internet.'],
      ]} />
  );
}

export function TermsPage() {
  return (
    <Topics testID="terms" intro="Aucune condition générale de vente ou d'utilisation n'a été rédigée pour cette démonstration."
      topics={[
        ['Démonstration', 'Les références, prix et stocks sont synthétiques. Aucune vente réelle n’est conclue et aucun paiement réel n’est encaissé.'],
        ['Compatibilité', 'Une compatibilité de démonstration ne constitue pas une garantie commerciale. ReLoop n’affirme aucune certification ni aptitude à l’installation.'],
        ['Informations manquantes', 'Vendeur, adresse, contact, droit de rétractation, garanties et tribunaux compétents restent à définir avant toute mise en vente.'],
      ]} />
  );
}

export function CreditsPage() {
  useLang();
  return (
    <Screen testID="credits" scroll>
      <Text muted>Photographies du jeu de démonstration : ce sont des illustrations de famille, avec leur auteur et leur licence.</Text>
      {MEDIA_CREDITS.map((c) => (
        <Card key={c.id} style={{ gap: spacing.xs }}>
          <Text variant="small">{c.credit}</Text>
          <Pressable accessibilityRole="link" onPress={() => void Linking.openURL(c.source)}><Text variant="caption" style={{ color: colors.accentStrong, textDecorationLine: 'underline' }}>Page d'origine et licence</Text></Pressable>
        </Card>
      ))}
    </Screen>
  );
}
