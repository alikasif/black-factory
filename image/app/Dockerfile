# Builds any app; the build context is its folder. APP is the app's name, for the
# folder as well as for its Cargo package.
# Keep the Rust version in step with apps/*/rust-toolchain.toml.
FROM rust:1.100.1-slim-bookworm AS build
ARG APP
WORKDIR /app
COPY . .
RUN cargo build --release --locked && cp "target/release/${APP}" /server

# No shell and no package manager, and "nonroot" is the user it runs as.
FROM gcr.io/distroless/cc-debian12:nonroot
COPY --from=build /server /server
ENTRYPOINT ["/server"]
