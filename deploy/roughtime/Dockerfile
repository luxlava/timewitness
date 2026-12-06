# A Roughtime server of ours, built from this tree and run as the shipped binary.
#
# The binary is `timewitness roughtime-serve`, the same one a person installs, rather than a
# server-shaped thing built only for the host. That is deliberate: a deployment running different
# code from the one we ship is a deployment whose behaviour nothing in the repository describes.
#
# Nothing here carries a key. The long-term key arrives as TIMEWITNESS_ROUGHTIME_KEY from the
# platform's secret store, because these hosts have no persistent disk and a key generated at
# startup is an identity nobody published.

# Both images are named by digest as well as by tag. This image holds the server's long-term key,
# so whatever it is built from is part of what that key trusts, and a tag is a name its publisher
# can point at different bytes tomorrow. A digest cannot move, so two builds from one commit start
# from the same bytes. The tag stays beside it so a person can see which line the digest was taken
# from; when the two disagree the build uses the digest. `scripts/images-are-pinned.py` refuses a
# FROM line without one. Moving to a newer image is a commit that changes the digest, on purpose.
#
# The 1.x line of the compiler, read 6 December 2026. The workspace states 1.80 as the floor and the
# lockfile is taken as it stands.
FROM rust:1-slim-bookworm@sha256:e7e97f5b70b6b2ddad4aa07a235d2cf56863618ea254483aebf9e93fbac6f3bc AS build
WORKDIR /src
COPY . .
RUN cargo build --release --locked -p timewitness-cli

# Debian rather than a scratch image. The server makes outbound TLS calls of its own, to the NTS
# sources that discipline its clock, so it needs the certificate store; an image with no roots is
# an image where a third of the sources fail and the bound quietly rests on the rest.
FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/target/release/timewitness /usr/local/bin/timewitness

# Not root. It binds a port over 1024 and reads a key out of the environment, so it needs nothing
# a normal account does not have.
RUN useradd --system --create-home --shell /usr/sbin/nologin roughtime
USER roughtime

# The address is the platform's own, and it is not a style choice: UDP on this host reaches a
# process only where the process is bound to that name. Binding 0.0.0.0 here answers nobody.
ENTRYPOINT ["/usr/local/bin/timewitness", "roughtime-serve", "--bind", "fly-global-services:2002"]
