# Sandbox for app code. No keys ever enter it.
# Keep the Rust version in step with apps/*/rust-toolchain.toml.
FROM rust:1.100.1-slim-bookworm

# On Linux this must be the user who owns the mounted work folder.
ARG AGENT_UID=1000

# Tools for the factory's quality gates, pinned, from their prebuilt releases and
# checked against the fingerprint of the file first downloaded. git lets
# cargo-deny fetch its advisory database.
ARG LLVM_COV=0.9.4
ARG LLVM_COV_SHA256=d01fe75620737e7319bedcee93cd3a44d312ed0c0702cff6d4ea3e1a1f98b482
ARG DENY=0.22.3
ARG DENY_SHA256=f035cdae94653ba549241b4ef9e442b35649e9f7f5c1ee462381571763a9ff8c
ADD --checksum=sha256:${LLVM_COV_SHA256} \
    https://github.com/taiki-e/cargo-llvm-cov/releases/download/v${LLVM_COV}/cargo-llvm-cov-x86_64-unknown-linux-gnu.tar.gz \
    /tmp/llvm-cov.tar.gz
ADD --checksum=sha256:${DENY_SHA256} \
    https://github.com/EmbarkStudios/cargo-deny/releases/download/${DENY}/cargo-deny-${DENY}-x86_64-unknown-linux-musl.tar.gz \
    /tmp/deny.tar.gz
RUN tar -xzf /tmp/llvm-cov.tar.gz -C /usr/local/cargo/bin cargo-llvm-cov \
    && tar -xzf /tmp/deny.tar.gz -C /usr/local/cargo/bin --strip-components=1 \
       cargo-deny-${DENY}-x86_64-unknown-linux-musl/cargo-deny \
    && rm /tmp/llvm-cov.tar.gz /tmp/deny.tar.gz \
    && apt-get update -qq && apt-get install -y -qq --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# cargo-mutants' prebuilt file needs a newer C library than this image has, so it
# is built here, with the exact crate versions of its own lock file.
ARG MUTANTS=27.1.0
RUN cargo install --locked --root /usr/local/cargo cargo-mutants@${MUTANTS} \
    && rm -rf /usr/local/cargo/registry

RUN rustup component add rustfmt clippy llvm-tools-preview \
    && useradd --create-home --uid ${AGENT_UID} agent \
    && mkdir -p /home/agent/.cargo/registry /target /work \
    && chown -R agent:agent /home/agent/.cargo /target /work

USER agent
WORKDIR /work

# Downloaded crates and build output live in Docker volumes mounted on these
# folders: faster than the Windows folder, and kept between sandboxes.
ENV CARGO_HOME=/home/agent/.cargo \
    CARGO_TARGET_DIR=/target \
    PATH=/usr/local/cargo/bin:$PATH
