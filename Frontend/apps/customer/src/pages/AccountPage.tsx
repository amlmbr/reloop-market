/** Profil : identité de connexion (gérée par Keycloak), fiche client (gérée par ReLoop), préférences personnelles. Aucun rôle ni rattachement n'est modifiable ici. */
import React, { useEffect, useState } from 'react';
import { Linking, Platform, View } from 'react-native';
import { router } from 'expo-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { describeError } from '@reloop/api-client';
import { Badge, Button, Card, ErrorState, LanguageSwitch, LoadingList, Notice, Screen, Text, TextField, ThemeToggle, confirmLeave, useLang, useUnsavedGuard } from '@reloop/ui';
import { spacing } from '@reloop/design-tokens';
import type { Customer } from '@reloop/shared-types';
import { useAuth } from '@reloop/auth';
import { useApi } from '../api/ApiProvider';
import { config } from '../api/config';

type Form = { name: string; email: string; contact_name: string; phone: string; address_line1: string; postal_code: string; city: string; country_code: string };
const EMPTY: Form = { name: '', email: '', contact_name: '', phone: '', address_line1: '', postal_code: '', city: '', country_code: 'FR' };
const toForm = (c: Customer | null): Form => (c ? { name: c.company_name ?? '', email: c.email ?? '', contact_name: c.contact_name ?? '', phone: c.phone ?? '', address_line1: c.address_line1 ?? '',
  postal_code: c.postal_code ?? '', city: c.city ?? '', country_code: c.country_code ?? 'FR' } : EMPTY);
const CONTACT: [keyof Form, string][] = [['contact_name', 'Nom du contact'], ['phone', 'Téléphone'], ['address_line1', 'Adresse'], ['postal_code', 'Code postal'], ['city', 'Ville'], ['country_code', 'Pays (2 lettres)']];

function ProfileCard() {
  const api = useApi();
  const cache = useQueryClient();
  const q = useQuery({ queryKey: ['my-profile'], queryFn: () => api.myProfile() });
  const [form, setForm] = useState<Form>(EMPTY);
  const [errors, setErrors] = useState<Partial<Record<keyof Form, string>>>({});
  const [saved, setSaved] = useState(false);
  const stored = toForm(q.data ?? null);
  useEffect(() => { if (q.data !== undefined) setForm(toForm(q.data)); }, [q.data]);
  const creating = q.data === null;
  const dirty = q.data !== undefined && JSON.stringify(form) !== JSON.stringify(stored);
  useUnsavedGuard(dirty);
  const save = useMutation({
    mutationFn: () => api.saveMyProfile(Object.fromEntries(Object.entries(form).filter(([k]) => creating || (k !== 'name' && k !== 'email')))),
    onSuccess: (c) => { cache.setQueryData(['my-profile'], c); setSaved(true); },
  });
  const set = (k: keyof Form) => (v: string) => { setSaved(false); setForm((f) => ({ ...f, [k]: v })); };
  const submit = () => {
    const found: Partial<Record<keyof Form, string>> = {};
    if (creating && !form.name.trim()) found.name = 'Ce champ est requis.';
    if (creating && !/^\S+@\S+\.\S+$/.test(form.email.trim())) found.email = 'Indiquez une adresse e-mail valide.';
    if (!/^[A-Za-z]{2}$/.test(form.country_code.trim())) found.country_code = 'Deux lettres, par exemple FR.';
    setErrors(found);
    if (Object.keys(found).length === 0) save.mutate();
  };
  if (q.isLoading) return <LoadingList rows={2} testID="profile-loading" />;
  if (q.isError) return <ErrorState testID="profile-error" message={describeError(q.error)} onRetry={() => void q.refetch()} />;
  return (
    <Card testID="profile-card" style={{ gap: spacing.md }}>
      <Text variant="heading">Mes coordonnées</Text>
      <Text variant="caption" muted>{creating ? "Aucune fiche client n'est encore associée à ce compte : créez-la pour pouvoir commander." : "Le nom (ou l'entreprise) et l'e-mail de contact ne se modifient pas ici."}</Text>
      {creating ? (
        <>
          <TextField testID="profile-name" label="Nom et prénom" value={form.name} error={errors.name} onChangeText={set('name')} />
          <TextField testID="profile-email" label="E-mail de contact" value={form.email} error={errors.email} onChangeText={set('email')} autoCapitalize="none" keyboardType="email-address" />
          <Text variant="caption" muted>Cette adresse n'est pas vérifiée : aucun service d'envoi d'e-mail n'est configuré.</Text>
        </>
      ) : (
        <View style={{ gap: 2 }}>
          <Text testID="profile-name-value">{form.name}</Text>
          <Text muted testID="profile-email-value">{form.email}</Text>
          <Badge label={q.data?.customer_type === 'INDIVIDUAL' ? 'Particulier' : 'Professionnel'} tone="neutral" />
        </View>
      )}
      {CONTACT.map(([key, label]) => <TextField key={key} testID={`profile-${key}`} label={label} value={form[key]} error={errors[key]} onChangeText={set(key)} />)}
      {save.isError ? <Notice tone="danger" testID="profile-save-error">{describeError(save.error)}</Notice> : null}
      {saved && !dirty ? <Notice tone="success" testID="profile-saved">Modifications enregistrées.</Notice> : null}
      <View style={{ flexDirection: 'row', gap: spacing.md, flexWrap: 'wrap' }}>
        <Button testID="profile-save" label={creating ? 'Créer ma fiche' : 'Enregistrer'} loading={save.isPending} disabled={!dirty} onPress={submit} />
        <Button testID="profile-cancel" label="Annuler les modifications" variant="secondary" disabled={!dirty} onPress={() => { setForm(stored); setErrors({}); }} />
      </View>
    </Card>
  );
}

