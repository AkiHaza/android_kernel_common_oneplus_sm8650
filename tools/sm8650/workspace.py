#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Materialize a pinned Kleaf tree without changing the stock OnePlus sources."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SERVERS = {
    "aosp": "https://android.googlesource.com/",
    "clo": "https://git.codelinaro.org/clo/la/",
}
LINKS = {
    "MODULE.bazel": "build/kernel/kleaf/bzlmod/bazel.MODULE.bazel",
    "tools/bazel": "build/kernel/kleaf/bazel.sh",
    ".source_date_epoch_dir": "common",
}


def projects():
    seen = set()
    for line in (HERE / "sources.lock").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        name, rev, repo, *sparse = line.split()
        server, path = repo.split("/", 1)
        if name in seen or not re.fullmatch("[0-9a-f]{40}", rev):
            raise ValueError(f"Invalid lock entry for {name}")
        if any(Path(p).is_absolute() or ".." in Path(p).parts
               for p in (name, path, *sparse)):
            raise ValueError(f"Invalid path in {name}")
        seen.add(name)
        yield name, rev, SERVERS[server] + path, sparse


def git(directory, *args):
    return subprocess.check_output(
        ["git", "-C", str(directory), *args], text=True
    ).strip()


def prepare(path, rev, url, sparse, sync):
    if path.resolve() != path:
        raise ValueError(f"Refusing symlinked project {path}")
    if not (path / ".git").is_dir():
        if not sync:
            raise ValueError(f"Missing checkout {path}")
        if path.exists() and any(path.iterdir()):
            raise ValueError(f"Nonempty destination {path}")
        path.mkdir(parents=True, exist_ok=True)
        git(path, "init", "-q")
        git(path, "remote", "add", "origin", url)
    if git(path, "remote", "get-url", "origin") != url:
        raise ValueError(f"Unexpected origin in {path}")
    if git(path, "status", "--porcelain"):
        raise ValueError(f"Local edits in {path}")
    head = git(path, "rev-parse", "--revs-only", "HEAD")
    if not head and sync:
        filters = []
        if sparse:
            git(path, "config", "remote.origin.promisor", "true")
            git(path, "config", "remote.origin.partialclonefilter", "blob:none")
            filters.append("--filter=blob:none")
        git(path, "fetch", "--no-tags", "--depth=1", *filters, "origin", rev)
        if sparse:
            git(path, "sparse-checkout", "set", "--cone", *sparse)
        git(path, "checkout", "--detach", rev)
        head = git(path, "rev-parse", "HEAD")
    if head != rev:
        raise ValueError(f"{path} expected {rev}, found {head or 'no HEAD'}")
    if sparse and sorted(git(path, "sparse-checkout", "list").splitlines()) != sorted(sparse):
        raise ValueError(f"Unexpected sparse checkout in {path}")


def link(path, target, sync):
    if not target.exists():
        raise ValueError(f"Missing link target {target}")
    if not path.is_symlink() and sync and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(os.path.relpath(target, path.parent))
    if not path.is_symlink() or path.resolve() != target.resolve():
        raise ValueError(f"Expected {path} -> {target}")


def manifest(pins):
    doc = ET.Element("manifest")
    for name, url in SERVERS.items():
        ET.SubElement(doc, "remote", name=name, fetch=url)
    for path, rev, url, _ in pins:
        remote = next(k for k, server in SERVERS.items() if url.startswith(server))
        ET.SubElement(doc, "project", path=path, revision=rev, remote=remote,
                      name=url.removeprefix(SERVERS[remote]))
    ET.indent(doc)
    return ET.tostring(doc, encoding="unicode")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="separate Linux filesystem directory")
    parser.add_argument("--sync", action="store_true", help="fetch missing repositories")
    parser.add_argument("--manifest", action="store_true", help="emit Kleaf SCM metadata on stdout")
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    if root in HERE.parents or (root / ".git").exists():
        parser.error("Use a separate integration directory")
    if re.match(r"^/mnt/[a-zA-Z](/|$)", str(root)):
        parser.error("Use the WSL Linux filesystem")
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    if args.sync:
        proxy = os.getenv("https_proxy") or os.getenv("HTTPS_PROXY")
        if not proxy or not proxy.strip():
            parser.error("--sync requires https_proxy or HTTPS_PROXY")
        os.environ.update(
            https_proxy=proxy, HTTPS_PROXY=proxy, NO_PROXY="", no_proxy="",
            GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="http.proxy",
            GIT_CONFIG_VALUE_0=proxy, GIT_CONFIG_KEY_1="http.version",
            GIT_CONFIG_VALUE_1="HTTP/1.1",
        )
    else:
        os.environ["GIT_NO_LAZY_FETCH"] = "1"
        os.environ["GIT_ALLOW_PROTOCOL"] = "file"
    pins = list(projects())
    for name, rev, url, sparse in pins:
        if args.sync:
            print(name, rev[:12], file=sys.stderr, flush=True)
        prepare(root / name, rev, url, sparse, args.sync)
    for name, target in LINKS.items():
        link(root / name, root / target, args.sync)
    print(f"Verified {len(pins)} projects and {len(LINKS)} links in {root}", file=sys.stderr)
    if args.manifest:
        print(manifest(pins))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
