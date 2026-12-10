"""azlex-mcp fetch-data: download from a release, check the manifest's sha256, find the index."""

import hashlib
import json

import pytest

from azlex_mcp import fetch, server


def _release(tmp_path, body=b"SQLite format 3\0 fake index", sha=None):
    rel = tmp_path / "release"
    rel.mkdir()
    (rel / "azlex.sqlite").write_bytes(body)
    (rel / "MANIFEST.json").write_text(
        json.dumps({"artifact": "azlex.sqlite", "bytes": len(body), "sha256": sha or hashlib.sha256(body).hexdigest()})
    )
    return rel


def test_fetch_checks_the_checksum_and_keeps_the_manifest(tmp_path):
    rel = _release(tmp_path)
    dest = tmp_path / "data"
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(dest), "--quiet"]) == 0
    assert (dest / "azlex.sqlite").read_bytes() == (rel / "azlex.sqlite").read_bytes()
    assert json.loads((dest / "MANIFEST.json").read_text())["artifact"] == "azlex.sqlite"
    # a second fetch of the same release keeps the file
    assert fetch.fetch(rel.as_uri(), dest, quiet=True) == dest / "azlex.sqlite"


def test_a_mismatched_download_is_not_installed(tmp_path):
    rel = _release(tmp_path, sha="0" * 64)
    dest = tmp_path / "data"
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(dest), "--quiet"]) == 1
    assert list(dest.iterdir()) == []  # no artifact, no partial file, no manifest


def test_a_short_download_says_to_try_again(tmp_path):
    rel = _release(tmp_path)
    (rel / "azlex.sqlite").write_bytes(b"SQLite")  # the connection dropped part way
    with pytest.raises(ValueError, match="incomplete"):
        fetch.fetch(rel.as_uri(), tmp_path / "data", quiet=True)
    assert not any((tmp_path / "data").glob("*.part"))


def test_a_manifest_cannot_name_a_path_outside_the_release(tmp_path):
    rel = _release(tmp_path)
    (rel / "MANIFEST.json").write_text(json.dumps({"artifact": "../evil", "sha256": "0" * 64}))
    with pytest.raises(ValueError):
        fetch.fetch(rel.as_uri(), tmp_path / "data", quiet=True)


