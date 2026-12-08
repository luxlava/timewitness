#!/usr/bin/env python3
"""Gives back the receipt the Action put on a container image as a label.

    docker inspect --format '{{json .Config.Labels}}' IMAGE | python3 scripts/receipt-from-image-labels.py receipt.cbor
    python3 scripts/receipt-from-image-labels.py receipt.cbor labels.json
    python3 scripts/receipt-from-image-labels.py --self-test [--verifier target/debug/timewitness]

Exit 0 with the receipt written, 1 where the labels carry no receipt or one that is not base64, and
2 where it could not run. The receipt it writes is checked the usual way, with `timewitness verify`.

The labels are read as a JSON object of names and values, which is what `docker inspect` prints for
`.Config.Labels`. The whole of `docker inspect`'s answer, a list holding one image, is read as well.

Two names carry the receipt. From v0.9.3 the Action writes it under com.luxlava.timewitness.receipt.
Up to and including v0.9.2 it wrote it under ai.fountech.timewitness.receipt, and an image labelled
then carries that name for as long as the image is kept. So, the new name is read first and the old
one only where the new one is not there, and an image labelled by any release still gives back its
receipt. Where both are there the new one is taken, and the old one is not read at all. A new label
that is there and carries nothing, or carries something that is not base64, is refused rather than
passed over for the old one: the Action never writes one, so an image carrying one was changed after
it was labelled, and the reader stops there rather than guess which label to believe.
"""

import base64
import binascii
import json
import os
import re
import subprocess
import sys
import tempfile

RECEIPT_LABEL = "com.luxlava.timewitness.receipt"
RECEIPT_LABEL_UP_TO_V0_9_2 = "ai.fountech.timewitness.receipt"

# The order they are read in.
RECEIPT_LABELS = (RECEIPT_LABEL, RECEIPT_LABEL_UP_TO_V0_9_2)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Refused(Exception):
    """The labels were read and carry no receipt that can be given back."""


def labels_of(text):
    """The label map out of what `docker inspect` printed, as the labels alone or as the whole answer."""
    try:
        found = json.loads(text)
    except ValueError as e:
        raise Refused("what was handed in is not JSON: %s" % e)
    if isinstance(found, list):
        if len(found) != 1 or not isinstance(found[0], dict):
            raise Refused("a list was handed in, and it does not hold exactly one image")
        config = found[0].get("Config")
        if not isinstance(config, dict):
            raise Refused("the image handed in has no Config to read labels from")
        found = config.get("Labels")
    if found is None:
        raise Refused("the image carries no labels at all")
    if not isinstance(found, dict):
        raise Refused("the labels are not a map of names to values")
    return found


def receipt_from(labels):
    """The receipt's bytes and the label they were read from, the new name first."""
    for name in RECEIPT_LABELS:
        if name not in labels:
            continue
        value = labels[name]
        if not isinstance(value, str) or not value.strip():
            raise Refused("the label %s is there and carries nothing" % name)
        try:
            return base64.b64decode(value.strip(), validate=True), name
        except (binascii.Error, ValueError):
            raise Refused("the label %s is there and is not base64" % name)
    raise Refused("the image carries neither %s nor %s, so there is no receipt on it"
                  % (RECEIPT_LABEL, RECEIPT_LABEL_UP_TO_V0_9_2))


def read_the_labels(out, source):
    if source is None:
        text = sys.stdin.read()
    else:
        with open(source, encoding="utf-8") as f:
            text = f.read()
    receipt, name = receipt_from(labels_of(text))
    with open(out, "wb") as f:
        f.write(receipt)
    print("wrote the receipt from the label %s to %s, %d bytes" % (name, out, len(receipt)), file=sys.stderr)


# The self-test. ---------------------------------------------------------------------------------

# A receipt the Action wrote, at v0.4, on a GitHub-hosted runner. An image it labelled carries it
# under the old name and nothing else, which is the case this file exists not to break.
FIXTURE = os.path.join(ROOT, "crates", "verify", "tests", "data", "a-runner-receipt-2026-09-25", "receipt.hex")
ACTION = os.path.join(ROOT, "scripts", "action-stamp.sh")


def fixture():
    with open(FIXTURE, encoding="ascii") as f:
        return bytes.fromhex("".join(f.read().split()))


def image_labels(**receipts):
    """Labels as an image the Action labelled carries them, with the receipt under the names given."""
    labels = {
        "org.opencontainers.image.created.bounded.earliest": "1",
        "org.opencontainers.image.created.bounded.latest": "2",
    }
    for name, receipt in receipts.items():
        labels[name] = base64.b64encode(receipt).decode("ascii")
    return labels


