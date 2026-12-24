#!/usr/bin/env python3
"""Install default browser extensions into Camoufox."""

import hashlib
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

EXTENSION_HOST = "addons.mozilla.org"
DOWNLOAD_TIMEOUT_SECONDS = 30
DOWNLOAD_USER_AGENT = "stealthy-auto-browse-extension-installer"
CAMOUFOX_CONFIG_FILE = "config.json"
CAMOUFOX_ACTIVE_VERSION_KEY = "active_version"
CAMOUFOX_BINARY = "camoufox-bin"

UBLOCK_EXTENSION_ID = "uBlock0@raymondhill.net"
# uBlock's own list updates run beside the browser and can take gigabytes of
# memory. app/ublock_lists.py refreshes the lists before each start instead.
UBLOCK_POLICY = {"userSettings": [["autoUpdate", "false"]]}

EXTENSIONS = [
    {
        "id": UBLOCK_EXTENSION_ID,
        "name": "uBlock Origin",
        "url": "https://addons.mozilla.org/firefox/downloads/file/5316374/ublock_origin-1.77.4.xpi",
        "sha256": "5ffd52b863d5a02a639423e90252f7a7f8866c5599e360970f4d1f69dfc4b74a",
    },
    {
        "id": "{b86e4813-687a-43e6-ab65-0bde4ab75758}",
        "name": "LocalCDN",
        "url": "https://addons.mozilla.org/firefox/downloads/file/5189789/localcdn_fork_of_decentraleyes-2.6.87.xpi",
        "sha256": "e5a1dd02166c487f0409cd09df8dddb04ab0e4aeb432eeae5330501c615e2dc8",
    },
    {
        "id": "{74145f27-f039-47ce-a470-a662b129930a}",
        "name": "ClearURLs",
        "url": "https://addons.mozilla.org/firefox/downloads/file/5286652/clearurls-1.28.0.xpi",
        "sha256": "693601ba1f21c6940374f76acc2dd4bd3201869b0fe10ab1b927b593ee2508d1",
    },
    {
        "id": "gdpr@cavi.au.dk",
        "name": "Consent-O-Matic",
        "url": "https://addons.mozilla.org/firefox/downloads/file/4515369/consent_o_matic-1.1.5.xpi",
        "sha256": "a2119abc329638d6e7af1ab4e5548a348465e02eec11de08dee0af84919923dc",
    },
]


def get_camoufox_path() -> str:
    """Return the folder holding the camoufox-bin that actually launches.

    Firefox reads only the distribution/policies.json beside its own binary.
    Since camoufox 0.5, `camoufox path` prints the cache root while the browser
    lives in the versioned folder named by config.json's active_version, so the
    root is used only when it holds the binary itself (the older layout).
    Raises RuntimeError when no folder with the binary can be found.
    """
    result = subprocess.run(
        [sys.executable, "-m", "camoufox", "path"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Failed to get camoufox path: {result.stderr}")

    cache_root = result.stdout.strip()
    browser_dir = cache_root
    config_file = os.path.join(cache_root, CAMOUFOX_CONFIG_FILE)
    if os.path.exists(config_file):
        with open(config_file) as f:
            active_version = json.load(f).get(CAMOUFOX_ACTIVE_VERSION_KEY)
        if active_version:
            browser_dir = os.path.join(cache_root, active_version)

    if not os.path.isfile(os.path.join(browser_dir, CAMOUFOX_BINARY)):
        raise RuntimeError(f"{CAMOUFOX_BINARY} not found in {browser_dir}")
    return browser_dir


def download_extension(extension: dict[str, str], destination: str) -> None:
    url = extension["url"]
    parsed_url = urllib.parse.urlparse(url)
    if parsed_url.scheme != "https" or parsed_url.hostname != EXTENSION_HOST:
        raise ValueError(f"invalid extension URL for {extension['name']}")

    request = urllib.request.Request(url, headers={"User-Agent": DOWNLOAD_USER_AGENT})
    # URL uses HTTPS, the Mozilla extension host, and a pinned content digest.
    with urllib.request.urlopen(  # nosec B310  # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
        request,
        timeout=DOWNLOAD_TIMEOUT_SECONDS,
    ) as response:
        content = response.read()

    actual_sha256 = hashlib.sha256(content).hexdigest()
    if actual_sha256 != extension["sha256"]:
        raise RuntimeError(f"extension checksum mismatch for {extension['name']}")

    with open(destination, "wb") as extension_file:
        extension_file.write(content)


def main() -> None:
    camoufox_path = get_camoufox_path()
    extensions_dir = os.path.join(camoufox_path, "distribution", "extensions")
    policies_file = os.path.join(camoufox_path, "distribution", "policies.json")

    os.makedirs(extensions_dir, exist_ok=True)

    # Load an existing distribution/policies.json, or start fresh if this
    # camoufox build didn't ship a default one — its presence + layout varies
    # between browser builds (0.5.x dropped the default file, which used to
    # crash this script with FileNotFoundError). Don't assume it exists.
    if os.path.exists(policies_file):
        with open(policies_file) as f:
            policies = json.load(f)
    else:
        policies = {"policies": {}}

    policies.setdefault("policies", {})
    if "ExtensionSettings" not in policies["policies"]:
        policies["policies"]["ExtensionSettings"] = {}

    for ext in EXTENSIONS:
        ext_path = os.path.join(extensions_dir, f"{ext['id']}.xpi")

        print(f"Downloading {ext['name']}...")
        download_extension(ext, ext_path)

        policies["policies"]["ExtensionSettings"][ext["id"]] = {
            "installation_mode": "force_installed",
            "install_url": f"file://{ext_path}",
        }
        print(f"Installed {ext['name']} ({ext['id']})")

    extension_policies = policies["policies"].setdefault("3rdparty", {})
    extension_policies.setdefault("Extensions", {})[UBLOCK_EXTENSION_ID] = UBLOCK_POLICY

    with open(policies_file, "w") as f:
        json.dump(policies, f, indent=2)

    print("Extensions installed successfully")


if __name__ == "__main__":
    main()
