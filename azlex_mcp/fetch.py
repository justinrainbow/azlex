"""Download the azlex index from a release of the data repository (ADR 0006).

    azlex-mcp fetch-data [--tag v2026.10.23] [--dir DIR]

Fetches ``MANIFEST.json`` and the artifact it names from the GitHub release
(the latest one unless ``--tag`` is given), checks the artifact's sha256
against the manifest, and moves it into the data directory only when it
matches. ``--from`` takes any base URL holding the two files (a mirror, or
``file://`` for a local folder; plain ``http://`` only with ``--insecure``).

The sha256 catches a damaged or cut-off download; it comes from the same release as the file, so it is not a
signature. Each release's sha256 is also in its release notes, to compare against.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

DATA_REPO = "justinrainbow/azlex-data"
ARTIFACT = "azlex.sqlite"
_CHUNK = 1 << 20
_TIMEOUT = 60  # seconds without a byte before a request fails
# a manifest is about 100 KB today (the build's stats and a row per session with acts); the cap only stops a server
# that sends without end, so it sits far above any real one (scripts/stage_release.sh refuses to stage one over it)
_MANIFEST_MAX = 4 << 20
# seconds unwritten after which a .part file is a killed download's, not a running one's: a running download writes
# each read as it arrives (fetch), and a read waits at most _TIMEOUT, so its file is never this long unwritten
_STALE_PART = 600
_ARTIFACT_MAX = 8 << 30  # no release is near this: a server sending more is refused before the disk fills
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.sqlite")


def data_dir() -> Path:
    """Where fetched data lives: $AZLEX_DATA_DIR, else the platform's per-user data folder."""
    if env := os.environ.get("AZLEX_DATA_DIR"):
        return Path(env).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "azlex"
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "azlex"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "azlex"


def release_url(repo: str = DATA_REPO, tag: str | None = None) -> str:
    return f"https://github.com/{repo}/releases/" + (f"download/{tag}" if tag else "latest/download")


class _Hops(urllib.request.HTTPRedirectHandler):
    """Records every URL a request is redirected to (GitHub sends latest/download/ to download/<tag>/, then on to a
    signed asset URL that names no tag)."""

    def __init__(self):
        self.urls: list[str] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url.startswith("https:") and not newurl.startswith("https:"):
            raise urllib.error.URLError(f"refused a redirect from https to {newurl.split(':')[0]}")
        self.urls.append(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, hops: _Hops | None = None):
    opener = urllib.request.build_opener(hops or _Hops())
    return opener.open(urllib.request.Request(url, headers={"User-Agent": "azlex-mcp fetch-data"}), timeout=_TIMEOUT)


def _check_manifest(manifest) -> tuple[str, str, int | None]:
    """The artifact's name, sha256 and size from a manifest, each checked for shape before it is used."""
    if not isinstance(manifest, dict):
        raise ValueError("MANIFEST.json is not an object")
    name, want, size = manifest.get("artifact", ARTIFACT), manifest.get("sha256"), manifest.get("bytes")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(f"manifest names an artifact outside the release: {name!r}")
    if want is None:
        raise ValueError("MANIFEST.json has no sha256")
    if not isinstance(want, str) or not re.fullmatch(r"[0-9a-f]{64}", want):
        raise ValueError(f"manifest's sha256 is not a sha256: {want!r}")
    if size is not None and (isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= _ARTIFACT_MAX):
        raise ValueError(f"manifest's bytes is not a size: {size!r}")
    return name, want, size


def check_manifest_bytes(raw: bytes) -> tuple[str, str, int | None]:
    """A manifest file's bytes as fetch-data takes them: under the cap, JSON, and of the right shape."""
    if len(raw) > _MANIFEST_MAX:
        raise ValueError("MANIFEST.json is too large to be a manifest")
    return _check_manifest(json.loads(raw))


def _unwritable(dest: Path, e: OSError) -> OSError:
    return OSError(f"can't write to {dest} ({e.strerror}): set AZLEX_DATA_DIR or --dir to a folder you can write")


_RESTART = "A running azlex server switches to the new index at its next query; on Windows, close the MCP client first."


def remove_stale_parts(dest: Path, name: str, *, quiet: bool = False) -> int:
    """Delete the ``.<name>.*.part`` files a killed download left in ``dest`` (each up to the index's size); a file
    written in the last ``_STALE_PART`` seconds is left, as another fetch-data may be writing it. Returns how many."""
    n = freed = 0
    for p in dest.glob(f".{name}.*.part"):
        try:
            st = p.stat()
            if time.time() - st.st_mtime < _STALE_PART:
                continue
            p.unlink()
        except OSError:  # gone already, or not ours to remove: the download goes on either way
            continue
        n, freed = n + 1, freed + st.st_size
    if n and not quiet:
        print(f"removed {n} unfinished download{'s' if n > 1 else ''} ({freed / 1e6:.0f} MB) from {dest}", file=sys.stderr)
    return n


