#!/usr/bin/env python3
"""Nothing a stranger can read here names how the work behind it is organised.

A repository is read whole by whoever is handed it: its files, every commit message, the text of
its pull requests and the names of its refs. None of them has any use for a reference to a step of
the work, a numbered item of a list kept somewhere else, or the name a machine was given. A reader
cannot follow one, and each one tells them something about a process they were never meant to see.

What is refused is a shape and never a list of our own names, so this file names nothing it is
guarding. Each shape is described in words rather than shown, because an example of one would be
a breach in this file:

  - an identifier of one to four capital letters, a dash and three or more digits, the first of
    them not a nought, other than the names of public standards that take that shape, such as
    SHA-256; a number padded with noughts is a sequence, such as an invoice's, and is let through;
  - an identifier of one capital letter, a dash, an optional word in capitals and a dash, and a
    date written as eight digits, with a number after it;
  - a row with a number of three or more digits after it, which only means something beside the
    list it is a row of, and a row of the one list a reader would take it for, by that list's name,
    with or without a number;
  - the default name a machine is given: a word in capitals, a dash, and seven capital letters and
    digits with at least one of each;
  - a sentence saying how a person, named with a capital, writes;
  - and a few short words this repository has no use for, spelt in halves below so that this file
    does not carry them: two of two letters each, refused in any case and before a dash as well,
    so that one followed by a number is refused too; the word for a stream of the work; the name of
    the file requests are filed in; the marker for a commit left half done; and the folder the
    work is planned in.

A dash is any of the dashes a keyboard or a word processor makes, not the hyphen alone.

A branch name is read as well, wherever one is shown: in the refs a remote lists, and in the first
line of a merge commit, which repeats the name of the branch it took in. A name is cut into its
parts at each dash, slash, full stop and underscore, and two more shapes are refused in a part:

  - a number of three or more digits, the first of them not a nought, alone or straight after up
    to three letters, which names an item of a list kept somewhere else; a version such as v0 or 9
    is let through, and so is a public name such as sha256 or x25519;
  - two or more letters with no vowel among them, which is a short token rather than a word.

So a branch is named with a few plain words about the change, and nothing else.
A branch named before this was read, and still the head of an open pull request, is named in the
allow file with that reason, and its entry is refused once the remote stops listing it.

    scripts/no-internal-reference.py                     every tracked file and every commit message HEAD reaches
    scripts/no-internal-reference.py --rev <commit>      the same, read out of that commit rather than the work tree
    scripts/no-internal-reference.py --repo <path>       the same, over another clone
    scripts/no-internal-reference.py --message <file>    one text: a commit message before it is made,
                                                         or a pull request's title and body
    scripts/no-internal-reference.py --refs <remote>     the refs a remote lists, by name
    scripts/no-internal-reference.py --self-test         seeds, each watched refused, and a plain repository passed

Three exits: 0 clean, 1 with every breach named, 2 a check that could not run.

A commit already published cannot be taken back: it stays fetchable by its id whatever is done to
the history. Its message is named in the allow file beside this one, one full id and a reason per
line, and read past. An entry naming a commit the history does not hold is refused, so the file
cannot excuse more than it says. The tree is never excused; a file that names something is changed.

The file is written to be lifted whole into another repository: it reads only git and the allow
file named beside it, and it needs nothing outside the standard library. The same file sits in each
of the product's repositories.
"""

import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ALLOW_NAME = "no-internal-reference-allowed.txt"

# Public standards whose names take the identifier's shape. A name added here is a standard a
# stranger can look up, never one of ours. P is the curves of FIPS 186, such as P-256, GHSA is the
# prefix of a public security advisory, and the rest name a cipher, a key size or a public document.
STANDARDS = {
    "SHA", "CIP", "CVE", "CWE", "ISO", "IEC", "ECMA", "CRC", "UTF", "P", "GHSA",
    "AES", "RSA", "RFC", "SP", "FIPS", "NIST", "BIP", "EIP", "PEP",
}

DASH = "[-\u2010\u2011\u2012\u2013\u2014\u2212]"

# Refused in any case, and before a dash as well as alone.
SHORT = ["t" + "c", "h" + "c"]
# Refused as words, in the case given.
WORDS = [
    ("(?i:" + "la" + "nes?)"),
    ("IN" + "TAKE"),
    ("W" + "IP"),
]

