# Expérience : phase de limit_req et valeur issue d'auth_request (nginx 1.28.3-alpine-otel)
Résultat observé : variante A (même location) : alice 200,200,200 => limit_req ne limite pas (clé vide à la phase preaccess, auth_request vient après).
Variante B (try_files vers location nommée) : alice 200,429,429 ; bob 200 => la valeur posée par auth_request_set survit à la redirection interne et sert de clé.

```nginx
events {}
http {
  limit_req_zone $sub_k zone=byvar:1m rate=1r/s;
  server {
    listen 8080;
    # A : limit_req et auth_request_set dans la même location (limit_req = phase preaccess, avant auth_request = phase access)
    location /a/ {
      auth_request /_auth;
      auth_request_set $sub_k $upstream_http_x_sub;
      limit_req zone=byvar nodelay;
      limit_req_status 429;
      proxy_set_header X-Seen "$sub_k";
      proxy_pass http://127.0.0.1:8082;
    }
    # B : auth_request, puis redirection interne vers une location nommée qui porte limit_req
    location /b/ {
      auth_request /_auth;
      auth_request_set $sub_k $upstream_http_x_sub;
      try_files /nonexistent @routed;
    }
    location @routed {
      limit_req zone=byvar nodelay;
      limit_req_status 429;
      proxy_set_header X-Seen "$sub_k";
      proxy_pass http://127.0.0.1:8082;
    }
    location = /_auth { internal; proxy_pass http://127.0.0.1:8081/; proxy_pass_request_body off; proxy_set_header Content-Length ""; proxy_set_header X-Who $http_x_who; }
  }
  server { listen 8081; location / { add_header X-Sub "u-$http_x_who" always; return 204; } }
  server { listen 8082; location / { return 200 "seen=[$http_x_seen]\n"; } }
}
```
