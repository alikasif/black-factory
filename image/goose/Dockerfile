# The agent program and nothing else. It holds the model key while it runs, so
# no folder of the host is ever mounted here.
FROM debian:bookworm-slim

ARG GOOSE_URL=https://github.com/aaif-goose/goose/releases/download/v1.63.0/goose-x86_64-unknown-linux-musl.tar.gz
ADD --checksum=sha256:802eb4904901987f5e1729dcc71af9c40be4f4adc42c26d17b8f2551cb7d80f6 \
    ${GOOSE_URL} /tmp/goose.tar.gz

RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir /tmp/goose \
    && tar --extract --gzip --file /tmp/goose.tar.gz --directory /tmp/goose \
    && install --mode 755 "$(find /tmp/goose -type f -name goose)" /usr/local/bin/goose \
    && rm -rf /tmp/goose /tmp/goose.tar.gz \
    && useradd --create-home --uid 1000 goose

USER goose
WORKDIR /home/goose
