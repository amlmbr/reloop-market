/** Configuration PUBLIQUE (EXPO_PUBLIC_*). Aucun secret : client public OIDC (PKCE). */
export const config = {
  apiUrl: process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:18081',
  issuer: process.env.EXPO_PUBLIC_OIDC_ISSUER ?? 'http://localhost:18080/realms/reloop',
  clientIdWeb: process.env.EXPO_PUBLIC_OIDC_CLIENT_WEB ?? 'reloop-admin-web',
  grafanaUrl: process.env.EXPO_PUBLIC_GRAFANA_URL ?? 'http://localhost:13000',
  scheme: 'reloopadmin',
};
