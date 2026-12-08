#!/bin/sh
# Certificats du gRPC interne : TLS MUTUEL, renouvellement automatique, révocation et rotation de l'autorité (développement).
#
#   gen-certs.sh                            une passe : crée ou renouvelle ce qui doit l'être, republie la liste de révocation
#   gen-certs.sh watch                      la même passe, répétée toutes les CHECK_SECONDS secondes (service qui reste démarré)
#   gen-certs.sh revoke repairs|catalog     révoque le certificat client en cours (clé compromise) et en émet un autre
#   gen-certs.sh rotate-ca                  change d'autorité sans coupure (relancer une passe une fois la nouvelle autorité relue)
#
# Volumes séparés : /authority (clé de l'autorité, montée par ce seul script), /server (stock-service), /repairs et /catalog (clients).
# Chaque service ne reçoit que SA clé et le certificat de l'autorité. Les services relisent leurs fichiers sans redémarrer.
# Une autorité renouvelée est d'abord ajoutée à côté de l'ancienne ; les certificats ne sont réémis qu'à la passe suivante : pas de coupure.
set -eu

CERT_DAYS="${CERT_DAYS:-30}"
RENEW_BEFORE="${RENEW_BEFORE_SECONDS:-864000}"          # renouveler quand il reste moins de 10 jours
CA_DAYS="${CA_DAYS:-825}"
CA_RENEW_BEFORE="${CA_RENEW_BEFORE_SECONDS:-7776000}"   # autorité : moins de 90 jours
CHECK_SECONDS="${CHECK_SECONDS:-3600}"
CRL_DAYS="${CRL_DAYS:-30}"                              # au-delà sans republication, le serveur refuse tout (échec fermé)
PREVIOUS_GRACE="${PREVIOUS_GRACE_SECONDS:-3600}"        # l'ancienne autorité reste acceptée au moins ce temps après une rotation
UID_SERVICES=10001                                      # uid des trois services

put() {   # remplacement en un seul geste : un lecteur voit l'ancien fichier ou le nouveau, jamais un fichier à moitié écrit
  cp "$1" "$2.new"
  chown "$4" "$2.new"
  chmod "$3" "$2.new"
  mv -f "$2.new" "$2"
}

authority() {
  ca_renewed=0
  if [ -s /authority/ca.key ] && openssl x509 -checkend "$CA_RENEW_BEFORE" -noout -in /authority/ca.crt >/dev/null 2>&1; then
    return 0
  fi
  [ -s /authority/ca.crt ] && cp /authority/ca.crt /authority/previous.crt && ca_renewed=1
  openssl req -x509 -newkey rsa:2048 -nodes -days "$CA_DAYS" -subj "/CN=ReLoop gRPC local CA" \
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign" -keyout ca.key -out ca.crt 2>/dev/null
  put ca.crt /authority/ca.crt 644 0
  put ca.key /authority/ca.key 400 0
  rm -f ca.key ca.crt
  echo "autorite gRPC creee"
}

trust() {   # certificats d'autorité acceptés : la courante, et la précédente pendant une rotation
  cp /authority/ca.crt bundle.crt
  [ -s /authority/previous.crt ] && cat /authority/previous.crt >> bundle.crt
  for dir in /server /repairs /catalog; do
    cmp -s bundle.crt "$dir/ca.crt" || put bundle.crt "$dir/ca.crt" 644 0
  done
  rm -f bundle.crt
}

