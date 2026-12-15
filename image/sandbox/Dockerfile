# Sandbox for app code. No keys ever enter it.
# Keep the Rust version in step with apps/*/rust-toolchain.toml.
FROM rust:1.100.1-slim-bookworm

# On Linux this must be the user who owns the mounted work folder.
ARG AGENT_UID=1000

RUN rustup component add rustfmt clippy \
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
