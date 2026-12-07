#!/bin/sh
# Certificats du gRPC interne (développement). Autorité locale créée puis OUBLIÉE (sa clé privée n'est écrite dans aucun volume) ;
# volumes séparés : le serveur reçoit son certificat et sa clé, les clients seulement le certificat de l'autorité.
# Relançable : rien n'est régénéré tant que le certificat reste valable plus de 30 jours.
set -eu
if [ -s /ca/ca.crt ] && [ -s /server/server.key ] && openssl x509 -checkend 2592000 -noout -in /server/server.crt >/dev/null 2>&1 \
   && openssl verify -CAfile /ca/ca.crt /server/server.crt >/dev/null 2>&1; then
  echo "certificats gRPC deja presents"
  exit 0
fi
cd /tmp
openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=ReLoop gRPC local CA" \
  -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign" -keyout ca.key -out ca.crt 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj "/CN=stock-service" -keyout server.key -out server.csr 2>/dev/null
printf '%s\n' "subjectAltName=DNS:stock-service,DNS:stock-service.reloop.svc.cluster.local,DNS:localhost,IP:127.0.0.1" \
  "extendedKeyUsage=serverAuth" "basicConstraints=CA:FALSE" > san.ext
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 825 -extfile san.ext -out server.crt 2>/dev/null
cp ca.crt /ca/ca.crt
cp server.crt /server/server.crt
cp server.key /server/server.key.new && mv -f /server/server.key.new /server/server.key
chmod 644 /ca/ca.crt /server/server.crt
chown 10001 /server/server.key && chmod 400 /server/server.key   # uid du service Java
rm -f ca.key ca.srl server.key server.csr san.ext
echo "certificats gRPC generes"