leaf() {   # leaf <dossier> <nom du fichier> <CN> <extensions...>
  dir="$1"; name="$2"; cn="$3"; shift 3
  if [ -s "$dir/$name.key" ] && openssl x509 -checkend "$RENEW_BEFORE" -noout -in "$dir/$name.crt" >/dev/null 2>&1; then
    openssl verify -CAfile /authority/ca.crt "$dir/$name.crt" >/dev/null 2>&1 && return 0
    # signé par l'autorité précédente : encore accepté, réémis quand chacun aura relu la nouvelle autorité
    [ "$ca_renewed" = 1 ] && openssl verify -CAfile "$dir/ca.crt" "$dir/$name.crt" >/dev/null 2>&1 && return 0
  fi
  openssl req -newkey rsa:2048 -nodes -subj "/CN=$cn" -keyout leaf.key -out leaf.csr 2>/dev/null
  printf '%s\n' "basicConstraints=CA:FALSE" "$@" > leaf.ext
  openssl x509 -req -in leaf.csr -CA /authority/ca.crt -CAkey /authority/ca.key -set_serial "0x$(openssl rand -hex 16)" \
    -days "$CERT_DAYS" -extfile leaf.ext -out leaf.crt 2>/dev/null
  put leaf.key "$dir/$name.key" 400 "$UID_SERVICES"
  put leaf.crt "$dir/$name.crt" 644 0
  rm -f leaf.key leaf.crt leaf.csr leaf.ext
  echo "certificat emis : $cn"
}

authority_database() {   # registre minimal d'openssl pour la liste de révocation
  [ -f /authority/index.txt ] || : > /authority/index.txt
  [ -f /authority/crlnumber ] || echo 1000 > /authority/crlnumber
  printf '%s\n' "[ca]" "default_ca=local" "[local]" "database=/authority/index.txt" "crlnumber=/authority/crlnumber" \
    "default_md=sha256" "default_crl_days=$CRL_DAYS" "unique_subject=no" > ca.cnf
}

revocation_list() {
  authority_database
  openssl ca -config ca.cnf -gencrl -keyfile /authority/ca.key -cert /authority/ca.crt -out revoked.crl 2>/dev/null
  put revoked.crl /server/revoked.crl 644 0
  rm -f revoked.crl ca.cnf
}

revoke() {   # revoke <dossier du client>
  [ -s "$1/client.crt" ] || { echo "aucun certificat a revoquer dans $1" >&2; exit 1; }
  authority_database
  openssl ca -config ca.cnf -revoke "$1/client.crt" -keyfile /authority/ca.key -cert /authority/ca.crt 2>/dev/null
  rm -f ca.cnf
  revocation_list                  # publiée AVANT le nouveau certificat
  rm -f "$1/client.key"            # la passe qui suit émet une nouvelle clé
  echo "certificat revoque : $1"
}

retire_previous_authority() {   # plus aucun certificat ne vient de l'ancienne autorité, et chacun a eu le temps de relire la nouvelle
  [ -s /authority/previous.crt ] || return 0
  for cert in /server/server.crt /repairs/client.crt /catalog/client.crt; do
    openssl verify -CAfile /authority/ca.crt "$cert" >/dev/null 2>&1 || return 0
  done
  [ $(($(date +%s) - $(stat -c %Y /authority/previous.crt))) -ge "$PREVIOUS_GRACE" ] || return 0
  rm -f /authority/previous.crt
  trust
  echo "ancienne autorite retiree"
}

pass() {
  authority
  trust
  retire_previous_authority
  leaf /server server stock-service "extendedKeyUsage=serverAuth" \
    "subjectAltName=DNS:stock-service,DNS:stock-service.reloop.svc.cluster.local,DNS:localhost,IP:127.0.0.1"
  leaf /repairs client repairs-service "extendedKeyUsage=clientAuth"
  leaf /catalog client catalog-service "extendedKeyUsage=clientAuth"
  revocation_list
}

cd /tmp
case "${1:-}" in
  watch)
    while true; do
      pass
      sleep "$CHECK_SECONDS"
    done ;;
  revoke)
    case "${2:-}" in repairs|catalog) ;; *) echo "usage : gen-certs.sh revoke repairs|catalog" >&2; exit 2 ;; esac
    revoke "/$2"
    pass ;;
  rotate-ca)
    CA_RENEW_BEFORE=999999999
    pass ;;
  "") pass ;;
  *) echo "commande inconnue : $1" >&2; exit 2 ;;
esac