def self_test(verifier):
    wrong = 0

    def shown(answer):
        # A receipt is printed by its length and the label it came from, not byte by byte.
        if isinstance(answer, tuple) and len(answer) == 2 and isinstance(answer[0], bytes):
            return "%d bytes from %s" % (len(answer[0]), answer[1])
        return repr(answer)

    def expect(what, got, want):
        nonlocal wrong
        if got != want:
            wrong += 1
            print("receipt-from-image-labels self-test: %s: got %s, wanted %s" % (what, shown(got), shown(want)),
                  file=sys.stderr)

    def given(labels):
        try:
            return receipt_from(labels)
        except Refused:
            return "refused"

    def refused(what, labels):
        expect(what, given(labels), "refused")

    real = fixture()
    other = b"a receipt that is not the one under the new name"
    old, new = RECEIPT_LABEL_UP_TO_V0_9_2, RECEIPT_LABEL

    expect("only the old name", given(image_labels(**{old: real})), (real, old))
    expect("only the new name", given(image_labels(**{new: real})), (real, new))
    expect("both, the new one taken", given(image_labels(**{new: real, old: other})), (real, new))
    refused("neither name", image_labels())
    refused("the new name carrying nothing", {new: "", old: base64.b64encode(real).decode("ascii")})
    refused("the old name not base64", {old: "not base64 at all!"})
    refused("the new name not a string", {new: 7})

    whole = json.dumps([{"Id": "sha256:00", "Config": {"Labels": image_labels(**{old: real})}}])
    expect("the whole of docker inspect's answer", given(labels_of(whole)), (real, old))
    for what, text in (("not JSON", "{"), ("no labels", "null"), ("two images", "[{}, {}]"),
                       ("a list of labels", "[1]"), ("an image with no Config", '[{"Id": "x"}]')):
        try:
            labels_of(text)
            expect(what, "read", "refused")
        except Refused:
            pass

    # The name the Action writes is the one read first, and no label it writes names the old owner.
    with open(ACTION, encoding="utf-8") as f:
        action = f.read()
    written = re.findall(r"--label ([A-Za-z0-9.-]+)=", action)
    expect("the receipt labels the Action writes", [n for n in written if n.endswith(".receipt")], [new])
    expect("labels the Action writes naming the old owner", [n for n in written if "fountech" in n.lower()], [])

    if verifier:
        wrong += through_the_verifier(verifier, real)

    if wrong:
        print("receipt-from-image-labels self-test: %d wrong" % wrong, file=sys.stderr)
        return 1
    print("receipt-from-image-labels self-test: an image labelled under either name gives back its receipt")
    return 0


def through_the_verifier(verifier, real):
    """Run this file as a person would, on an image labelled with the old name only, and hold what the
    verifier says of the receipt it gives back to what it says of the receipt the Action wrote."""
    with tempfile.TemporaryDirectory() as folder:
        original = os.path.join(folder, "as-written.cbor")
        given = os.path.join(folder, "from-the-label.cbor")
        labels = os.path.join(folder, "labels.json")
        with open(original, "wb") as f:
            f.write(real)
        with open(labels, "w", encoding="utf-8") as f:
            json.dump(image_labels(**{RECEIPT_LABEL_UP_TO_V0_9_2: real}), f)
        read = subprocess.run([sys.executable, os.path.abspath(__file__), given, labels],
                              capture_output=True, text=True)
        if read.returncode != 0:
            print("receipt-from-image-labels self-test: reading the old label exited %d: %s"
                  % (read.returncode, read.stderr.strip()), file=sys.stderr)
            return 1
        said = [subprocess.run([verifier, "verify", path], capture_output=True, text=True)
                for path in (original, given)]
        wrong = 0
        if said[1].returncode != 0:
            print("receipt-from-image-labels self-test: the verifier refused the receipt read off the "
                  "old label, exit %d:\n%s" % (said[1].returncode, said[1].stdout + said[1].stderr), file=sys.stderr)
            wrong += 1
        if (said[0].returncode, said[0].stdout) != (said[1].returncode, said[1].stdout):
            print("receipt-from-image-labels self-test: the verifier says one thing of the receipt as "
                  "written and another of it as read off the label", file=sys.stderr)
            wrong += 1
        return wrong


def main(argv):
    if argv[:1] == ["--self-test"]:
        rest = argv[1:]
        if rest and (len(rest) != 2 or rest[0] != "--verifier"):
            print(__doc__, file=sys.stderr)
            return 2
        return self_test(rest[1] if rest else None)
    if len(argv) not in (1, 2) or argv[0].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        read_the_labels(argv[0], argv[1] if len(argv) == 2 else None)
    except Refused as e:
        print("receipt-from-image-labels: %s" % e, file=sys.stderr)
        return 1
    except OSError as e:
        print("receipt-from-image-labels: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
