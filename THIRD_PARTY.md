# Third-party software

stealthy-auto-browse's own code (this repo) is licensed under the [AGPL-3.0-only](LICENSE). The
**published Docker image** bakes in a browser and browser extensions
at build time (`Dockerfile`: the pinned Camoufox release archive and
`RUN python /scripts/install_extensions.py`) that ship under their own licenses.
This file lists what the published image redistributes. It does not list dev-only
dependencies or anything a user fetches themselves after the box is running.

| Component | Kind | License (SPDX) | Source | Where it lives | Note |
|---|---|---|---|---|---|
| [Camoufox](https://github.com/daijro/camoufox) (custom Firefox browser binary) | fetched into image at build | `MPL-2.0` | https://github.com/daijro/camoufox | `Dockerfile` (release archive, pinned sha256) | The Camoufox browser is a Firefox fork; Firefox/Camoufox source is MPL-2.0. Full text: [`LICENSES/MPL-2.0.txt`](LICENSES/MPL-2.0.txt). The `camoufox` PyPI wrapper itself is MIT. |
| [uBlock Origin](https://github.com/gorhill/uBlock) | Firefox extension, installed at build | `GPL-3.0-only` | https://github.com/gorhill/uBlock | `scripts/install_extensions.py` (`.xpi` downloaded + installed into Camoufox) | Full text: [`LICENSES/GPL-3.0.txt`](LICENSES/GPL-3.0.txt). Corresponding source at the URL. The image ships it unmodified. On start, `app/ublock_lists.py` updates the filter lists in the container's copy and adds a few lines that reload them. |
| [LocalCDN](https://codeberg.org/nobody/LocalCDN) | Firefox extension, installed at build | `MPL-2.0` | https://codeberg.org/nobody/LocalCDN | `scripts/install_extensions.py` | Full text: [`LICENSES/MPL-2.0.txt`](LICENSES/MPL-2.0.txt). |
| [ClearURLs](https://github.com/ClearURLs/Addon) | Firefox extension, installed at build | `LGPL-3.0-only` | https://github.com/ClearURLs/Addon | `scripts/install_extensions.py` | Full text: [`LICENSES/LGPL-3.0.txt`](LICENSES/LGPL-3.0.txt). Corresponding source at the URL. |
| [Consent-O-Matic](https://github.com/cavi-au/Consent-O-Matic) | Firefox extension, installed at build | `MIT` | https://github.com/cavi-au/Consent-O-Matic | `scripts/install_extensions.py` | Permissive; attribution retained via this notice + upstream. |
| [fpgen](https://github.com/scrapfly/fingerprint-generator) and its fingerprint model | pip dependency of `camoufox`, model fetched at build | `Apache-2.0` | https://github.com/scrapfly/fingerprint-generator | `Dockerfile` (pip install, then the model release camoufox pins, checked against its sha256) | Generates the browser identity; permissive. |
| [Playwright](https://github.com/microsoft/playwright) | pip dependency (image) | `Apache-2.0` | https://github.com/microsoft/playwright | `Dockerfile` (pip install) | Drives the browser; permissive. |
| [PyAutoGUI](https://github.com/asweigart/pyautogui) | pip dependency (image) | `BSD-3-Clause` | https://github.com/asweigart/pyautogui | `Dockerfile` (pip install) | OS-level input; permissive. |

The extensions and Camoufox are fetched from their upstreams at build time and
baked into the image cache under the browser user's home. Because the image
redistributes MPL-2.0 (Camoufox, LocalCDN), GPL-3.0 (uBlock Origin), and
LGPL-3.0 (ClearURLs) components, the corresponding source is available at each
component's URL above, and their license texts are included under
[`LICENSES/`](LICENSES/). None of these are linked into or combined with
stealthy-auto-browse's own code. They run as a separate browser process
(aggregation), so they keep their own licenses and the repo's own source is AGPL-3.0-only.