@pytest.mark.parametrize(
    "manifest",
    [
        {"artifact": "MANIFEST.json", "sha256": "0" * 64},  # would overwrite the manifest
        {"artifact": ".hidden.sqlite", "sha256": "0" * 64},
        {"artifact": "azlex.sqlite", "sha256": "not-a-sha"},
        {"artifact": "azlex.sqlite", "sha256": "0" * 64, "bytes": "12"},
        {"artifact": "azlex.sqlite", "sha256": "0" * 64, "bytes": -1},
        ["azlex.sqlite"],
    ],
)
def test_a_manifest_is_checked_for_shape(tmp_path, manifest):
    rel = _release(tmp_path)
    (rel / "MANIFEST.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        fetch.fetch(rel.as_uri(), tmp_path / "data", quiet=True)


def test_a_download_longer_than_the_manifest_is_stopped(tmp_path):
    rel = _release(tmp_path)
    m = json.loads((rel / "MANIFEST.json").read_text())
    m["bytes"] = 5  # the server sends more than the release says it holds
    (rel / "MANIFEST.json").write_text(json.dumps(m))
    with pytest.raises(ValueError, match="more than"):
        fetch.fetch(rel.as_uri(), tmp_path / "data", quiet=True)
    assert not any((tmp_path / "data").glob("*.part"))


def test_plain_http_needs_insecure(tmp_path):
    assert fetch.main(["--from", "http://mirror.example/azlex", "--dir", str(tmp_path), "--quiet"]) == 2


def test_a_redirect_from_https_to_http_is_refused():
    import http.client
    import io
    import urllib.error
    import urllib.request

    req = urllib.request.Request("https://github.com/x/releases/latest/download/MANIFEST.json")
    with pytest.raises(urllib.error.URLError):
        fetch._Hops().redirect_request(
            req, io.BytesIO(), 302, "Found", http.client.HTTPMessage(), "http://evil.example/MANIFEST.json"
        )


def test_release_urls():
    assert fetch.release_url() == "https://github.com/justinrainbow/azlex-data/releases/latest/download"
    assert fetch.release_url("o/r", "v1").endswith("/o/r/releases/download/v1")


def test_the_server_finds_the_index(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    (checkout / "azlex_mcp").mkdir(parents=True)
    monkeypatch.setattr(server, "__file__", str(checkout / "azlex_mcp" / "server.py"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AZLEX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("AZLEX_DB", raising=False)
    assert server.default_db() == tmp_path / "data" / "azlex.sqlite"  # nothing built: the fetched copy's place
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "azlex.sqlite").write_bytes(b"x")
    assert server.default_db() == tmp_path / "data" / "azlex.sqlite"  # the client's working directory is not looked at
    (checkout / "dist").mkdir()
    (checkout / "dist" / "azlex.sqlite").write_bytes(b"x")
    assert server.default_db() == tmp_path / "data" / "azlex.sqlite"  # an installed package is not a checkout
    (checkout / "pyproject.toml").write_text("")
    assert server.default_db() == checkout / "dist" / "azlex.sqlite"  # a checkout that built it uses its own
    monkeypatch.setenv("AZLEX_DB", str(tmp_path / "elsewhere.sqlite"))
    assert server.default_db() == tmp_path / "elsewhere.sqlite"
    assert server.main(["fetch-data", "--from", (tmp_path / "missing").as_uri(), "--dir", str(tmp_path / "d"), "--quiet"]) == 1


def test_a_latest_release_is_pinned_to_the_tag_it_redirects_to(tmp_path, monkeypatch):
    """GitHub: latest/download/MANIFEST.json -> download/v2/MANIFEST.json -> a signed asset URL with no tag."""
    seen = []

    def fake_open(url, hops=None):
        seen.append(url)
        if url.endswith("/MANIFEST.json") and hops is not None:
            hops.urls += [
                "https://github.com/o/r/releases/download/v2/MANIFEST.json",
                "https://release-assets.githubusercontent.com/x/y?sp=r&sv=1",
            ]
        return (
            open(_release(tmp_path) / "MANIFEST.json", "rb")
            if url.endswith("MANIFEST.json")
            else open(tmp_path / "release" / "azlex.sqlite", "rb")
        )

    monkeypatch.setattr(fetch, "_open", lambda url, hops=None: _wrap(fake_open(url, hops)))
    fetch.fetch("https://github.com/o/r/releases/latest/download", tmp_path / "data", quiet=True)
    assert seen[1] == "https://github.com/o/r/releases/download/v2/azlex.sqlite"


class _wrap:
    """A local file as a response: urlopen's has .headers."""

    def __init__(self, f):
        self.f, self.headers = f, {}

    def read(self, *a):
        return self.f.read(*a)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.f.close()


def _real_shape_manifest(body: bytes) -> bytes:
    """A manifest with a real one's keys and size (about 100 KB: the build's stats and a row per session)."""
    m = {
        "artifact": "azlex.sqlite",
        "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body),
        "git_sha": "0123abcd",
        "git_dirty": False,
        "inputs": {k: {"sha256": "0" * 64, "files": 1} for k in ("districts", "candidate filings", "readings")},
        "license": "CC0-1.0",
        "sources": [{"name": f"source {i}", "provides": "x" * 300, "cite": "y" * 150} for i in range(6)],
        "second_readings": {"pages": 1, "ballot_measures_with_votes_from_them": 1},
        "state_library_legislators": {"legislators": 1, "member_rows_linked": 1},
        "stats": {f"stat_{i}": {"count": i, "note": "z" * 700} for i in range(81)},
        "compilations": [{"year": 1997 + i, "section_files": 1000 + i} for i in range(30)],
        "sessions_with_acts": [
            {"slug": f"session-{i}", "year": 1912 + i // 2, "acts": 100, "recall": 0.99, "note": "w" * 30} for i in range(238)
        ],
        "verification": {"checked_at": "2026-12-07", "facts": {"pass": 1, "rows": 1}, "known_errors_open": []},
    }
    return json.dumps(m, indent=1).encode()


def test_a_manifest_of_real_size_is_fetched(tmp_path):
    rel = _release(tmp_path)
    raw = _real_shape_manifest((rel / "azlex.sqlite").read_bytes())
    assert 90_000 < len(raw) < fetch._MANIFEST_MAX  # the size that the old 64 KiB cap refused
    (rel / "MANIFEST.json").write_bytes(raw)
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(tmp_path / "data"), "--quiet"]) == 0
    assert (tmp_path / "data" / "MANIFEST.json").read_bytes() == raw


def test_a_manifest_past_the_cap_is_refused(tmp_path):
    rel = _release(tmp_path)
    m = json.loads((rel / "MANIFEST.json").read_text())
    m["padding"] = "x" * (fetch._MANIFEST_MAX + 1)
    (rel / "MANIFEST.json").write_text(json.dumps(m))
    with pytest.raises(ValueError, match="too large"):
        fetch.fetch(rel.as_uri(), tmp_path / "data", quiet=True)


@pytest.mark.skipif(
    not (fetch.Path(__file__).resolve().parents[1] / "dist" / "MANIFEST.json").exists(), reason="no build in dist/"
)
def test_the_built_manifest_is_one_fetch_data_takes():
    raw = (fetch.Path(__file__).resolve().parents[1] / "dist" / "MANIFEST.json").read_bytes()
    name, sha, size = fetch.check_manifest_bytes(raw)
    assert name == fetch.ARTIFACT and size


def test_what_a_user_sees(tmp_path, capsys):
    rel = _release(tmp_path)
    dest = tmp_path / "data"
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(dest)]) == 0
    err = capsys.readouterr().err
    assert "sha256" in err and "matches MANIFEST.json" in err
    assert "switches to the new index at its next query" in err
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(dest)]) == 0
    err = capsys.readouterr().err
    assert "is already this release" in err and "switches to the new index" not in err  # nothing changed


