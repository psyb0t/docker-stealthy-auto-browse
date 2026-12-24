"""Refresh the filter lists bundled in the installed uBlock Origin.

uBlock's own updater parses every list a second time while the browser is
running, which multiplies the memory the extension needs. It is switched off by
policy (scripts/install_extensions.py), so current lists are written into the
extension's package before the browser starts, and uBlock parses them once.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlparse

import requests
from autolinuxdesk.logger import get_logger

log = get_logger(__name__)

UBLOCK_EXTENSION_ID = "uBlock0@raymondhill.net"
UBLOCK_PACKAGE_NAME = f"{UBLOCK_EXTENSION_ID}.xpi"
LIST_DIGEST_MEMBER = "assets/list-refresh.txt"

_MANIFEST_MEMBER = "manifest.json"
_START_SCRIPT_MEMBER = "js/start.js"
_SIGNATURE_PREFIX = "META-INF/"

_CONNECT_TIMEOUT_SECONDS = 5
_READ_TIMEOUT_SECONDS = 5
# Browser startup waits for the refresh, so all downloads share this limit.
_REFRESH_TIMEOUT_SECONDS = 20
_DOWNLOAD_CHUNK_BYTES = 64 * 1024
_LIST_MIN_BYTES = 1024
# The largest list is about 2 MiB. A list that suddenly grows far beyond that
# would bring back the memory use this module exists to avoid.
_LIST_MAX_BYTES = 8 * 1024 * 1024
_USER_AGENT = "stealthy-auto-browse-ublock-lists"

_UASSETS_CDN = "https://ublockorigin.github.io/uAssetsCDN"
_UASSETS_MIRROR = "https://ublockorigin.pages.dev"

# uBlock keeps parsed lists in the profile and prefers them to the bundled
# ones, so a changed package has to clear them. Settings and the user's own
# filters are stored elsewhere and stay.
_VERSION_HOOK_ANCHOR = "const onVersionReady = async lastVersion => {\n"
_VERSION_HOOK = """\
    const listDigest = await fetch('/assets/list-refresh.txt').then(r => r.text());
    const stored = await vAPI.storage.get({ bundledListDigest: '' });
    if ( stored.bundledListDigest !== listDigest ) {
        await io.rmrf();
        await vAPI.storage.set({ bundledListDigest: listDigest });
    }
"""


class UblockListError(Exception):
    """A filter list or the uBlock Origin package could not be used."""


@dataclass(frozen=True)
class FilterList:
    """One list bundled in the extension and where its current copy lives."""

    member: str
    urls: tuple[str, ...]
    # How a genuine copy starts. Rejects error and login pages served with 200.
    prefixes: tuple[str, ...]


def _uassets_list(member: str, path: str, *prefixes: str) -> FilterList:
    return FilterList(
        member=member,
        urls=(f"{_UASSETS_CDN}/{path}", f"{_UASSETS_MIRROR}/{path}"),
        prefixes=prefixes,
    )


FILTER_LISTS = (
    _uassets_list("assets/ublock/filters.min.txt", "filters/filters.min.txt", "!"),
    _uassets_list("assets/ublock/badware.min.txt", "filters/badware.min.txt", "!"),
    _uassets_list("assets/ublock/privacy.min.txt", "filters/privacy.min.txt", "!"),
    _uassets_list("assets/ublock/unbreak.min.txt", "filters/unbreak.min.txt", "!"),
    _uassets_list(
        "assets/ublock/quick-fixes.min.txt", "filters/quick-fixes.min.txt", "!"
    ),
    _uassets_list("assets/ublock/badlists.txt", "filters/badlists.txt", "#"),
    _uassets_list(
        "assets/thirdparties/easylist/easylist.txt",
        "thirdparties/easylist.txt",
        "[Adblock",
        "!",
    ),
    _uassets_list(
        "assets/thirdparties/easylist/easyprivacy.txt",
        "thirdparties/easyprivacy.txt",
        "[Adblock",
        "!",
    ),
    # The "vivaldi-online" copy that uBlock 1.77.4 names is about 30 MiB.
    # Upstream uBlock has since moved to this one.
    FilterList(
        member="assets/thirdparties/urlhaus-filter/urlhaus-filter-online.txt",
        urls=(
            "https://malware-filter.gitlab.io/urlhaus-filter/urlhaus-filter-agh-online.txt",
            "https://curbengh.github.io/malware-filter/urlhaus-filter-agh-online.txt",
        ),
        prefixes=("!",),
    ),
    FilterList(
        member="assets/thirdparties/pgl.yoyo.org/as/serverlist",
        urls=(
            "https://pgl.yoyo.org/adservers/serverlist.php"
            "?hostformat=hosts&showintro=1&mimetype=plaintext",
        ),
        prefixes=("#",),
    ),
    FilterList(
        member="assets/thirdparties/publicsuffix.org/list/effective_tld_names.dat",
        urls=("https://publicsuffix.org/list/public_suffix_list.dat",),
        prefixes=("//",),
    ),
)


def _requests_proxies(proxy_url: str) -> dict[str, str] | None:
    """Route downloads through the browser's proxy, never around it."""
    if not proxy_url:
        return None
    parsed = urlparse(proxy_url)
    # socks5h also resolves names through the proxy, as the browser does.
    scheme = "socks5h" if parsed.scheme == "socks5" else parsed.scheme
    credentials = ""
    if parsed.username:
        # PROXY_URL carries its credentials unencoded.
        credentials = quote(parsed.username, safe="")
        if parsed.password:
            credentials += f":{quote(parsed.password, safe='')}"
        credentials += "@"
    proxy = f"{scheme}://{credentials}{parsed.hostname}:{parsed.port}"
    return {"http": proxy, "https": proxy}


