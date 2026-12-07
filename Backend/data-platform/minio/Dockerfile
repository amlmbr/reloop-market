# MinIO compilé depuis les sources à une version ÉPINGLÉE : les images officielles (Docker Hub, Quay) ne sont plus
# distribuées (vérifié le 2026-11-03 : « no such manifest » / accès refusé). Voir docs/adr/ADR-008-object-storage.md.
# Dernière version publiée du serveur : RELEASE.2025-10-15T17-29-55Z ; client mc : RELEASE.2025-08-13T08-35-41Z.
FROM golang:1.26-bookworm AS build
ENV CGO_ENABLED=0 GOFLAGS=-trimpath
RUN go install github.com/minio/minio@RELEASE.2025-10-15T17-29-55Z \
 && go install github.com/minio/mc@RELEASE.2025-08-13T08-35-41Z

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --home-dir /data minio && mkdir -p /data && chown minio /data
COPY --from=build /go/bin/minio /go/bin/mc /usr/local/bin/
USER minio
EXPOSE 9000 9001
VOLUME ["/data"]
ENTRYPOINT ["minio"]
CMD ["server", "/data", "--console-address", ":9001"]
