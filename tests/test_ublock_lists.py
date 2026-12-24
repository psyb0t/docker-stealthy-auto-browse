"""Unit tests for the uBlock Origin filter list refresh."""

from __future__ import annotations

import io
import json
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import requests
import ublock_lists

VERSION = "1.2.3"
START_SCRIPT = "js/start.js"
START_SOURCE = "const onVersionReady = async lastVersion => {\n    original();\n};\n"
SIGNATURE_MEMBER = "META-INF/mozilla.rsa"
SHIPPED = b"shipped list"
FIRST_LIST, SECOND_LIST = ublock_lists.FILTER_LISTS[:2]
PADDING = b"! padding\n" * 200


class FakeResponse:
    """Streamed response with a fixed body and final URL."""

    def __init__(self, content: bytes, url: str, status: int = 200) -> None:
        self.content = content
        self.url = url
        self.status = status

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))

    def iter_content(self, size: int) -> list[bytes]:
        return [
            self.content[start : start + size]
            for start in range(0, len(self.content), size)
        ]


def _valid_content(item: ublock_lists.FilterList, marker: str) -> bytes:
    return f"{item.prefixes[0]} {marker}\n".encode() + PADDING


def _write_package(
    path: Path,
    version: str = VERSION,
    start_source: str = START_SOURCE,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"version": version}))
        archive.writestr(START_SCRIPT, start_source)
        archive.writestr(SIGNATURE_MEMBER, b"signature")
        for item in ublock_lists.FILTER_LISTS:
            archive.writestr(item.member, SHIPPED)


def _read(package: Path, member: str) -> bytes:
    with zipfile.ZipFile(package) as archive:
        return archive.read(member)


def _names(package: Path) -> list[str]:
    with zipfile.ZipFile(package) as archive:
        return archive.namelist()


def _with_paths(check: Callable[[Path, Path, Path, Path], None]) -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "browser"
        profile = Path(directory) / "profile"
        name = ublock_lists.UBLOCK_PACKAGE_NAME
        check(
            root,
            profile,
            root / "distribution" / "extensions" / name,
            profile / "extensions" / name,
        )


def _refresh(root: Path, profile: Path, lists: dict[str, bytes]) -> None:
    with patch.object(ublock_lists, "fetch_lists", return_value=lists):
        ublock_lists.refresh_ublock_lists(root, profile, "")


def test_missing_ublock_downloads_nothing() -> None:
    def check(root: Path, profile: Path, *_: Path) -> None:
        with patch.object(ublock_lists.requests, "get") as get:
            ublock_lists.refresh_ublock_lists(root, profile, "")
        assert get.call_count == 0
        assert not root.exists()

    _with_paths(check)


def test_refresh_replaces_lists_and_keeps_the_ones_that_failed() -> None:
    def check(root: Path, profile: Path, package: Path, saved: Path) -> None:
        _write_package(package)
        _refresh(root, profile, {FIRST_LIST.member: b"new list"})

        assert _read(package, FIRST_LIST.member) == b"new list"
        assert _read(package, SECOND_LIST.member) == SHIPPED
        assert json.loads(_read(package, "manifest.json")) == {"version": VERSION}
        assert SIGNATURE_MEMBER not in _names(package)
        assert not saved.exists()
        assert [entry.name for entry in package.parent.iterdir()] == [package.name]

    _with_paths(check)


def test_repeated_refresh_changes_the_digest_only_with_the_lists() -> None:
    def check(root: Path, profile: Path, package: Path, _: Path) -> None:
        _write_package(package)
        digests = []
        for content in (b"one", b"one", b"two"):
            _refresh(root, profile, {FIRST_LIST.member: content})
            digests.append(_read(package, ublock_lists.LIST_DIGEST_MEMBER))
        assert digests[0] == digests[1]
        assert digests[1] != digests[2]
        # The cache reset is added once, however often the package is rebuilt.
        assert _read(package, START_SCRIPT).count(b"io.rmrf()") == 1
        assert b"original();" in _read(package, START_SCRIPT)
        assert len(_names(package)) == len(set(_names(package)))

    _with_paths(check)


def test_saved_profile_gets_the_same_package() -> None:
    def check(root: Path, profile: Path, package: Path, saved: Path) -> None:
        _write_package(package)
        _write_package(saved)
        _refresh(root, profile, {FIRST_LIST.member: b"first start"})
        assert saved.read_bytes() == package.read_bytes()

        # A new container starts from the image's lists. The list that fails to
        # download now must stay at the profile's newer copy.
        _write_package(package)
        _refresh(root, profile, {SECOND_LIST.member: b"second start"})
        assert _read(saved, FIRST_LIST.member) == b"first start"
        assert _read(saved, SECOND_LIST.member) == b"second start"
        assert saved.read_bytes() == package.read_bytes()

    _with_paths(check)


def test_profile_with_another_ublock_version_is_left_to_firefox() -> None:
    def check(root: Path, profile: Path, package: Path, saved: Path) -> None:
        _write_package(package)
        _write_package(saved, version="1.2.2")
        before = saved.read_bytes()
        _refresh(root, profile, {FIRST_LIST.member: b"new list"})
        assert _read(package, FIRST_LIST.member) == b"new list"
        assert saved.read_bytes() == before

    _with_paths(check)


