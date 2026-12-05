#!/usr/bin/env bash
# Writes the third-party notices, for the verifier page and for the binary, from each one's own
# dependency graph.
#
#     bash scripts/third-party-notices.sh            writes both files below
#     bash scripts/third-party-notices.sh --check    fails if either committed file is not what the graph gives
#
# The page embeds a WebAssembly module built from `crates/verify-web`, and the release archives carry
# the `timewitness` binary built from `crates/cli`. Three of the crates in each are BSD-3-Clause, whose
# second clause asks for the copyright notice to go with a binary. Until 2026-11-19 the page went out
# with none, and until v0.9.1 the archives did. This reads the crates that reach each one, on the
# targets it is built for, at the versions `Cargo.lock` pins, and writes each crate's licence text as
# it ships it, copyright lines included. `about.toml` at the root says what is read, and each `.hbs`
# beside its output says how it is laid out.
#
#     verifier-page/third-party-notices.html    the module, on wasm32-unknown-unknown
#     crates/cli/third-party-notices.html       the binary, on the five targets `release.yml` builds
#
# Each file is committed rather than built on the day, so a lockfile change that moves the notices
# shows up as a change to them in the same pull request, and CI runs `--check` so the two cannot part.
# `scripts/page-for-a-host.sh` hands the first to a host beside the page, and `release.yml` puts the
# second in every archive as THIRD-PARTY-NOTICES.html. Before either is written or compared,
# `scripts/the-notices-name-their-holders.py` refuses a licence text naming no holder of its own.
#
# Read offline, after a `cargo fetch`, so the answer comes from the crates as published and not from
# whatever a crate's repository holds today. The reader is pinned for the same reason: another version
# lays the same graph out differently, and the check would then fail on a tool and not on a change.

set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

wanted_about='0.9.3'

# The targets `release.yml` builds the binary for, read off its build matrix, so a target added there
# is in the binary's notices from the same change.
release_targets="$(sed -nE 's/^ *- \{ target: ([^,]+),.*/\1/p' .github/workflows/release.yml | xargs)"
if [ -z "$release_targets" ]; then
  echo "third-party notices: no build target could be read off .github/workflows/release.yml." >&2
  exit 1
fi

check=0
if [ "${1:-}" = '--check' ]; then
  check=1
fi

# In CI a check that cannot answer must fail. On a desktop the check says it could not answer and
# lets the run go on, as `check-advisories.sh` does, and `before-push.sh` shows any line saying
# "could not answer" rather than swallowing it with the rest of a passing step.
unanswered() {
  if [ -n "${CI:-}" ] || [ "$check" -eq 0 ]; then
    echo "third-party notices: $1" >&2
    exit 1
  fi
  echo "third-party notices: could not answer: $1"
  exit 0
}

have="$(cargo about --version 2>/dev/null | awk '{print $2}' || true)"
if [ -z "$have" ]; then
  unanswered "cargo-about is not installed here. It is $wanted_about that writes this file: cargo install cargo-about --locked --version $wanted_about"
fi
if [ "$have" != "$wanted_about" ]; then
  unanswered "cargo-about here is $have, and this file is written by $wanted_about, which lays it out its own way."
fi

cargo fetch --locked --quiet

py=python3
"$py" -c 'import sys' >/dev/null 2>&1 || py=python

scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT

# One file: what it is called, the crate whose graph it reads, and the targets that graph is read on.
# An empty list of targets leaves them to `about.toml`.
notices() {
  local out="$1" crate="$2" targets="$3"
  local written="$scratch/$(basename "$(dirname "$out")").html"
  local flags=()
  for t in $targets; do
    flags+=(--target "$t")
  done
  cargo about generate --locked --offline --fail \
    --manifest-path "crates/$crate/Cargo.toml" \
    --config about.toml \
    ${flags[@]+"${flags[@]}"} \
    --output-file "$written" \
    "${out%.html}.hbs"

  # A few crates ship their licence with Windows line endings, and a few copyright lines carry a
  # letter outside ASCII, such as the copyright sign in libm's. The repository stores text with Unix
  # line endings and in ASCII alone (`repo-hygiene.sh` refuses anything else, here and in the site), so
  # each such letter is written as an HTML character reference, which a browser shows as the letter.
  "$py" - "$written" <<'PYTHON'
import sys
path = sys.argv[1]
text = open(path, "rb").read().decode("utf-8").replace("\r\n", "\n")
open(path, "wb").write(text.encode("ascii", "xmlcharrefreplace"))
PYTHON

  # grep says 1 for no match and 2 for a file it could not read, and only the second is a fault of
  # its own. Read here, with `set -e` in force, the status is taken rather than ending the run.
  local status=0 crates
  crates=$(grep -c '^<tr><td>' "$written") || status=$?
  if [ "$status" -gt 1 ]; then
    echo "third-party notices: grep could not read what cargo about wrote for $out (exit $status)." >&2
    exit 2
  fi
  if [ "$crates" -eq 0 ]; then
    echo "third-party notices: the graph for $out read as no crates at all, which is not $crate." >&2
    exit 1
  fi

  if ! "$py" scripts/the-notices-name-their-holders.py "$written"; then
    echo "third-party notices: what cargo about wrote for $out fails the holder check above." >&2
    echo "Read that crate's own licence file and pin it in about.toml, as libm and the BSD crates are." >&2
    exit 1
  fi

  if [ "$check" -eq 1 ]; then
    if ! cmp -s "$written" "$out"; then
      echo "third-party notices: $out is not what the graph gives today." >&2
      diff -u "$out" "$written" | head -40 >&2 || true
      echo "Run bash scripts/third-party-notices.sh and commit what it writes." >&2
      exit 1
    fi
    echo "third-party notices: $out matches the graph, $crates crates"
    return
  fi

  cp "$written" "$out"
  echo "third-party notices: wrote $out, $crates crates"
}

notices verifier-page/third-party-notices.html verify-web ''
notices crates/cli/third-party-notices.html cli "$release_targets"
