#!/usr/bin/env python3
"""Every image this repository builds from is named by digest.

    python3 scripts/images-are-pinned.py              exit 0 when every FROM line carries a digest,
                                                       1 with each one that does not named, 2 could not run
    python3 scripts/images-are-pinned.py --self-test  the check run backwards, one seed per rule

The Roughtime server's image holds its long-term key, and until 6 December 2026 it was built from two
tags, `rust:1-slim-bookworm` and `debian:bookworm-slim`. A tag is a name its publisher can point at
different bytes at any time, so the key ended up trusting whatever those names meant on the day of
the deploy, and nothing in the repository said what that was. A digest names the bytes themselves.

A FROM line passes when its image carries `@sha256:` and sixty-four hex characters, when it names a
stage built earlier in the same file, or when it is `scratch`, which is no image at all. Anything
else is refused, including an image held in a build argument, because the argument is a tag again
by another route.
"""

import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
FROM = re.compile(r"^\s*FROM\s+(.*)$", re.IGNORECASE)
NAMES = ("dockerfile", "containerfile")


def is_a_build_file(path):
    name = os.path.basename(path).lower()
    return name in NAMES or name.endswith(".dockerfile") or name.startswith("dockerfile.")


def build_files(root):
    """The Dockerfiles the repository tracks, read from git rather than from the disk."""
    listed = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True)
    paths = [p for p in listed.stdout.decode("utf-8").split("\0") if p]
    return sorted(os.path.join(root, p) for p in paths if is_a_build_file(p))


def problems_in(text, label):
    """What is wrong with one Dockerfile, as a list of lines, or nothing."""
    problems = []
    stages = set()
    # A line ending in a backslash carries on onto the next, so a FROM can be split.
    joined = re.sub(r"\\\r?\n", " ", text)
    for number, line in enumerate(joined.splitlines(), 1):
        found = FROM.match(line)
        if not found:
            continue
        words = [w for w in found.group(1).split() if not w.startswith("--")]
        if not words:
            problems.append("%s: a FROM line with no image: %s" % (label, line.strip()))
            continue
        image = words[0]
        # Only a stage built above this line counts, so a stage cannot vouch for itself.
        if image.lower() == "scratch" or image.lower() in stages:
            pass
        elif "$" in image:
            problems.append("%s: %s takes its image from a build argument, which is a tag by another name" % (label, image))
        elif not DIGEST.search(image):
            problems.append("%s: %s is named by tag and not by digest" % (label, image))
        if len(words) >= 3 and words[1].lower() == "as":
            stages.add(words[2].lower())
    return problems


def check(paths, root):
    problems = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            problems += problems_in(f.read(), os.path.relpath(path, root).replace(os.sep, "/"))
    return problems


def main():
    try:
        paths = build_files(ROOT)
    except (OSError, subprocess.CalledProcessError) as e:
        print("images are pinned: could not list the tracked files: %s" % e, file=sys.stderr)
        return 2
    if not paths:
        # The server has to be built from somewhere. No Dockerfile found means the check is looking
        # in the wrong place, and a check looking in the wrong place passes everything.
        print("images are pinned: no Dockerfile is tracked, so nothing was checked", file=sys.stderr)
        return 2
    problems = check(paths, ROOT)
    for p in problems:
        print("images are pinned: %s" % p, file=sys.stderr)
    if problems:
        return 1
    print("images are pinned: every FROM line in %s names its image by digest" % ", ".join(
        os.path.relpath(p, ROOT).replace(os.sep, "/") for p in paths))
    return 0


PIN = "@sha256:" + "a" * 64


def self_test():
    failures = []

    def expect(what, text, refused):
        got = bool(problems_in(text, "seed"))
        if got != refused:
            failures.append("%s: expected %s, got %s" % (what, "refused" if refused else "passed", "refused" if got else "passed"))

    expect("a floating tag", "FROM debian:bookworm-slim\n", True)
    expect("a floating tag with a stage name", "FROM rust:1-slim-bookworm AS build\n", True)
    expect("a floating tag behind a platform flag", "FROM --platform=linux/amd64 debian:bookworm-slim\n", True)
    expect("no tag at all", "FROM debian\n", True)
    expect("a digest one character short", "FROM debian@sha256:" + "a" * 63 + "\n", True)
    expect("a digest in capitals", "FROM debian@sha256:" + "A" * 64 + "\n", True)
    expect("an image from a build argument", "ARG BASE=debian" + PIN + "\nFROM $BASE\n", True)
    expect("a lower-case from", "from debian:bookworm-slim\n", True)
    expect("a FROM split over two lines", "FROM \\\n  debian:bookworm-slim\n", True)
    expect("the second stage left floating", "FROM rust:1" + PIN + " AS build\nFROM debian:bookworm-slim\n", True)
    expect("a stage named before it was built", "FROM build\nFROM rust:1" + PIN + " AS build\n", True)
    expect("a stage naming itself", "FROM build AS build\n", True)
    expect("a tag and a digest", "FROM debian:bookworm-slim" + PIN + "\n", False)
    expect("a digest and a stage name", "FROM rust:1" + PIN + " AS build\nFROM build AS test\n", False)
    expect("a digest behind a platform flag", "FROM --platform=linux/amd64 debian" + PIN + "\n", False)
    expect("scratch", "FROM scratch\n", False)
    expect("no FROM at all", "RUN true\n", False)

    # And against the real file: as it stands it passes, and with either digest taken off it is
    # refused. That is the half that says the check reads the file the server is built from.
    real = os.path.join(ROOT, "deploy", "roughtime", "Dockerfile")
    with open(real, encoding="utf-8") as f:
        text = f.read()
    if problems_in(text, "deploy/roughtime/Dockerfile"):
        failures.append("the Roughtime Dockerfile as it stands is refused")
    lines = text.splitlines(keepends=True)
    pinned = [i for i, line in enumerate(lines) if FROM.match(line) and "@sha256:" in line]
    if len(pinned) < 2:
        failures.append("the Roughtime Dockerfile has %d pinned FROM lines, not two" % len(pinned))
    for i in pinned:
        stripped = list(lines)
        stripped[i] = re.sub(r"@sha256:[0-9a-f]{64}", "", stripped[i])
        if not problems_in("".join(stripped), "seed"):
            failures.append("line %d of the Roughtime Dockerfile passes with its digest taken off" % (i + 1))

    # The tracked-file listing, over a repository built here, so a Dockerfile in a folder the check
    # never looks in is caught rather than skipped.
    with tempfile.TemporaryDirectory() as scratch:
        os.makedirs(os.path.join(scratch, "somewhere", "else"))
        with open(os.path.join(scratch, "somewhere", "else", "Dockerfile"), "w", encoding="utf-8") as f:
            f.write("FROM debian:bookworm-slim\n")
        subprocess.run(["git", "init", "-q", scratch], check=True)
        subprocess.run(["git", "-C", scratch, "add", "-A"], check=True)
        found = build_files(scratch)
        if len(found) != 1 or not check(found, scratch):
            failures.append("a floating Dockerfile in another folder was not found and refused")

    for f in failures:
        print("images are pinned, self-test: %s" % f, file=sys.stderr)
    if failures:
        return 1
    print("images are pinned, self-test: every seed refused or passed as it should")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        sys.exit(self_test())
    if sys.argv[1:]:
        print("usage: python3 scripts/images-are-pinned.py [--self-test]", file=sys.stderr)
        sys.exit(2)
    sys.exit(main())