SHAPES = [
    ("an identifier", re.compile(r"(?<![A-Za-z0-9-])([A-Z]{1,4})" + DASH + r"[1-9][0-9]{2,}(?![0-9])")),
    (
        "a dated identifier",
        re.compile(r"(?<![A-Za-z0-9-])[A-Z]" + DASH + r"(?:[A-Z]{2,}" + DASH + r")?20[0-9]{6}" + DASH + r"[0-9]+"),
    ),
    ("a numbered row", re.compile(r"(?i)\brows? [0-9]{3,}\b")),
    ("a row of a list kept elsewhere", re.compile(r"(?i)\b" + "que" + r"ue rows?\b")),
    (
        "a machine's default name",
        re.compile(r"\b[A-Z][A-Z0-9]{2,9}" + DASH + r"(?=[A-Z0-9]*[0-9])(?=[A-Z0-9]*[A-Z])[A-Z0-9]{7}\b"),
    ),
    ("a sentence about how a person writes", re.compile(r"\bhow [A-Z][a-z]+ " + "wri" + r"tes\b")),
    (
        "a word this repository has no use for",
        re.compile(r"(?i)(?<![A-Za-z0-9_.+])(?:" + "|".join(SHORT) + r")(?![A-Za-z0-9_+=])"),
    ),
    ("a word this repository has no use for", re.compile(r"\b(?:" + "|".join(WORDS) + r")\b")),
    ("a word this repository has no use for", re.compile(r"(?i)\bgo" + DASH + "bri" + r"efs\b")),
]


# The two shapes refused in a part of a branch name, as the docstring above describes them.
REF_PART_SHAPES = [
    ("a numbered item", re.compile(r"(?i)^([a-z]{0,3})[1-9][0-9]{2,}$")),
    ("a short token", re.compile(r"(?i)^[b-df-hj-np-tv-xz]{2,}$")),
]

# Letters a public name puts before its number in a branch name, besides the standards above: the
# curves of RFC 7748 and RFC 8032, as in a branch about X25519 or Ed25519.
REF_STANDARDS = STANDARDS | {"X", "ED"}

# The first line of a merge commit, and the branch it names.
MERGE_SUBJECTS = [
    re.compile(r"^Merge pull request #[0-9]+ from (\S+)"),
    re.compile(r"^Merge (?:remote-tracking )?branch '([^']+)'"),
]


class CouldNotRun(Exception):
    pass


def git(repo, *args, data=None):
    try:
        out = subprocess.run(
            ["git", "-C", repo, *args],
            input=data,
            capture_output=True,
            check=False,
        )
    except OSError as e:
        raise CouldNotRun(f"git could not be started: {e}")
    if out.returncode != 0:
        raise CouldNotRun(f"git {' '.join(args[:2])} exited {out.returncode}: {out.stderr.decode('utf-8', 'replace').strip()}")
    return out.stdout


def breaches(text):
    """Each line of `text` that carries a refused shape, as (line number, what, the match)."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for what, shape in SHAPES:
            for m in shape.finditer(line):
                if what == "an identifier" and m.group(1) in STANDARDS:
                    continue
                found.append((number, what, m.group(0)))
    return found


def ref_breaches(name):
    """Each part of a branch or tag name that carries a refused shape, as (what, the part), the
    ordinary shapes read over the whole name as well."""
    found = [(what, match) for _, what, match in breaches(name)]
    for part in re.split(r"[-/._]", name):
        for what, shape in REF_PART_SHAPES:
            m = shape.match(part)
            if m and not (what == "a numbered item" and m.group(1).upper() in REF_STANDARDS and m.group(1)):
                found.append((what, part))
    return found


def merge_breaches(message):
    """What the branch a merge commit's first line names carries, read as a branch name. A pull
    request's line names its owner before a slash, and that is not part of the branch."""
    first = message.lstrip().splitlines()[0] if message.strip() else ""
    for subject in MERGE_SUBJECTS:
        m = subject.match(first)
        if m:
            branch = m.group(1)
            if subject is MERGE_SUBJECTS[0]:
                branch = branch.split("/", 1)[-1]
            return ref_breaches(branch)
    return []


def as_text(data):
    """The bytes of a file as text, or None for a file that is not text.

    A file that opens with a byte order mark for UTF-16 is text in that encoding, which is full of
    nought bytes, so it is read as such before the test that takes nought bytes to mean binary.
    """
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    if b"\0" in data:
        return None
    return data.decode("utf-8", "replace")