def test_failed_refresh_keeps_the_installed_package() -> None:
    new_lists = {FIRST_LIST.member: b"new list"}
    cases: dict[str, tuple[str, dict[str, bytes]]] = {
        "every download failed": (START_SOURCE, {}),
        "start script changed": ("something else", new_lists),
        "start script ambiguous": (START_SOURCE * 2, new_lists),
        "list missing from package": (START_SOURCE, {"assets/none.txt": b"x"}),
    }
    for name, (start_source, lists) in cases.items():

        def check(
            root: Path,
            profile: Path,
            package: Path,
            _: Path,
            start_source: str = start_source,
            lists: dict[str, bytes] = lists,
            name: str = name,
        ) -> None:
            _write_package(package, start_source=start_source)
            before = package.read_bytes()
            _refresh(root, profile, lists)
            assert package.read_bytes() == before, name

        _with_paths(check)


def test_corrupt_package_does_not_raise() -> None:
    def check(root: Path, profile: Path, package: Path, saved: Path) -> None:
        package.parent.mkdir(parents=True)
        package.write_bytes(b"not a zip")
        _refresh(root, profile, {FIRST_LIST.member: b"new list"})
        assert package.read_bytes() == b"not a zip"

        _write_package(package)
        saved.parent.mkdir(parents=True)
        saved.write_bytes(b"not a zip")
        _refresh(root, profile, {FIRST_LIST.member: b"new list"})
        assert saved.read_bytes() == b"not a zip"

    _with_paths(check)


def test_unusable_downloads_fall_back_to_the_second_address() -> None:
    first_url, second_url = FIRST_LIST.urls
    good = _valid_content(FIRST_LIST, "second address")
    oversized = b"!" * (ublock_lists._LIST_MAX_BYTES + 1)
    cases: dict[str, FakeResponse | Exception] = {
        "http error": FakeResponse(good, first_url, 404),
        "connection error": requests.ConnectionError("down"),
        "timeout": requests.Timeout("slow"),
        "html page": FakeResponse(b"<html>" + PADDING, first_url),
        "empty": FakeResponse(b"", first_url),
        "too small": FakeResponse(b"! x\n", first_url),
        "oversized": FakeResponse(oversized, first_url),
        "not text": FakeResponse(b"! \xff\xfe" + PADDING, first_url),
        "plain http": FakeResponse(good, "http://lists.example/list.txt"),
    }
    for name, first in cases.items():
        answers = {first_url: first, second_url: FakeResponse(good, second_url)}

        def fake_get(
            url: str,
            answers: dict[str, FakeResponse | Exception] = answers,
            **_: object,
        ) -> FakeResponse:
            answer = answers.get(url, requests.ConnectionError("down"))
            if isinstance(answer, Exception):
                raise answer
            return answer

        with patch.object(ublock_lists.requests, "get", side_effect=fake_get):
            lists = ublock_lists.fetch_lists()
        assert lists == {FIRST_LIST.member: good}, name


def test_every_list_is_requested_through_the_proxy() -> None:
    cases = {
        "": None,
        "http://proxy.example:3128": "http://proxy.example:3128",
        "socks5://proxy.example:1080": "socks5h://proxy.example:1080",
        "http://user:p%w+d@proxy.example:3128": (
            "http://user:p%25w%2Bd@proxy.example:3128"
        ),
    }
    for proxy_url, expected in cases.items():
        used: list[object] = []

        def fake_get(
            url: str,
            proxies: object,
            used: list[object] = used,
            **_: object,
        ) -> FakeResponse:
            used.append(proxies)
            item = next(i for i in ublock_lists.FILTER_LISTS if url in i.urls)
            return FakeResponse(_valid_content(item, "current"), url)

        with patch.object(ublock_lists.requests, "get", side_effect=fake_get):
            lists = ublock_lists.fetch_lists(proxy_url)
        assert set(lists) == {item.member for item in ublock_lists.FILTER_LISTS}
        proxies = {"http": expected, "https": expected} if expected else None
        assert used == [proxies] * len(ublock_lists.FILTER_LISTS), proxy_url


def test_proxy_credentials_stay_out_of_the_log() -> None:
    proxy_url = "http://user:not-a-real-password!@proxy.example:3128"
    error = requests.exceptions.ProxyError(f"cannot connect to {proxy_url}")
    records = io.StringIO()

    def record(message: str, extra: dict[str, object]) -> None:
        records.write(f"{message} {extra}\n")

    with (
        patch.object(ublock_lists.requests, "get", side_effect=error),
        patch.object(ublock_lists.log, "warning", side_effect=record),
    ):
        assert ublock_lists.fetch_lists(proxy_url) == {}
    assert "ProxyError" in records.getvalue()
    assert "not-a-real-password" not in records.getvalue()


def test_downloads_stop_at_the_time_limit() -> None:
    with (
        patch.object(ublock_lists, "_REFRESH_TIMEOUT_SECONDS", 0),
        patch.object(ublock_lists.requests, "get") as get,
    ):
        assert ublock_lists.fetch_lists() == {}
    assert get.call_count == 0


def main_test() -> None:
    test_missing_ublock_downloads_nothing()
    test_refresh_replaces_lists_and_keeps_the_ones_that_failed()
    test_repeated_refresh_changes_the_digest_only_with_the_lists()
    test_saved_profile_gets_the_same_package()
    test_profile_with_another_ublock_version_is_left_to_firefox()
    test_failed_refresh_keeps_the_installed_package()
    test_corrupt_package_does_not_raise()
    test_unusable_downloads_fall_back_to_the_second_address()
    test_every_list_is_requested_through_the_proxy()
    test_proxy_credentials_stay_out_of_the_log()
    test_downloads_stop_at_the_time_limit()
    print('{"result": "uBlock list tests passed"}')


if __name__ == "__main__":
    main_test()
