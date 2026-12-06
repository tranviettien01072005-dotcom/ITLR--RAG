# MinIO's historical public binary endpoints are unavailable. Build a pinned source archive.
FROM golang:1.24.6 AS build
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
ARG MINIO_COMMIT=f19c534b9f457773dcd043d977433e1a71525c3b
ARG MINIO_SHA256=ac3bc23e5d91981a89921800a931a59aad27146434f952e9a79076b919d8a661
RUN test -n "$MINIO_SHA256" \
    && mkdir -p /src \
    && curl --fail --location --proto '=https' --tlsv1.2 \
       "https://codeload.github.com/minio/minio/tar.gz/$MINIO_COMMIT" \
       --output /tmp/minio.tar.gz \
    && echo "$MINIO_SHA256  /tmp/minio.tar.gz" | sha256sum -c - \
    && tar -xzf /tmp/minio.tar.gz -C /src --strip-components=1 \
    && rm /tmp/minio.tar.gz
WORKDIR /src
RUN CGO_ENABLED=0 go build -p 2 -o /minio .

FROM scratch
COPY --from=build /minio /minio
COPY --from=build /src/LICENSE /licenses/MinIO-LICENSE
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
EXPOSE 9000 9001
ENTRYPOINT ["/minio"]