export default function Account() {
  useLang();
  const { status, user, signIn, signOut, error } = useAuth();
  const leave = (action: () => void) => void confirmLeave().then((ok) => { if (ok) action(); });
  return (
    <Screen testID="account" scroll>
      <Card style={{ gap: spacing.md }}>
        <Text variant="title">Mon compte</Text>
        {status === 'signedIn' ? (
          <>
            <Badge label="Connecté" tone="success" />
            <Text testID="account-username">Utilisateur : <Text style={{ fontWeight: '700' }}>{user?.username ?? 'inconnu'}</Text></Text>
            <Text variant="caption" muted>Identifiant de connexion, mot de passe et e-mail de connexion sont gérés par Keycloak : cette application ne voit ni ne stocke votre mot de passe.</Text>
            <Button testID="account-security" label="Sécurité du compte (mot de passe)" variant="secondary" style={{ alignSelf: 'flex-start' }} onPress={() => void Linking.openURL(`${config.issuer}/account`)} />
            <Button testID="signout" label="Se déconnecter" variant="secondary" style={{ alignSelf: 'flex-start' }} onPress={() => leave(() => void signOut())} />
          </>
        ) : status === 'loading' ? (
          <Text muted>Chargement de la session…</Text>
        ) : (
          <>
            <Badge label="Non connecté" tone="neutral" />
            <Button testID="account-signin" label="Se connecter" onPress={() => void signIn()} />
            {error ? <Text style={{ color: '#7F1D1D' }}>{error}</Text> : null}
          </>
        )}
      </Card>
      {status === 'signedIn' ? <ProfileCard /> : null}
      <Card testID="preferences-card" style={{ gap: spacing.md }}>
        <Text variant="heading">Préférences</Text>
        <Text variant="small">Langue</Text>
        <LanguageSwitch testID="account-language" />
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: spacing.md }}>
          <Text variant="small">Thème clair ou sombre</Text>
          <ThemeToggle testID="account-theme" />
        </View>
        <Text variant="caption" muted>Notifications : aucun e-mail ni notification n'est envoyé aux clients dans cette version ; il n'y a donc rien à régler.</Text>
      </Card>
      {status === 'signedIn' ? (
        <Card style={{ gap: spacing.sm }}>
          <Text variant="heading">Raccourcis</Text>
          <Button testID="account-orders" label="Mes commandes" variant="secondary" onPress={() => leave(() => router.navigate('/orders'))} />
          <Button testID="account-help" label="Aide" variant="secondary" onPress={() => leave(() => router.navigate('/help'))} />
        </Card>
      ) : null}
      <Card style={{ gap: spacing.xs }}>
        <Text variant="small" muted>{`Environnement de démonstration · données synthétiques · ${config.paymentProvider === 'stripe' ? 'paiement Stripe en mode test' : 'paiement simulé'}`}</Text>
        <Text variant="caption" muted>API : {config.apiUrl} · plateforme : {Platform.OS}</Text>
      </Card>
    </Screen>
  );
}
