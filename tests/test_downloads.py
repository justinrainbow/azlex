from pathlib import Path

from azlex_tools import downloads


def test_the_downloads_folder_comes_from_the_environment(monkeypatch):
    monkeypatch.delenv(downloads.ENV, raising=False)
    assert downloads.root() is None and downloads.files() is None and downloads.people() is None
    monkeypatch.setenv(downloads.ENV, "/some/where")
    assert downloads.files() == Path("/some/where/files")
    assert downloads.people() == Path("/some/where/people")