def read_allow(path, kind="commits"):
    """The full commit ids the allow file names, each with its line number, or with `kind` "refs"
    the branches it names, as a full ref under refs/heads/, each with its line number."""
    allowed = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return allowed
    except OSError as e:
        raise CouldNotRun(f"the allow file {path} could not be read: {e}")
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        name, _, reason = line.partition(" ")
        if not reason.strip():
            raise CouldNotRun(f"{path}:{number} names something with no reason")
        if name.startswith("refs/heads/"):
            if kind == "refs":
                allowed[name] = number
            continue
        if not re.fullmatch(r"[0-9a-f]{40}", name):
            raise CouldNotRun(f"{path}:{number} is not a full commit id or a branch, followed by a reason")
        if kind == "commits":
            allowed[name] = number
    return allowed


def work_tree_files(repo):
    """Each tracked file in the work tree, as (name, bytes)."""
    names = [f for f in git(repo, "ls-files", "-z").decode("utf-8", "replace").split("\0") if f]
    for name in names:
        path = os.path.join(repo, name)
        if os.path.islink(path) or not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as f:
                yield name, f.read()
        except OSError as e:
            raise CouldNotRun(f"{name} could not be read: {e}")


def commit_files(repo, rev):
    """Each file in the tree of one commit, as (name, bytes), read out of git and not off the disk."""
    listing = git(repo, "ls-tree", "-r", "-z", rev).decode("utf-8", "replace").split("\0")
    blobs = []
    for entry in listing:
        if not entry:
            continue
        meta, _, name = entry.partition("\t")
        mode, kind, sha = meta.split()
        if kind == "blob" and mode != "120000":
            blobs.append((name, sha))
    if not blobs:
        return
    out = git(repo, "cat-file", "--batch", data="".join(f"{sha}\n" for _, sha in blobs).encode())
    at = 0
    for name, sha in blobs:
        end = out.index(b"\n", at)
        header = out[at:end].split()
        if len(header) != 3 or header[0].decode() != sha:
            raise CouldNotRun(f"git handed back {out[at:end][:60]!r} for {name}")
        size = int(header[2])
        yield name, out[end + 1 : end + 1 + size]
        at = end + 1 + size + 1


def check_repo(repo, allow_path, rev=None):
    problems = []

    files = commit_files(repo, rev) if rev else work_tree_files(repo)
    seen = 0
    read = 0
    for name, data in files:
        seen += 1
        text = as_text(data)
        if text is None:
            continue
        read += 1
        for number, what, match in breaches(text):
            problems.append(f"{name}:{number} carries {what}, {match}")
        for number, what, match in breaches(name):
            problems.append(f"the path {name} carries {what}, {match}")
    if not seen:
        raise CouldNotRun("the tree lists no files")

    head = rev or "HEAD"
    allowed = read_allow(allow_path)
    held = set(git(repo, "rev-list", head).decode().split())
    if not held:
        raise CouldNotRun(f"{head} reaches no commits")
    for sha, number in allowed.items():
        if sha not in held:
            problems.append(f"{ALLOW_NAME}:{number} names {sha[:12]}, which this history does not hold")

    log = git(repo, "log", "--format=%H%x00%B%x00", head).decode("utf-8", "replace")
    parts = log.split("\0")
    messages = 0
    for i in range(0, len(parts) - 1, 2):
        sha = parts[i].strip()
        if not sha:
            continue
        messages += 1
        if sha in allowed:
            continue
        for number, what, match in breaches(parts[i + 1]):
            problems.append(f"the message of {sha[:12]}, line {number}, carries {what}, {match}")
        for what, match in merge_breaches(parts[i + 1]):
            problems.append(f"the message of {sha[:12]} merges a branch whose name carries {what}, {match}")
    if messages != len(held):
        raise CouldNotRun(f"read {messages} messages where {head} reaches {len(held)} commits")
    return problems, read, messages


