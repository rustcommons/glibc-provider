# Digest-pinned OSS-Fuzz builder: Rust nightly-2025-09-05 and cargo-fuzz are
# preinstalled, so the build downloads no installer. Update the digest by hand.
FROM gcr.io/oss-fuzz-base/base-builder-rust@sha256:556a4635245ff76819ef848bb2247bc8e79d4c0310bf78627f8fe4af6d39da37
ENV RUSTUP_TOOLCHAIN=nightly-2025-09-05
COPY . $SRC/glibc-provider
WORKDIR $SRC/glibc-provider
COPY .clusterfuzzlite/build.sh $SRC/