def fetch(base: str, dest: Path, *, quiet: bool = False) -> Path:
    """Download MANIFEST.json and its artifact from ``base`` into ``dest``; return the artifact's path."""
    base = base.rstrip("/")
    hops = _Hops()
    with _open(f"{base}/MANIFEST.json", hops) as r:
        raw = r.read(_MANIFEST_MAX + 1)
    # ".../latest/download/" redirects to ".../download/<tag>/": fetch the artifact from that same release, so a
    # release published between the two requests can't pair one release's manifest with another's file
    tagged = [u for u in hops.urls if "/releases/download/" in u and u.split("?")[0].endswith("/MANIFEST.json")]
    if tagged:
        base = tagged[0].split("?")[0][: -len("/MANIFEST.json")]
    name, want, size = check_manifest_bytes(raw)
    limit = size or _ARTIFACT_MAX
    try:
        dest.mkdir(parents=True, exist_ok=True)
    except PermissionError as e:
        raise _unwritable(dest, e) from e
    target = dest / name
    remove_stale_parts(dest, name, quiet=quiet)
    if target.exists() and _sha256(target) == want:
        if not quiet:
            print(f"{target} is already this release ({want[:12]}…)", file=sys.stderr)
        try:
            (dest / "MANIFEST.json").write_bytes(raw)
        except PermissionError as e:
            raise _unwritable(dest, e) from e
        return target
    try:
        fd, tmp = tempfile.mkstemp(dir=dest, prefix=f".{name}.", suffix=".part")
    except PermissionError as e:
        raise _unwritable(dest, e) from e
    h, done = hashlib.sha256(), 0
    live = not quiet and sys.stderr.isatty()  # a line per chunk only where it redraws one line, not in a log
    try:
        with os.fdopen(fd, "wb") as out, _open(f"{base}/{name}") as r:
            total = int(r.headers.get("Content-Length") or size or 0)
            # read1 returns what has come, up to _CHUNK: read(_CHUNK) waited for a whole megabyte, so on a link
            # slower than about 1.7 KB/s the file went unwritten past _STALE_PART and a second fetch-data removed it
            read = getattr(r, "read1", r.read)
            while chunk := read(_CHUNK):
                done += len(chunk)
                if done > limit:
                    raise ValueError(f"{name}: the server sent more than the manifest's {limit / 1e6:.0f} MB")
                out.write(chunk)
                out.flush()  # on disk now, so its modification time says the download is alive
                h.update(chunk)
                if live and total:
                    print(f"\r{name}: {done / 1e6:.0f} of {total / 1e6:.0f} MB", end="", file=sys.stderr)
        if live and total:
            print(file=sys.stderr)
        if size and done != size:
            raise ValueError(f"{name}: download incomplete ({done / 1e6:.0f} of {size / 1e6:.0f} MB); try again")
        if h.hexdigest() != want:
            raise ValueError(f"{name}: sha256 {h.hexdigest()[:12]}… does not match the manifest's {want[:12]}…")
        try:
            os.replace(tmp, target)
        except FileNotFoundError as e:
            raise OSError(
                f"the unfinished download {tmp} was removed while it was written (by another fetch-data, or a cleaner "
                "of temporary files); run fetch-data again"
            ) from e
        except PermissionError as e:  # Windows: the running server holds the old copy open
            raise OSError(
                f"can't replace {target} while it is open ({e.strerror}): close the MCP client and run fetch-data again"
            ) from e
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    (dest / "MANIFEST.json").write_bytes(raw)
    if not quiet:
        print(f"{name}: {done / 1e6:.0f} MB, sha256 {want[:12]}… matches MANIFEST.json", file=sys.stderr)
        print(_RESTART, file=sys.stderr)
    return target


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="azlex-mcp fetch-data", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--tag", help="release tag (default: the latest release)")
    ap.add_argument("--repo", default=DATA_REPO, help=f"GitHub repository holding the releases (default: {DATA_REPO})")
    ap.add_argument("--from", dest="base", help="base URL holding MANIFEST.json and the artifact, instead of a GitHub release")
    ap.add_argument(
        "--dir", type=Path, default=None, help="where to put the data (default: $AZLEX_DATA_DIR or the per-user data folder)"
    )
    ap.add_argument("--insecure", action="store_true", help="allow a plain http:// --from (a mirror on your own network)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if args.base and args.base.startswith("http:") and not args.insecure:
        print(
            "fetch-data: --from over plain http is refused (the manifest's sha256 travels with the file); "
            "use https, file://, or --insecure",
            file=sys.stderr,
        )
        return 2
    try:
        path = fetch(args.base or release_url(args.repo, args.tag), args.dir or data_dir(), quiet=args.quiet)
    except urllib.error.HTTPError as e:
        hint = " (no data release has been published there yet?)" if e.code == 404 else ""
        print(f"fetch-data: {e.filename}: HTTP {e.code} {e.reason}{hint}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
        print(f"fetch-data: {e}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