def _validate_list(filter_list: FilterList, content: bytes) -> None:
    if len(content) < _LIST_MIN_BYTES:
        raise UblockListError("list is too small")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise UblockListError("list is not UTF-8 text") from error
    if not text.startswith(filter_list.prefixes):
        raise UblockListError("content does not look like the list")


def _download(url: str, proxies: dict[str, str] | None, deadline: float) -> bytes:
    if time.monotonic() >= deadline:
        raise UblockListError("refresh time limit reached")
    try:
        with requests.get(
            url,
            headers={"User-Agent": _USER_AGENT},
            proxies=proxies,
            stream=True,
            timeout=(_CONNECT_TIMEOUT_SECONDS, _READ_TIMEOUT_SECONDS),
        ) as response:
            response.raise_for_status()
            if urlparse(response.url).scheme != "https":
                raise UblockListError("redirected away from HTTPS")
            content = bytearray()
            for chunk in response.iter_content(_DOWNLOAD_CHUNK_BYTES):
                content.extend(chunk)
                if len(content) > _LIST_MAX_BYTES:
                    raise UblockListError("list is too large")
                if time.monotonic() >= deadline:
                    raise UblockListError("refresh time limit reached")
    except requests.RequestException as error:
        # The message can hold the proxy URL with its credentials.
        raise UblockListError(f"download failed: {type(error).__name__}") from None
    return bytes(content)


def _fetch_list(
    filter_list: FilterList,
    proxies: dict[str, str] | None,
    deadline: float,
) -> bytes | None:
    """Return the first usable copy, or None when every address failed."""
    for url in filter_list.urls:
        try:
            content = _download(url, proxies, deadline)
            _validate_list(filter_list, content)
        except UblockListError as error:
            log.warning(
                "ublock: filter list download rejected",
                extra={
                    "list": filter_list.member,
                    "host": urlparse(url).hostname,
                    "reason": str(error),
                },
            )
            continue
        return content
    return None


def fetch_lists(proxy_url: str = "") -> dict[str, bytes]:
    """Download the current lists, leaving out any that could not be fetched."""
    deadline = time.monotonic() + _REFRESH_TIMEOUT_SECONDS
    proxies = _requests_proxies(proxy_url)
    lists: dict[str, bytes] = {}
    pool = ThreadPoolExecutor(max_workers=len(FILTER_LISTS))
    try:
        pending = {
            pool.submit(_fetch_list, item, proxies, deadline): item
            for item in FILTER_LISTS
        }
        for future in as_completed(pending, timeout=_REFRESH_TIMEOUT_SECONDS):
            content = future.result()
            if content is not None:
                lists[pending[future].member] = content
    except FuturesTimeoutError:
        log.warning(
            "ublock: filter list downloads did not finish in time",
            extra={"reason": "refresh_timeout", "fetched": len(lists)},
        )
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return lists