def test_progress_redraws_only_on_a_terminal(tmp_path, capsys, monkeypatch):
    """Piped to a log, a line per megabyte is noise: progress shows only where it redraws one line."""
    rel = _release(tmp_path)
    monkeypatch.setattr(fetch.sys.stderr, "isatty", lambda: False)
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(tmp_path / "a")]) == 0
    assert "\r" not in capsys.readouterr().err
    monkeypatch.setattr(fetch.sys.stderr, "isatty", lambda: True)
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(tmp_path / "b")]) == 0
    assert "\r" in capsys.readouterr().err


def test_a_manifest_without_a_sha256_says_so(tmp_path, capsys):
    rel = _release(tmp_path)
    (rel / "MANIFEST.json").write_text(json.dumps({"artifact": "azlex.sqlite", "bytes": 5}))
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(tmp_path / "data")]) == 1
    assert "MANIFEST.json has no sha256" in capsys.readouterr().err


@pytest.mark.skipif(not hasattr(fetch.os, "geteuid") or fetch.os.geteuid() == 0, reason="permissions are not enforced")
def test_a_folder_that_cannot_be_written_is_named(tmp_path, capsys):
    rel = _release(tmp_path)
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o555)
    try:
        for dest in (ro, ro / "azlex"):
            assert fetch.main(["--from", rel.as_uri(), "--dir", str(dest)]) == 1
            assert f"can't write to {dest} " in capsys.readouterr().err
        assert list(ro.iterdir()) == []
    finally:
        ro.chmod(0o755)


def test_a_killed_downloads_part_file_is_removed_and_a_running_ones_kept(tmp_path, capsys):
    import os
    import time

    rel = _release(tmp_path)
    dest = tmp_path / "data"
    dest.mkdir()
    stale, live = dest / ".azlex.sqlite.ab12cd.part", dest / ".azlex.sqlite.ef34gh.part"
    stale.write_bytes(b"x" * 2_000_000)
    live.write_bytes(b"y")
    old = time.time() - 3600
    os.utime(stale, (old, old))
    other = dest / ".notes.part"  # not a part of this artifact's download
    other.write_bytes(b"z")
    os.utime(other, (old, old))
    assert fetch.fetch(rel.as_uri(), dest) == dest / "azlex.sqlite"
    assert not stale.exists() and live.exists() and other.exists()
    assert "removed 1 unfinished download (2 MB)" in capsys.readouterr().err


class _Trickle(_wrap):
    """A slow link's response: read1 gives a few bytes at a time; read(n) would wait for all n."""

    def read(self, *a):
        raise AssertionError("read(n) waits for n bytes: on a slow link the .part goes unwritten for minutes")

    def read1(self, n=-1):
        return self.f.read(min(n, 5) if n > 0 else 5)


def test_each_read_of_a_slow_download_is_on_disk_at_once(tmp_path, monkeypatch):
    """remove_stale_parts takes a .part unwritten for _STALE_PART seconds for a killed download's: each read a running
    one gets must reach the file, so its modification time moves at least every _TIMEOUT seconds."""
    rel = _release(tmp_path)
    dest = tmp_path / "data"
    sizes: list[tuple[int, int]] = []

    class Seen(_Trickle):
        def read1(self, n=-1):
            parts = list(dest.glob(".azlex.sqlite.*.part"))
            if parts:
                sizes.append((self.f.tell(), parts[0].stat().st_size))
            return super().read1(n)

    real_open = fetch._open
    monkeypatch.setattr(
        fetch,
        "_open",
        lambda url, hops=None: Seen(open(rel / "azlex.sqlite", "rb")) if url.endswith(".sqlite") else real_open(url, hops),
    )
    assert fetch.fetch(rel.as_uri(), dest, quiet=True) == dest / "azlex.sqlite"
    assert len(sizes) > 3 and all(sent == on_disk for sent, on_disk in sizes), sizes
    assert fetch._STALE_PART > fetch._TIMEOUT


def test_a_part_file_removed_under_a_download_is_said(tmp_path, monkeypatch):
    """Another fetch-data (or a temp cleaner) removed the .part while this one wrote it: a sentence, not a bare
    FileNotFoundError from os.replace."""
    rel = _release(tmp_path)
    dest = tmp_path / "data"

    class Removed(_Trickle):
        def read1(self, n=-1):
            for p in dest.glob(".azlex.sqlite.*.part"):
                p.unlink()
            return super().read1(n)

    real_open = fetch._open
    monkeypatch.setattr(
        fetch,
        "_open",
        lambda url, hops=None: Removed(open(rel / "azlex.sqlite", "rb")) if url.endswith(".sqlite") else real_open(url, hops),
    )
    with pytest.raises(OSError, match="was removed while it was written"):
        fetch.fetch(rel.as_uri(), dest, quiet=True)
    monkeypatch.undo()
    assert fetch.main(["--from", rel.as_uri(), "--dir", str(dest), "--quiet"]) == 0  # and again it goes through
