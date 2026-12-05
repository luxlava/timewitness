#!/usr/bin/env python3
"""Every licence text in a third-party notices file names its own copyright holders.

    python3 scripts/the-notices-name-their-holders.py FILE...    fails on any file that does not
    python3 scripts/the-notices-name-their-holders.py --self-test

`cargo about` writes the licence text a crate ships where it can place the file, and the bare SPDX
licence where it cannot. The bare BSD and ISC texts carry `Copyright (c) <year> <owner>` and the bare
MIT text `<year> <copyright holders>`, which names nobody, and a notice that names nobody is not the
notice the licence asks for. On 2026-11-28 the page's notices gave curve25519-dalek 4.1.3 exactly
that, and the generator wrote it without a word. So a file holding any of those holders is refused.

The three BSD-3-Clause crates are the reason the notices exist, since their second clause asks for
the copyright notice to go with a binary. Each one's text is pinned in `about.toml` by a clarify
entry naming the file and its sha256, so a BSD crate with no such entry is refused as well, whether or
not the matcher got it right this time.

`scripts/third-party-notices.sh` runs this over what it writes, before it writes or compares it.
"""

import html
import os
import re
import sys
import tempfile

try:
    import tomllib
except ImportError:  # Python before 3.11
    tomllib = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The holders the SPDX templates leave for somebody to fill in, as written and as HTML writes them.
TEMPLATE_HOLDERS = ["<year>", "<owner>", "<copyright holders>"]
PATTERN = re.compile("|".join(re.escape(h) for h in TEMPLATE_HOLDERS + [
    h.replace("<", "&lt;").replace(">", "&gt;") for h in TEMPLATE_HOLDERS]), re.IGNORECASE)

# One licence section of the notices, as the templates lay it out: its name, then whom it is used by.
SECTION = re.compile(r"<h3>([^<]*)</h3>\s*<p>Used by ([^<]*)\.</p>")


def clarified(config):
    """The crates `about.toml` pins a licence file for."""
    if tomllib is None:
        raise SystemExit("the notices: this Python has no tomllib, so about.toml cannot be read")
    with open(config, "rb") as f:
        doc = tomllib.load(f)
    return {name for name, value in doc.items()
            if isinstance(value, dict) and isinstance(value.get("clarify"), dict) and value["clarify"].get("files")}


def problems_in(text, pinned):
    """What is wrong with one notices file, as a list of lines, or nothing."""
    problems = []
    for number, line in enumerate(text.splitlines(), 1):
        for found in PATTERN.findall(line):
            problems.append("line %d holds %s, a licence template's holder and not a crate's own" % (number, found))
    for name, users in SECTION.findall(text):
        if "BSD" not in name:
            continue
        for user in users.split(", "):
            crate = user.rsplit(" ", 1)[0]
            if crate not in pinned:
                problems.append("%s is under %s, and about.toml pins no licence file for it" % (user, html.unescape(name)))
    return problems


def judge(paths, config):
    pinned = clarified(config)
    failed = False
    for path in paths:
        with open(path, encoding="utf-8") as f:
            found = problems_in(f.read(), pinned)
        for problem in found:
            print("the notices: %s: %s" % (path, problem), file=sys.stderr)
        if found:
            failed = True
        else:
            print("the notices: %s names its own holders in every licence text" % path)
    return 1 if failed else 0


def self_test():
    """Each refusal is made to fire, and a clean file is made to pass."""
    bsd = ("<h3>BSD 3-Clause &quot;New&quot; or &quot;Revised&quot; License</h3>\n"
           "<p>Used by curve25519-dalek 4.1.3.</p>\n<pre>%s\n\nRedistribution and use ...</pre>\n")
    mit = "<h3>MIT License</h3>\n<p>Used by cfg-if 1.0.4.</p>\n<pre>%s\n\nPermission is hereby granted ...</pre>\n"
    own = "Copyright (c) 2016-2021 isis agora lovecruft. All rights reserved."
    cases = [
        ("the BSD text with its own copyright, the crate pinned", bsd % own, {"curve25519-dalek"}, 0),
        ("the BSD template the page served on 2026-11-28", bsd % "Copyright (c) &lt;year&gt; &lt;owner&gt;.", {"curve25519-dalek"}, 2),
        ("the same template written without HTML", bsd % "Copyright (c) <year> <owner>.", {"curve25519-dalek"}, 2),
        ("the MIT template", mit % "Copyright (c) &lt;year&gt; &lt;copyright holders&gt;", set(), 2),
        ("the BSD text with its own copyright and no pin", bsd % own, set(), 1),
        ("a BSD crate among several, one unpinned",
         bsd.replace("curve25519-dalek 4.1.3", "ed25519-dalek 3.0.0, subtle 2.6.1") % own, {"ed25519-dalek"}, 1),
        ("an MIT text with its own copyright and no pin", mit % "Copyright (c) 2018 Alex Crichton", set(), 0),
    ]
    failed = 0
    for what, text, pinned, want in cases:
        got = len(problems_in(text, pinned))
        if got != want:
            print("self-test: %s: %d problems, where %d were expected" % (what, got, want), file=sys.stderr)
            failed = 1
    # The file as read from disk, through the same path the script takes, with about.toml read too.
    with tempfile.TemporaryDirectory() as scratch:
        notices = os.path.join(scratch, "notices.html")
        config = os.path.join(scratch, "about.toml")
        with open(config, "w", encoding="utf-8") as f:
            f.write('[curve25519-dalek.clarify]\nlicense = "BSD-3-Clause"\n\n'
                    '[[curve25519-dalek.clarify.files]]\npath = "LICENSE"\nlicense = "BSD-3-Clause"\nchecksum = "00"\n'
                    '[libm]\nfoo = 1\n')
        with open(notices, "w", encoding="utf-8") as f:
            f.write(bsd % own)
        if judge([notices], config) != 0:
            print("self-test: a pinned crate with its own copyright was refused", file=sys.stderr)
            failed = 1
        with open(config, "w", encoding="utf-8") as f:
            f.write('[libm.clarify]\nlicense = "MIT"\n')
        if judge([notices], config) != 1:
            print("self-test: a BSD crate with no pinned file was passed", file=sys.stderr)
            failed = 1
    print("self-test: %s" % ("FAILED" if failed else "every case answered as expected"))
    return failed


def main(argv):
    if argv == ["--self-test"]:
        return self_test()
    if not argv or any(a.startswith("--") for a in argv):
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    return judge(argv, os.path.join(ROOT, "about.toml"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