def _package_version(package: Path) -> str:
    try:
        with zipfile.ZipFile(package) as archive:
            return str(json.loads(archive.read(_MANIFEST_MEMBER))["version"])
    except (OSError, KeyError, TypeError, ValueError, zipfile.BadZipFile) as error:
        raise UblockListError(f"unreadable package {package.name}") from error


def _package_list_digest(package: Path) -> str | None:
    """Digest of the lists a refresh wrote, or None for an original package."""
    try:
        with zipfile.ZipFile(package) as archive:
            if LIST_DIGEST_MEMBER not in archive.namelist():
                return None
            return archive.read(LIST_DIGEST_MEMBER).decode("ascii")
    except (OSError, UnicodeDecodeError, zipfile.BadZipFile) as error:
        raise UblockListError(f"unreadable package {package.name}") from error


def _hook_version_check(source: bytes) -> bytes:
    text = source.decode("utf-8")
    if _VERSION_HOOK in text:
        return source
    if text.count(_VERSION_HOOK_ANCHOR) != 1:
        raise UblockListError("uBlock start script has an unexpected format")
    return text.replace(
        _VERSION_HOOK_ANCHOR,
        _VERSION_HOOK_ANCHOR + _VERSION_HOOK,
    ).encode("utf-8")


def build_package(source: Path, lists: dict[str, bytes]) -> bytes:
    """Return the package with the given lists in place of its bundled ones."""
    output = io.BytesIO()
    try:
        with zipfile.ZipFile(source) as original:
            # The Mozilla signature no longer matches the changed files.
            members = {
                info.filename: original.read(info)
                for info in original.infolist()
                if not info.is_dir() and not info.filename.startswith(_SIGNATURE_PREFIX)
            }
        for member, content in lists.items():
            if member not in members:
                raise UblockListError(f"package has no {member}")
            members[member] = content
        members[_START_SCRIPT_MEMBER] = _hook_version_check(
            members[_START_SCRIPT_MEMBER]
        )
        digest = hashlib.sha256()
        for item in FILTER_LISTS:
            digest.update(hashlib.sha256(members[item.member]).digest())
        members[LIST_DIGEST_MEMBER] = digest.hexdigest().encode("ascii")

        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as rebuilt:
            for member, content in members.items():
                rebuilt.writestr(member, content)
    except (OSError, KeyError, UnicodeDecodeError, zipfile.BadZipFile) as error:
        raise UblockListError("package could not be rebuilt") from error
    return output.getvalue()


def _replace_file(destination: Path, content: bytes) -> None:
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(content)
        os.replace(temporary, destination)
    except OSError as error:
        raise UblockListError(f"could not write {destination.name}") from error
    finally:
        temporary.unlink(missing_ok=True)


def _refresh(package: Path, profile_package: Path, proxy_url: str) -> None:
    targets = [package]
    source = package
    # Firefox does not reinstall a version the profile already has, so the
    # profile's own copy is replaced too. That copy can hold newer lists than
    # the image, which matter for any list that fails to download now.
    if profile_package.is_file() and (
        _package_version(profile_package) == _package_version(package)
    ):
        targets.append(profile_package)
        if _package_list_digest(profile_package) is not None:
            source = profile_package

    lists = fetch_lists(proxy_url)
    if not lists:
        log.warning(
            "ublock: keeping the installed filter lists",
            extra={"reason": "no_list_downloaded"},
        )
        return

    content = build_package(source, lists)
    for target in targets:
        _replace_file(target, content)
    log.info(
        "ublock: filter lists refreshed",
        extra={
            "refreshed": len(lists),
            "kept": len(FILTER_LISTS) - len(lists),
            "profile_updated": profile_package in targets,
        },
    )


def refresh_ublock_lists(browser_root: Path, profile: Path, proxy_url: str) -> None:
    """Put current filter lists into uBlock Origin before the browser starts.

    Does nothing when uBlock Origin is not installed. A failed refresh keeps the
    lists that are already installed and never stops the browser from starting.
    """
    package = browser_root / "distribution" / "extensions" / UBLOCK_PACKAGE_NAME
    if not package.is_file():
        log.debug(
            "ublock: filter list refresh skipped",
            extra={"reason": "ublock_not_installed"},
        )
        return
    try:
        _refresh(package, profile / "extensions" / UBLOCK_PACKAGE_NAME, proxy_url)
    except UblockListError as error:
        log.warning(
            "ublock: keeping the installed filter lists",
            extra={"reason": "refresh_failed", "error": str(error)},
        )