def check_text(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        raise CouldNotRun(f"{path} could not be read: {e}")
    text = as_text(data)
    if text is None:
        raise CouldNotRun(f"{path} is not text")
    return [f"line {n} carries {what}, {match}" for n, what, match in breaches(text)]


def check_refs(remote, repo, allow_path):
    out = git(repo, "ls-remote", "--refs", remote).decode("utf-8", "replace")
    problems = []
    # A branch named before branch names were read, and still the head of an open pull request, is
    # named in the allow file with that reason. An entry for a branch the remote no longer lists is
    # refused, so the excuse goes when the branch does.
    excused = read_allow(allow_path, "refs")
    listed = {line.partition("\t")[2] for line in out.splitlines()}
    for ref, number in excused.items():
        if ref not in listed:
            problems.append(f"{ALLOW_NAME}:{number} names {ref}, which {remote} no longer lists")
    for line in out.splitlines():
        _, _, ref = line.partition("\t")
        if ref in excused:
            continue
        if ref.startswith("refs/backup/"):
            problems.append(f"{remote} lists {ref}, a copy of somebody's working branch")
        # A branch or a tag is named by whoever made it. Any other ref a host lists, such as the
        # numbered refs it keeps for each pull request, is named by the host and read whole.
        named = re.match(r"refs/(?:heads|tags)/(.+)", ref)
        found = ref_breaches(named.group(1)) if named else [(what, match) for _, what, match in breaches(ref)]
        for what, match in found:
            problems.append(f"{remote} lists {ref}, which carries {what}, {match}")
    return problems, len(out.splitlines())


def run_self_test():
    me = os.path.abspath(__file__)
    missed = []

    def ask(*args):
        return subprocess.run([sys.executable, me, *args], capture_output=True).returncode

    with tempfile.TemporaryDirectory() as work:
        repo = os.path.join(work, "seed")
        os.makedirs(os.path.join(repo, "scripts"))
        g = lambda *a: git(repo, *a)
        g("init", "-q")
        g("config", "user.name", "Somebody")
        g("config", "user.email", "somebody@example.com")
        g("config", "commit.gpgsign", "false")
        with open(os.path.join(repo, "plain.txt"), "w") as f:
            f.write("A plain line, hashed with SHA-256 under RFC 3161, signed on P-256, invoice AB-0001.\n")
        g("add", "-A")
        g("commit", "-q", "-m", "A plain message")
        allow = os.path.join(repo, "scripts", ALLOW_NAME)
        if ask("--repo", repo) != 0:
            missed.append("a plain repository was refused")

        # Each tree seed on its own, put in, read and taken out again.
        seeds = [
            "AB" + "-1234",
            "AB" + "\u2013" + "1234",
            "A-WORD-" + "20260101-1",
            "A-" + "20260101-1",
            "row" + " 1234",
            "the " + "que" + "ue row it came from",
            "ABCDEFG-" + "1A2B3C4",
            "it was read by " + SHORT[0] + " first",
            "see docs/" + SHORT[1] + "/notes.md",
            SHORT[0].upper() + "-1",
            SHORT[1].upper() + "-12",
            "a build " + "la" + "ne",
            "filed in " + "IN" + "TAKE",
            "W" + "IP" + ": half of it",
            "which is not how Somebody " + "wri" + "tes",
            "the go-" + "bri" + "efs folder",
        ]
        for seed in seeds:
            with open(os.path.join(repo, "seed.txt"), "w", encoding="utf-8") as f:
                f.write(f"# A comment with {seed} in it.\n")
            g("add", "-A")
            if ask("--repo", repo) != 1:
                missed.append(f"the tree seed '{seed}' was not refused")
            g("rm", "-q", "--cached", "seed.txt")
            os.remove(os.path.join(repo, "seed.txt"))

        # A file in UTF-16 is read, not taken for a binary and passed.
        with open(os.path.join(repo, "wide.txt"), "wb") as f:
            f.write(("# A comment with " + "AB" + "-1234 in it.\n").encode("utf-16"))
        g("add", "-A")
        if ask("--repo", repo) != 1:
            missed.append("a seed in a file written in UTF-16 was not refused")
        g("rm", "-q", "--cached", "wide.txt")
        os.remove(os.path.join(repo, "wide.txt"))

        # A commit read out of git, not off the disk: a seed committed and then taken off the disk is
        # still refused in that commit, and the clean commit before it still passes.
        clean = g("rev-parse", "HEAD").decode().strip()
        with open(os.path.join(repo, "seed.txt"), "w") as f:
            f.write("# " + "AB" + "-1234\n")
        g("add", "-A")
        g("commit", "-q", "-m", "A plain message for a seeded file")
        seeded = g("rev-parse", "HEAD").decode().strip()
        g("rm", "-q", "seed.txt")
        g("commit", "-q", "-m", "Take the seeded file out")
        if ask("--repo", repo, "--rev", seeded) != 1:
            missed.append("a seed in a commit's own tree was not refused")
        if ask("--repo", repo, "--rev", clean) != 0:
            missed.append("a clean commit read out of git was refused")
        if ask("--repo", repo, "--rev", "0" * 40) != 2:
            missed.append("a commit that is not there did not stop the check")

        # A message seed, refused, then read past once the allow file names it.
        g("commit", "-q", "--allow-empty", "-m", "A message naming " + "AB" + "-1234")
        sha = g("rev-parse", "HEAD").decode().strip()
        if ask("--repo", repo) != 1:
            missed.append("a message naming an identifier was not refused")
        with open(allow, "w") as f:
            f.write(f"# seed\n{sha} a seeded message, published\n")
        g("add", "-A")
        g("commit", "-q", "-m", "Name the seeded message")
        if ask("--repo", repo) != 0:
            missed.append("a message the allow file names was still refused")
        with open(allow, "a") as f:
            f.write(f"{'0' * 40} a commit nobody made\n")
        if ask("--repo", repo) != 1:
            missed.append("an allow entry naming a commit the history does not hold was not refused")
        with open(allow, "w") as f:
            f.write("abc a short id\n")
        if ask("--repo", repo) != 2:
            missed.append("an allow line that is not a full id and a reason did not stop the check")
        with open(allow, "w") as f:
            f.write(f"{sha} a seeded message, published\n")

        # One text, as a commit message or a pull request's title and body.
        text = os.path.join(work, "text.txt")
        with open(text, "w") as f:
            f.write("A title\n\nA body that names " + "AB" + "-1234.\n")
        if ask("--message", text) != 1:
            missed.append("a text naming an identifier was not refused")
        with open(text, "w") as f:
            f.write(SHORT[0].upper() + "-1 in a title\n")
        if ask("--message", text) != 1:
            missed.append("a title naming one of the short words with a number was not refused")
        with open(text, "w") as f:
            f.write("A title\n\nA plain body about SHA-512.\n")
        if ask("--message", text) != 0:
            missed.append("a plain text was refused")
        if ask("--message", os.path.join(work, "absent.txt")) != 2:
            missed.append("a text that is not there did not stop the check")

        # The refs a remote lists, with a bare clone standing in for the remote.
        remote = os.path.join(work, "remote.git")
        git(work, "clone", "-q", "--bare", repo, remote)
        if ask("--repo", repo, "--refs", remote) != 0:
            missed.append("a remote listing its branches alone was refused")
        git(remote, "update-ref", "refs/backup/a-host/main", sha)
        if ask("--repo", repo, "--refs", remote) != 1:
            missed.append("a remote listing a backup ref was not refused")
        git(remote, "update-ref", "-d", "refs/backup/a-host/main")
        git(remote, "update-ref", "refs/heads/ABCDEFG-" + "1A2B3C4", sha)
        if ask("--repo", repo, "--refs", remote) != 1:
            missed.append("a remote listing a branch named for a machine was not refused")
        git(remote, "update-ref", "-d", "refs/heads/ABCDEFG-" + "1A2B3C4")
        git(remote, "update-ref", "refs/heads/a-" + SHORT[0] + "-check", sha)
        if ask("--repo", repo, "--refs", remote) != 1:
            missed.append("a remote listing a branch named with one of the short words was not refused")
        git(remote, "update-ref", "-d", "refs/heads/a-" + SHORT[0] + "-check")

        # A branch named with plain words passes, a version in it among them, and so do the
        # numbered refs a host keeps for each pull request. Each other name is refused on its own.
        plains = ["quick-start-v0-9", "sync-the-key-log", "curve25519-dalek-5-1", "use-sha256-and-x25519"]
        for plain in ["refs/tags/v0.9.2", "refs/pull/1234/head"] + ["refs/heads/" + p for p in plains]:
            git(remote, "update-ref", plain, sha)
        if ask("--repo", repo, "--refs", remote) != 0:
            missed.append("a remote listing branches with plain names was refused")
        for seed in [
            "refs/heads/a-change-" + "1234",
            "refs/heads/ab" + "123-a-change",
            "refs/heads/" + "xk" + "-a-change",
            "refs/heads/" + "Q" + "R-A-CHANGE",
            "refs/tags/a-change-" + "567",
        ]:
            git(remote, "update-ref", seed, sha)
            if ask("--repo", repo, "--refs", remote) != 1:
                missed.append(f"a remote listing the branch '{seed}' was not refused")
            git(remote, "update-ref", "-d", seed)

        # A branch the allow file names is read past while the remote lists it, and the entry is
        # refused once the remote stops listing it.
        excused = "refs/heads/a-change-" + "1234"
        git(remote, "update-ref", excused, sha)
        with open(allow, "a") as f:
            f.write(f"{excused} the head of an open pull request\n")
        if ask("--repo", repo, "--refs", remote) != 0:
            missed.append("a branch the allow file names was still refused")
        if ask("--repo", repo) != 0:
            missed.append("a branch in the allow file stopped the history being read")
        git(remote, "update-ref", "-d", excused)
        if ask("--repo", repo, "--refs", remote) != 1:
            missed.append("an allow entry naming a branch the remote no longer lists was not refused")
        with open(allow, "w") as f:
            f.write(f"{sha} a seeded message, published\n")

        # A merge commit's first line names the branch it took in, read the same way.
        g("commit", "-q", "--allow-empty", "-m", "Merge pull request #7 from someone/a-plain-change")
        if ask("--repo", repo) != 0:
            missed.append("a merge naming a branch with a plain name was refused")
        for line in [
            "Merge pull request #8 from someone/a-change-" + "1234",
            "Merge branch '" + "xk" + "-a-change'",
            "Merge remote-tracking branch 'origin/a-change-" + "1234'",
        ]:
            g("commit", "-q", "--allow-empty", "-m", line)
            if ask("--repo", repo) != 1:
                missed.append(f"the merge '{line}' was not refused")
            g("reset", "-q", "--hard", "HEAD~1")

    if missed:
        for m in missed:
            print(f"no internal reference: self-test: {m}", file=sys.stderr)
        return 1
    print("no internal reference: every seed refused, the allowed message read past, and the plain repository passed")
    return 0


def main(argv):
    repo = None
    rev = None
    mode = "repo"
    target = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--repo", "--rev", "--message", "--refs"):
            if i + 1 >= len(argv):
                raise CouldNotRun(f"{a} needs a value")
            if a == "--repo":
                repo = argv[i + 1]
            elif a == "--rev":
                rev = argv[i + 1]
            else:
                mode, target = a[2:], argv[i + 1]
            i += 2
        elif a == "--self-test":
            mode = "self-test"
            i += 1
        else:
            raise CouldNotRun(f"{a} is not an option this takes")
    repo = os.path.abspath(repo or os.path.join(HERE, ".."))

    if mode == "self-test":
        return run_self_test()
    if mode == "message":
        problems = check_text(target)
        summary = "the text names nothing internal"
    elif mode == "refs":
        problems, count = check_refs(target, repo, os.path.join(repo, "scripts", ALLOW_NAME))
        summary = f"{count} refs listed by the remote, and none is a working copy or names a machine"
    else:
        if rev:
            rev = git(repo, "rev-parse", "--verify", "--quiet", rev + "^{commit}").decode().strip()
        allow = os.path.join(repo, "scripts", ALLOW_NAME)
        if rev:
            # The allow file as that commit holds it, so a push is judged on what it sends.
            # A commit with no allow file holds no excuse; any other fault stops the check.
            listed = git(repo, "ls-tree", "--name-only", rev, f"scripts/{ALLOW_NAME}").strip()
            data = git(repo, "show", f"{rev}:scripts/{ALLOW_NAME}") if listed else b""
            handle, allow = tempfile.mkstemp(prefix="allowed-")
            with os.fdopen(handle, "wb") as f:
                f.write(data)
        try:
            problems, files, messages = check_repo(repo, allow, rev)
        finally:
            if rev:
                os.remove(allow)
        where = f"commit {rev[:12]}" if rev else "the work tree"
        summary = f"{files} files in {where} and {messages} commit messages read, and none names anything internal"
    if problems:
        for p in problems:
            print(f"no internal reference: {p}", file=sys.stderr)
        return 1
    print(f"no internal reference: {summary}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except CouldNotRun as e:
        print(f"no internal reference: {e}, so nothing was checked", file=sys.stderr)
        sys.exit(2)
