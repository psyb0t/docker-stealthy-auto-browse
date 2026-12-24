"""Stealth browser module using Camoufox."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import mimetypes
import os
import re
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse as _urlparse
from xml.sax.saxutils import escape as _xml_escape

from autolinuxdesk.logger import get_logger
from captcha_solver import (
    CaptchaSolverConfig,
    CaptchaSolverError,
    PreparedCaptchaSolverAddon,
    prepare_captcha_solver_addon,
    solve_captcha_task,
)
from ublock_lists import refresh_ublock_lists

log = get_logger(__name__)

try:
    from redis_sync import RedisSync
except ImportError:
    RedisSync = None  # type: ignore

# Path to JS files
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Default user data directory
DEFAULT_USER_DATA_DIR = "/userdata"

# Persisted browser properties file (stores Camoufox config, not raw fingerprint)
BROWSER_PROPS_FILE = Path(DEFAULT_USER_DATA_DIR) / "stealthy-auto-browse-props.json"

# prefers-color-scheme values pages can emulate. COLOR_SCHEME_DEFAULT turns
# emulation off and pages see the browser's own value again.
COLOR_SCHEMES = ("dark", "light", "no-preference")
COLOR_SCHEME_DEFAULT = "default"
# Playwright's emulate_media value that clears color-scheme emulation.
_PLAYWRIGHT_CLEAR_EMULATION = "null"

# Camoufox runs Playwright's evaluate calls and init scripts in an isolated
# world that sees the DOM but not the page's own JavaScript. A script prefixed
# with this runs in the page's world instead (needs main_world_eval=True).
MAIN_WORLD_PREFIX = "mw:"

_CAMOUFOX_TARGET_OS = "lin"
_FINGERPRINT_OS = "linux"
_FIREFOX_PREFS = {
    # Camoufox grants no user activation to evaluate calls, so enter_fullscreen's
    # requestFullscreen() would be refused. This lifts that one gesture check; it
    # does not mark the page as user-activated.
    "full-screen-api.allow-trusted-requests-only": False,
    # uBlock Origin loses its Mozilla signature when its filter lists are
    # refreshed (ublock_lists.py).
    "xpinstall.signatures.required": False,
}
_VIRTUAL_MEDIA_FIREFOX_PREFS = {
    "media.captureStream.enabled": True,
    "media.devices.insecure.enabled": True,
    "media.getusermedia.insecure.enabled": True,
}
# Persisted identities name the Firefox they were generated for. These keys
# carry that version and follow the installed browser after an upgrade.
_FIREFOX_VERSION_KEYS = ("navigator.userAgent", "headers.User-Agent")
_FIREFOX_VERSION_TOKENS = re.compile(r"(rv:|Firefox/)\d+\.0")
_WEBGL_CONFIG_PREFIXES = ("webGl:", "webGl2:")
# Identities generated before camoufox 0.5 carry these values. Stock Firefox
# reports its own (DNT "unspecified", GPC false, the protocol's own
# Accept-Encoding, a history length that grows as the tab navigates), and
# Camoufox keeps any value already in the config, so they are dropped to let
# the browser's real values show.
_STOCK_DEFAULT_KEYS = (
    "navigator.doNotTrack",
    "navigator.globalPrivacyControl",
    "headers.Accept-Encoding",
    "window.history.length",
)
_WINDOW_GEOMETRY_KEYS = (
    "window.outerWidth",
    "window.outerHeight",
    "window.innerWidth",
    "window.innerHeight",
    "window.screenX",
    "window.screenY",
)
_CAMOUFOX_FONTCONFIG_RELATIVE_PATHS = (
    Path("fontconfig/linux/fonts.conf"),
    Path("fontconfigs/linux/fonts.conf"),
)
_CAMOUFOX_FONTCONFIG_DIRECTORY_MARKER = '<dir prefix="cwd">fonts</dir>'
_CAMOUFOX_CONFIG_ENV_PREFIX = "CAMOU_CONFIG_"
_CAMOUFOX_CANVAS_NOISE_KEYS = (
    "canvas:aaCapOffset",
    "canvas:aaOffset",
)
_LINUX_SYSTEM_FONT_DIRECTORIES = (
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/opentype/urw-base35"),
)
_LINUX_BROWSER_FONT_FAMILIES = frozenset(
    {
        "Arial",
        "DejaVu Sans",
        "DejaVu Sans Mono",
        "DejaVu Serif",
        "Liberation Mono",
        "Liberation Sans",
        "Liberation Serif",
        "Nimbus Mono PS",
        "Nimbus Roman",
        "Nimbus Sans",
        "Times New Roman",
        "URW Bookman",
        "URW Gothic",
    }
)
_LINUX_CANVAS_FONT_ALIASES = {
    "Arial": "Arimo",
    "Times New Roman": "Arimo",
}
_CANVAS_CONTEXT_WARMUP_SCRIPT = r"""
async () => {
    if (typeof OffscreenCanvas !== "function" || typeof Worker !== "function") {
        throw new Error("canvas worker APIs are unavailable");
    }

    const text = "warmup A \ud83d\ude00 \u4e2d \u30ab";
    const draw = context => {
        context.font = "14px 'Arial'";
        context.fillText(text, 0, 12);
        context.font = "18px 'Times New Roman'";
        context.fillText(text, 0, 32);
        context.getImageData(0, 0, 64, 40);
    };
    draw(new OffscreenCanvas(64, 40).getContext("2d"));

    const workerSource = `
        "use strict";
        onmessage = event => {
            const canvas = new OffscreenCanvas(64, 40);
            const context = canvas.getContext("2d");
            context.font = "14px 'Arial'";
            context.fillText(event.data, 0, 12);
            context.font = "18px 'Times New Roman'";
            context.fillText(event.data, 0, 32);
            context.getImageData(0, 0, 64, 40);
            postMessage(true);
        };
    `;
    const workerUrl = URL.createObjectURL(
        new Blob([workerSource], {type: "text/javascript"}),
    );
    try {
        await new Promise((resolve, reject) => {
            const worker = new Worker(workerUrl);
            const timeout = setTimeout(() => {
                worker.terminate();
                reject(new Error("canvas worker warmup timed out"));
            }, 5000);
            worker.onmessage = () => {
                clearTimeout(timeout);
                worker.terminate();
                resolve();
            };
            worker.onerror = event => {
                clearTimeout(timeout);
                worker.terminate();
                reject(new Error(event.message));
            };
            worker.postMessage(text);
        });
    } finally {
        URL.revokeObjectURL(workerUrl);
    }
}
"""
_MOBILE_WEBGL_TEXTURE_EXTENSIONS = frozenset(
    {
        "WEBGL_compressed_texture_astc",
        "WEBGL_compressed_texture_etc",
        "WEBGL_compressed_texture_etc1",
    }
)

VIRTUAL_MEDIA_DIR = Path(os.environ.get("VIRTUAL_MEDIA_DIR", "/media"))
VIRTUAL_MEDIA_ORIGIN = "https://virtual-media.stealthy.invalid"
VIRTUAL_CAMERA_URL = f"{VIRTUAL_MEDIA_ORIGIN}/camera"
VIRTUAL_MICROPHONE_URL = f"{VIRTUAL_MEDIA_ORIGIN}/microphone"
VIRTUAL_MEDIA_STATE_URL = f"{VIRTUAL_MEDIA_ORIGIN}/state"
VIRTUAL_MEDIA_UPLOAD_MAX_BYTES_DEFAULT = 50 * 1024 * 1024
_VIRTUAL_MEDIA_CAMERA = "camera"
_VIRTUAL_MEDIA_MICROPHONE = "microphone"
_VIRTUAL_MEDIA_KINDS = frozenset({_VIRTUAL_MEDIA_CAMERA, _VIRTUAL_MEDIA_MICROPHONE})
_VIRTUAL_MEDIA_ROUTE_KINDS = {
    "/camera": _VIRTUAL_MEDIA_CAMERA,
    "/microphone": _VIRTUAL_MEDIA_MICROPHONE,
}
_VIRTUAL_MEDIA_STREAM_KINDS = {
    _VIRTUAL_MEDIA_CAMERA: "video",
    _VIRTUAL_MEDIA_MICROPHONE: "audio",
}
_VIRTUAL_MEDIA_STREAM_SELECTORS = {
    _VIRTUAL_MEDIA_CAMERA: "v",
    _VIRTUAL_MEDIA_MICROPHONE: "a",
}
_VIRTUAL_MEDIA_PROBE_TIMEOUT_SECONDS = 10
_VIRTUAL_MEDIA_CHANGE_EVENT = "stealthyvirtualmediachange"

_VIRTUAL_MEDIA_INIT_SCRIPT = """
({ cameraUrl, microphoneUrl, dynamic, stateUrl, initialState, changeEvent }) => {
    const mediaDevices = navigator.mediaDevices;
    if (!mediaDevices || !mediaDevices.getUserMedia) {
        return;
    }

    const nativeGetUserMedia = mediaDevices.getUserMedia.bind(mediaDevices);
    const keepAlive = [];

    const wantsSource = value => value !== false && value !== undefined;
    const captureTrack = async (url, kind) => {
        const element = document.createElement(kind === "video" ? "video" : "audio");
        element.crossOrigin = "anonymous";
        element.src = url;
        element.autoplay = true;
        element.loop = true;
        element.muted = true;
        element.playsInline = true;
        element.style.cssText = "display:none!important";
        document.documentElement.appendChild(element);

        const capture = element.captureStream || element.mozCaptureStream;
        if (!capture) {
            throw new Error("Firefox does not support media-element stream capture");
        }
        const stream = capture.call(element);
        await element.play();

        const trackGetter = kind === "video" ? "getVideoTracks" : "getAudioTracks";
        for (let attempt = 0; attempt < 100; attempt += 1) {
            const track = stream[trackGetter]()[0];
            if (track) {
                keepAlive.push(element, stream);
                return track;
            }
            await new Promise(resolve => setTimeout(resolve, 50));
        }
        throw new Error(`Virtual ${kind} source produced no track`);
    };

    const fetchVirtualMediaState = async () => {
        const response = await fetch(stateUrl, { cache: "no-store" });
        if (!response.ok) {
            throw new DOMException("Virtual media state is unavailable", "NotFoundError");
        }
        return response.json();
    };

    let latestVirtualMediaState = initialState;
    const refreshVirtualMediaState = async () => {
        latestVirtualMediaState = await fetchVirtualMediaState();
        return latestVirtualMediaState;
    };
    window.addEventListener(changeEvent, event => {
        latestVirtualMediaState = event.detail;
    });
    void refreshVirtualMediaState().catch(error => {
        console.warn("Virtual media initial state refresh failed", error.name);
    });

    const createDynamicVideoTrack = async () => {
        const canvas = document.createElement("canvas");
        canvas.width = 1;
        canvas.height = 1;
        const drawingContext = canvas.getContext("2d");
        const element = document.createElement("video");
        element.crossOrigin = "anonymous";
        element.autoplay = true;
        element.loop = true;
        element.muted = true;
        element.playsInline = true;
        element.style.cssText = "display:none!important";
        document.documentElement.appendChild(element);

        const stream = canvas.captureStream(30);
        const track = stream.getVideoTracks()[0];
        if (!track) {
            throw new Error("Virtual camera canvas produced no track");
        }
        drawingContext.fillStyle = "black";
        drawingContext.fillRect(0, 0, canvas.width, canvas.height);

        let lastRevision = -1;
        const draw = () => {
            if (element.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
                const width = element.videoWidth || 1;
                const height = element.videoHeight || 1;
                if (canvas.width !== width || canvas.height !== height) {
                    canvas.width = width;
                    canvas.height = height;
                }
                drawingContext.drawImage(element, 0, 0, canvas.width, canvas.height);
            }
            requestAnimationFrame(draw);
        };
        draw();

        const selectRevision = state => {
            if (!state.camera) {
                throw new DOMException("No virtual camera source is configured", "NotFoundError");
            }
            if (state.revision === lastRevision) {
                return;
            }
            lastRevision = state.revision;
            element.src = `${cameraUrl}?revision=${encodeURIComponent(state.revision)}`;
            element.load();
            element.play().catch(error => {
                console.warn("Virtual camera playback failed", error.name);
            });
        };
        selectRevision(latestVirtualMediaState);
        window.addEventListener(changeEvent, event => {
            try {
                selectRevision(event.detail);
            } catch (error) {
                console.warn("Virtual camera source update failed", error.name);
            }
        });
        setInterval(async () => {
            try {
                selectRevision(await refreshVirtualMediaState());
            } catch (error) {
                console.warn("Virtual camera source poll failed", error.name);
            }
        }, 250);
        keepAlive.push(canvas, element, stream);
        return track;
    };

    const createDynamicAudioTrack = async () => {
        let lastRevision = -1;
        let activeSource = null;
        let sender;
        const createSource = async state => {
            if (!state.microphone) {
                throw new DOMException("No virtual microphone source is configured", "NotFoundError");
            }
            const element = document.createElement("audio");
            element.crossOrigin = "anonymous";
            element.autoplay = true;
            element.loop = true;
            element.style.cssText = "display:none!important";
            document.documentElement.appendChild(element);
            element.src = `${microphoneUrl}?revision=${encodeURIComponent(state.revision)}`;
            element.load();
            element.play().catch(error => {
                console.warn("Virtual microphone playback failed", error.name);
            });

            try {
                const capture = element.captureStream || element.mozCaptureStream;
                if (!capture) {
                    throw new Error("Firefox does not support media-element stream capture");
                }
                const stream = capture.call(element);
                for (let attempt = 0; attempt < 100; attempt += 1) {
                    const track = stream.getAudioTracks()[0];
                    if (track) {
                        return { element, stream, track };
                    }
                    await new Promise(resolve => setTimeout(resolve, 50));
                }
                throw new Error("Virtual microphone source produced no track");
            } catch (error) {
                element.remove();
                throw error;
            }
        };
        const initialSource = await createSource(latestVirtualMediaState);
        const senderConnection = new RTCPeerConnection();
        const receiverConnection = new RTCPeerConnection();
        const receivedTrack = new Promise(resolve => {
            receiverConnection.addEventListener("track", event => {
                resolve(event.track);
            }, { once: true });
        });
        senderConnection.addEventListener("icecandidate", event => {
            if (event.candidate) {
                receiverConnection.addIceCandidate(event.candidate).catch(error => {
                    console.warn("Virtual microphone receiver candidate failed", error.name);
                });
            }
        });
        receiverConnection.addEventListener("icecandidate", event => {
            if (event.candidate) {
                senderConnection.addIceCandidate(event.candidate).catch(error => {
                    console.warn("Virtual microphone sender candidate failed", error.name);
                });
            }
        });
        sender = senderConnection.addTrack(initialSource.track, initialSource.stream);
        const offer = await senderConnection.createOffer();
        await senderConnection.setLocalDescription(offer);
        await receiverConnection.setRemoteDescription(offer);
        const answer = await receiverConnection.createAnswer();
        await receiverConnection.setLocalDescription(answer);
        await senderConnection.setRemoteDescription(answer);
        const track = await receivedTrack;
        if (!(track instanceof MediaStreamTrack)) {
            throw new Error("Virtual microphone loopback produced no track");
        }
        activeSource = initialSource;
        lastRevision = latestVirtualMediaState.revision;
        const selectRevision = async state => {
            if (state.revision === lastRevision) {
                return;
            }
            const nextSource = await createSource(state);
            await sender.replaceTrack(nextSource.track);
            activeSource.element.pause();
            activeSource = nextSource;
            lastRevision = state.revision;
            keepAlive.push(nextSource.element, nextSource.stream);
        };
        window.addEventListener(changeEvent, event => {
            void selectRevision(event.detail).catch(error => {
                console.warn("Virtual microphone source update failed", error.name);
            });
        });
        setInterval(async () => {
            try {
                await selectRevision(await refreshVirtualMediaState());
            } catch (error) {
                console.warn("Virtual microphone source poll failed", error.name);
            }
        }, 250);
        keepAlive.push(
            initialSource.element,
            initialSource.stream,
            senderConnection,
            receiverConnection,
        );
        return track;
    };

    Object.defineProperty(mediaDevices, "getUserMedia", {
        configurable: true,
        value: async constraints => {
            const requested = constraints || {};
            const useCamera = wantsSource(requested.video);
            const useMicrophone = wantsSource(requested.audio);

            if (!useCamera && !useMicrophone) {
                return nativeGetUserMedia(requested);
            }

            if (useCamera && !cameraUrl) {
                throw new DOMException("No virtual camera source is configured", "NotFoundError");
            }
            if (useMicrophone && !microphoneUrl) {
                throw new DOMException("No virtual microphone source is configured", "NotFoundError");
            }

            if (dynamic) {
                if (useCamera && !latestVirtualMediaState.camera) {
                    throw new DOMException("No virtual camera source is configured", "NotFoundError");
                }
                if (useMicrophone && !latestVirtualMediaState.microphone) {
                    throw new DOMException("No virtual microphone source is configured", "NotFoundError");
                }
            }

            const trackRequests = [];
            if (useCamera) {
                trackRequests.push(
                    dynamic ? createDynamicVideoTrack() : captureTrack(cameraUrl, "video"),
                );
            }
            if (useMicrophone) {
                trackRequests.push(
                    dynamic ? createDynamicAudioTrack() : captureTrack(microphoneUrl, "audio"),
                );
            }

            return new MediaStream(await Promise.all(trackRequests));
        },
    });
}
"""


def _virtual_media_directory() -> Path:
    """Resolve the configured virtual-media root directory."""
    try:
        media_dir = VIRTUAL_MEDIA_DIR.resolve(strict=True)
    except OSError as error:
        raise BrowserError(
            f"VIRTUAL_MEDIA_DIR could not be resolved: {error}"
        ) from error
    if not media_dir.is_dir():
        raise BrowserError("VIRTUAL_MEDIA_DIR must name a directory")
    return media_dir


def _resolve_virtual_media_source(
    source_name: str,
    media_dir: Path | None = None,
) -> Path:
    """Resolve a relative, regular media file without allowing root escape."""
    if (
        not isinstance(source_name, str)
        or not source_name
        or source_name != source_name.strip()
    ):
        raise BrowserError("virtual media source must be a non-empty relative path")

    requested = Path(source_name)
    if requested.is_absolute() or any(
        part in {"", ".", ".."} for part in requested.parts
    ):
        raise BrowserError("virtual media source must be a safe relative path")

    root = media_dir or _virtual_media_directory()
    try:
        resolved = (root / requested).resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise BrowserError("virtual media source could not be resolved") from error
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise BrowserError(
            "virtual media source must be a regular file inside VIRTUAL_MEDIA_DIR"
        )
    return resolved


def _virtual_media_file(variable_name: str) -> Path | None:
    """Resolve one configured virtual-media file within VIRTUAL_MEDIA_DIR."""
    raw_path = os.environ.get(variable_name, "").strip()
    if not raw_path:
        return None

    requested = Path(raw_path)
    if not requested.is_absolute():
        return _resolve_virtual_media_source(raw_path)

    media_dir = _virtual_media_directory()
    try:
        resolved = requested.resolve(strict=True)
    except OSError as error:
        raise BrowserError(f"{variable_name} could not be resolved: {error}") from error
    if not resolved.is_relative_to(media_dir) or not resolved.is_file():
        raise BrowserError(
            f"{variable_name} must name a regular file inside {media_dir}"
        )
    return resolved


def _virtual_media_enabled() -> bool:
    """Parse the opt-in dynamic media switch at startup."""
    value = os.environ.get("VIRTUAL_MEDIA_DYNAMIC", "false").strip().lower()
    if value in {"1", "true", "yes"}:
        return True
    if value in {"0", "false", "no", ""}:
        return False
    raise BrowserError("VIRTUAL_MEDIA_DYNAMIC must be true or false")


# DESK_DARK_MODE is the base image's switch for a dark desktop; its accepted
# values match the base entrypoint, which already refuses anything else.
_DARK_MODE_ON = frozenset({"true", "1", "yes", "on"})
_DARK_MODE_OFF = frozenset({"false", "0", "no", "off"})


def _dark_mode_enabled() -> bool:
    """Parse DESK_DARK_MODE: on makes pages start in the dark color scheme."""
    value = os.environ.get("DESK_DARK_MODE")
    if value is None or value in _DARK_MODE_OFF:
        return False
    if value in _DARK_MODE_ON:
        return True
    raise BrowserError("DESK_DARK_MODE must be true/1/yes/on or false/0/no/off")


def _virtual_media_upload_max_bytes() -> int:
    """Parse the bounded dynamic upload size at startup."""
    raw_value = os.environ.get(
        "VIRTUAL_MEDIA_UPLOAD_MAX_BYTES", str(VIRTUAL_MEDIA_UPLOAD_MAX_BYTES_DEFAULT)
    ).strip()
    try:
        value = int(raw_value)
    except ValueError as error:
        raise BrowserError(
            "VIRTUAL_MEDIA_UPLOAD_MAX_BYTES must be a positive integer"
        ) from error
    if value < 1:
        raise BrowserError("VIRTUAL_MEDIA_UPLOAD_MAX_BYTES must be a positive integer")
    return value


def _get_default_viewport() -> tuple[int, int]:
    """Get default viewport size from XVFB_RESOLUTION env var (WxH format)."""
    xvfb_res = os.environ.get("XVFB_RESOLUTION", "1920x1080")
    parts = xvfb_res.split("x")
    width = int(parts[0]) if parts else 1920
    height = int(parts[1]) if len(parts) > 1 else 1080
    return width, height


def _load_persisted_config() -> dict[str, Any] | None:
    """Load persisted Camoufox config from file if exists."""
    if not BROWSER_PROPS_FILE.exists():
        return None

    try:
        with open(BROWSER_PROPS_FILE, encoding="utf-8") as f:
            config = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    return config if isinstance(config, dict) else None


def _save_config(config: dict[str, Any]) -> None:
    """Save Camoufox config to file for persistence."""
    BROWSER_PROPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(BROWSER_PROPS_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)


def _drop_unknown_webgl_identity(config: dict[str, Any]) -> None:
    """Forget a persisted GPU that Camoufox has no WebGL data for.

    Camoufox rebuilds the WebGL parameters from the persisted vendor and
    renderer and refuses a pair it has never recorded on Linux. Dropping the
    pair lets it draw a new GPU that fits the rest of the identity.
    """
    from camoufox.webgl import firefox_gpus

    gpu = (config.get("webGl:vendor"), config.get("webGl:renderer"))
    if gpu == (None, None) or gpu in firefox_gpus(_CAMOUFOX_TARGET_OS):
        return
    log.warning(
        "persisted WebGL GPU is unknown to Camoufox; drawing a new Linux GPU",
        extra={"reason": "invalid_persisted_webgl_cohort"},
    )
    for key in tuple(config):
        if key.startswith(_WEBGL_CONFIG_PREFIXES):
            config.pop(key)


def _drop_stock_default_overrides(config: dict[str, Any]) -> None:
    """Remove persisted values that stock Firefox decides for itself."""
    for key in _STOCK_DEFAULT_KEYS:
        config.pop(key, None)


def _align_firefox_version(config: dict[str, Any], firefox_major: str) -> None:
    """Make a persisted User-Agent name the Firefox that is installed now."""
    for key in _FIREFOX_VERSION_KEYS:
        value = config.get(key)
        if isinstance(value, str):
            config[key] = _FIREFOX_VERSION_TOKENS.sub(
                lambda match: f"{match.group(1)}{firefox_major}.0",
                value,
            )


def _filter_mobile_webgl_extensions(config: dict[str, Any]) -> None:
    """Remove mobile texture formats from both desktop WebGL contexts."""
    for key in ("webGl:supportedExtensions", "webGl2:supportedExtensions"):
        extensions = config.get(key)
        if not isinstance(extensions, list):
            continue
        config[key] = [
            extension
            for extension in extensions
            if extension not in _MOBILE_WEBGL_TEXTURE_EXTENSIONS
        ]


def _prepare_linux_font_families(config: dict[str, Any]) -> None:
    """Expose installed Linux families and stable canvas compatibility aliases."""
    configured_fonts = config.get("fonts", [])
    if not isinstance(configured_fonts, list) or any(
        not isinstance(font, str) for font in configured_fonts
    ):
        raise BrowserError("Camoufox font configuration is invalid")
    config["fonts"] = sorted(set(configured_fonts).union(_LINUX_BROWSER_FONT_FAMILIES))


def _refresh_camoufox_environment(
    config: dict[str, Any],
    options: dict[str, Any],
) -> None:
    """Encode the finalized fingerprint after Camoufox mutates it."""
    from camoufox.utils import get_env_vars

    for key in _CAMOUFOX_CANVAS_NOISE_KEYS:
        config.pop(key, None)
    _filter_mobile_webgl_extensions(config)

    environment = options.get("env")
    if not isinstance(environment, dict):
        raise BrowserError("Camoufox launch environment is invalid")
    for key in tuple(environment):
        if key.startswith(_CAMOUFOX_CONFIG_ENV_PREFIX):
            environment.pop(key)
    environment.update(get_env_vars(config, _CAMOUFOX_TARGET_OS))


def _update_config_screen(config: dict[str, Any], width: int, height: int) -> None:
    """Match the screen to the display and let the window report its real size.

    The window's size and position come from the real browser window, which
    _fit_window_to_screen keeps inside the display. Forcing them instead made
    the claimed window disagree with the real toolbar height, and on Firefox
    156 report an outer window taller than the screen.
    """
    config["screen.width"] = width
    config["screen.height"] = height
    config["screen.availWidth"] = width
    config["screen.availHeight"] = height
    config["screen.availLeft"] = 0
    config["screen.availTop"] = 0
    for key in _WINDOW_GEOMETRY_KEYS:
        config.pop(key, None)


def _fit_window_to_screen(window_id: str, width: int, height: int) -> None:
    """Size a browser window so it and its window-manager frame fit the screen.

    Openbox draws a title bar above the window and a border around it, so a
    window sized to the full display hangs off the bottom of the screen.
    """
    result = subprocess.run(
        ["xdotool", "getwindowgeometry", "--shell", window_id],
        capture_output=True,
        text=True,
    )
    geometry = dict(
        line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
    )
    try:
        left, top = int(geometry["X"]), int(geometry["Y"])
    except (KeyError, ValueError):
        log.warning(
            "browser window geometry is unreadable; sizing it to the full display",
            extra={"reason": "window_geometry_unreadable", "stderr": result.stderr},
        )
        left = top = 0
    subprocess.run(
        [
            "xdotool",
            "windowsize",
            window_id,
            str(width - 2 * left),
            str(height - top - left),
        ]
    )


def _window_geometry(window_id: str) -> dict[str, int]:
    try:
        result = subprocess.run(
            ["xdotool", "getwindowgeometry", "--shell", window_id],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        values = dict(
            line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
        )
        return {
            "x": int(values["X"]),
            "y": int(values["Y"]),
            "width": int(values["WIDTH"]),
            "height": int(values["HEIGHT"]),
        }
    except (OSError, subprocess.SubprocessError, KeyError, ValueError) as error:
        raise BrowserError("failed to read browser window geometry") from error


def _log_browser_postmortem() -> None:
    """Capture crash diagnostics at the moment the health probe fails.

    Best-effort. Each probe is wrapped so a failure to gather one signal
    doesn't suppress the others. Output goes to log.warning so the operator
    sees it even when running with default log level. Most common cause is
    OOM (heavy site like Facebook + persistent profile accumulation); less
    common are renderer segfaults and external SIGKILL (docker oom-killer,
    `docker stop`, `kill -9`).
    """
    # 1. Process inventory — are Camoufox / Firefox processes still alive?
    try:
        proc = subprocess.run(
            ["pgrep", "-af", "camoufox-bin"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        alive = proc.stdout.strip() or "<none>"
        log.warning("postmortem: camoufox-bin processes: %s", alive)
    except Exception as e:
        log.warning("postmortem: pgrep failed: %s", e)

    # 2. dmesg — does the kernel report an OOM kill of Camoufox? Requires
    # the container to be able to read kernel logs (most envs allow it
    # read-only). If `dmesg` is missing or unprivileged, skip silently —
    # this is a hint, not a guarantee.
    try:
        proc = subprocess.run(
            ["dmesg", "--ctime"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        oom_lines = [
            line
            for line in proc.stdout.splitlines()[-200:]
            if "killed process" in line.lower()
            or "out of memory" in line.lower()
            or "camoufox" in line.lower()
            or "firefox" in line.lower()
        ]
        if oom_lines:
            log.warning(
                "postmortem: dmesg recent OOM / camoufox lines:\n  %s",
                "\n  ".join(oom_lines[-5:]),
            )
        else:
            log.warning("postmortem: no recent OOM / camoufox lines in dmesg")
    except FileNotFoundError:
        log.warning("postmortem: dmesg not available in container")
    except Exception as e:
        log.warning("postmortem: dmesg failed: %s", e)

    # 3. Memory + load snapshot — how tight was it at crash time?
    try:
        with open("/proc/meminfo") as f:
            meminfo = f.read()
        wanted_keys = ("MemTotal:", "MemAvailable:", "MemFree:", "SwapFree:")
        summary = [
            line
            for line in meminfo.splitlines()
            if any(line.startswith(k) for k in wanted_keys)
        ]
        log.warning("postmortem: memory: %s", " | ".join(summary))
    except Exception as e:
        log.warning("postmortem: meminfo read failed: %s", e)

    try:
        with open("/proc/loadavg") as f:
            log.warning("postmortem: loadavg: %s", f.read().strip())
    except Exception as e:
        log.warning("postmortem: loadavg read failed: %s", e)


class BrowserError(Exception):
    """Browser error."""


@dataclass
class BrowserState:
    """Current browser state."""

    url: str = ""
    title: str = ""
    content: str = ""
    screenshot_b64: str = ""


@dataclass
class BrowserConfig:
    """Browser configuration."""

    timeout: float = 30.0
    virtual_camera_file: Path | None = None
    virtual_microphone_file: Path | None = None
    virtual_media_dynamic: bool = False
    virtual_media_upload_max_bytes: int = VIRTUAL_MEDIA_UPLOAD_MAX_BYTES_DEFAULT
    captcha_solver: CaptchaSolverConfig = field(default_factory=CaptchaSolverConfig)
    dark_mode: bool = False

    @classmethod
    def from_environment(cls) -> "BrowserConfig":
        """Load browser configuration from validated environment variables."""
        virtual_media_dynamic = _virtual_media_enabled()
        return cls(
            virtual_camera_file=_virtual_media_file("VIRTUAL_CAMERA_FILE"),
            virtual_microphone_file=_virtual_media_file("VIRTUAL_MICROPHONE_FILE"),
            virtual_media_dynamic=virtual_media_dynamic,
            virtual_media_upload_max_bytes=_virtual_media_upload_max_bytes(),
            captcha_solver=CaptchaSolverConfig.from_environment(),
            dark_mode=_dark_mode_enabled(),
        )


class Browser:
    """Stealth browser using Camoufox (Firefox-based, no CDP)."""

    def __init__(self, config: BrowserConfig | None = None) -> None:
        self.config = config or BrowserConfig()
        self._playwright: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._state = BrowserState()
        self._fontconfig_directory: tempfile.TemporaryDirectory[str] | None = None
        self._captcha_solver_addon: PreparedCaptchaSolverAddon | None = None
        self._ublock_lists_checked = False
        self._redis_sync = RedisSync() if RedisSync else None
        self._virtual_media_sources: dict[str, Path | None] = {
            _VIRTUAL_MEDIA_CAMERA: self.config.virtual_camera_file,
            _VIRTUAL_MEDIA_MICROPHONE: self.config.virtual_microphone_file,
        }
        self._virtual_media_revision = 0
        # Emulated prefers-color-scheme, or None for the browser's own value.
        # Kept here so it survives a relaunch and reaches pages opened later.
        # DESK_DARK_MODE starts it at dark, as set_color_scheme("dark") would.
        self._color_scheme: str | None = "dark" if self.config.dark_mode else None

    @property
    def color_scheme(self) -> str:
        """The emulated prefers-color-scheme, or COLOR_SCHEME_DEFAULT."""
        return self._color_scheme or COLOR_SCHEME_DEFAULT

    async def set_color_scheme(self, scheme: str) -> int:
        """Emulate prefers-color-scheme on every open page and every page
        opened later. COLOR_SCHEME_DEFAULT turns emulation off. Returns the
        number of open pages it was applied to."""
        if scheme != COLOR_SCHEME_DEFAULT and scheme not in COLOR_SCHEMES:
            raise ValueError(f"unknown color scheme: {scheme}")
        self._color_scheme = None if scheme == COLOR_SCHEME_DEFAULT else scheme
        if self._context is None:
            return 0
        pages = list(self._context.pages)
        for page in pages:
            await self.apply_color_scheme(page)
        return len(pages)

    async def apply_color_scheme(self, page: Any) -> None:
        """Apply the current color scheme to one page."""
        await page.emulate_media(
            color_scheme=self._color_scheme or _PLAYWRIGHT_CLEAR_EMULATION
        )

    def _on_new_page_color_scheme(self, page: Any) -> None:
        """Context `page` handler: give pages a site opens the same scheme."""
        if self._color_scheme is None:
            return
        asyncio.ensure_future(self._apply_color_scheme_logged(page))

    async def _apply_color_scheme_logged(self, page: Any) -> None:
        try:
            await self.apply_color_scheme(page)
        except Exception as error:  # a page closed before it was set up is not fatal
            log.warning(
                "browser: could not apply color scheme to a new page: %s", error
            )

    @property
    def state(self) -> BrowserState:
        """Current browser state."""
        return self._state

    @property
    def is_running(self) -> bool:
        """Check if browser is running (process started; not a health probe)."""
        return self._browser is not None

    @property
    def page(self) -> Any:
        """Current page object for direct access."""
        return self._page

    def virtual_media_state(self) -> dict[str, Any]:
        """Return active virtual-media flags and dynamic source metadata."""
        return {
            _VIRTUAL_MEDIA_CAMERA: (
                self._virtual_media_sources[_VIRTUAL_MEDIA_CAMERA] is not None
            ),
            _VIRTUAL_MEDIA_MICROPHONE: (
                self._virtual_media_sources[_VIRTUAL_MEDIA_MICROPHONE] is not None
            ),
            "dynamic": self.config.virtual_media_dynamic,
            "revision": self._virtual_media_revision,
            "sources": {
                kind: source.name if source else None
                for kind, source in self._virtual_media_sources.items()
            },
        }

    async def notify_virtual_media_source_change(self) -> None:
        """Push a source revision to open pages without exposing file paths."""
        if self._context is None:
            return
        payload = {
            "eventName": _VIRTUAL_MEDIA_CHANGE_EVENT,
            "state": self.virtual_media_state(),
        }
        for page in self._context.pages:
            try:
                await page.evaluate(
                    MAIN_WORLD_PREFIX
                    + """payload => {
                        window.dispatchEvent(
                            new CustomEvent(payload.eventName, { detail: payload.state }),
                        );
                    }""",
                    payload,
                )
            except Exception as error:
                log.warning(
                    "virtual media source update notification failed",
                    extra={"reason": "page_notification_failed"},
                    exc_info=error,
                )

    def set_virtual_media_source(
        self,
        kind: str,
        source_name: str,
    ) -> dict[str, Any]:
        """Select an approved file source without replacing active page tracks."""
        self._require_dynamic_virtual_media()
        normalized_kind = self._virtual_media_kind(kind)
        source = _resolve_virtual_media_source(source_name)
        self._virtual_media_sources[normalized_kind] = source
        self._virtual_media_revision += 1
        log.info(
            "virtual media source selected",
            extra={"kind": normalized_kind, "revision": self._virtual_media_revision},
        )
        return self.virtual_media_state()

    def upload_virtual_media(
        self,
        kind: str,
        filename: str,
        content_b64: str,
        activate: bool = False,
    ) -> dict[str, Any]:
        """Store bounded base64 media under the configured root and optionally select it."""
        self._require_dynamic_virtual_media()
        normalized_kind = self._virtual_media_kind(kind)
        media_dir = _virtual_media_directory()
        if not os.access(media_dir, os.W_OK):
            raise BrowserError("VIRTUAL_MEDIA_DIR must be writable to upload media")
        destination = self._virtual_media_upload_destination(
            normalized_kind,
            filename,
            media_dir,
        )
        content = self._decode_virtual_media_upload(content_b64)
        self._write_virtual_media_upload(
            destination,
            content,
            normalized_kind,
        )

        result: dict[str, Any] = {"filename": destination.name}
        if activate:
            self._virtual_media_sources[normalized_kind] = destination
            self._virtual_media_revision += 1
            result["state"] = self.virtual_media_state()
        log.info(
            "virtual media uploaded",
            extra={"kind": normalized_kind, "activated": activate},
        )
        return result

    def _require_dynamic_virtual_media(self) -> None:
        """Reject runtime source control when the startup opt-in is disabled."""
        if not self.config.virtual_media_dynamic:
            raise BrowserError("dynamic virtual media is disabled")

    @staticmethod
    def _virtual_media_kind(kind: str) -> str:
        """Validate the finite virtual-media source kind enum."""
        if kind not in _VIRTUAL_MEDIA_KINDS:
            raise BrowserError("virtual media kind must be camera or microphone")
        return kind

    @staticmethod
    def _virtual_media_upload_destination(
        kind: str,
        filename: str,
        media_dir: Path,
    ) -> Path:
        """Derive a unique contained target from a safe, typed media filename."""
        if (
            not isinstance(filename, str)
            or not filename
            or filename != filename.strip()
        ):
            raise BrowserError("virtual media filename must be a non-empty basename")

        requested = Path(filename)
        if requested.name != filename or filename in {".", ".."}:
            raise BrowserError("virtual media filename must be a safe basename")

        suffix = requested.suffix.lower()
        if not suffix:
            raise BrowserError("virtual media filename must include a media extension")

        stream_kind = _VIRTUAL_MEDIA_STREAM_KINDS[kind]
        declared_mime, _ = mimetypes.guess_type(requested.name)
        if not declared_mime or not declared_mime.startswith(f"{stream_kind}/"):
            raise BrowserError(
                f"virtual media filename must declare a {stream_kind} media type"
            )

        destination = media_dir / f"{uuid.uuid4().hex}{suffix}"
        resolved_destination = destination.resolve(strict=False)
        if not resolved_destination.is_relative_to(media_dir):
            raise BrowserError(
                "virtual media filename must remain inside VIRTUAL_MEDIA_DIR"
            )
        return resolved_destination

    def _decode_virtual_media_upload(self, content_b64: str) -> bytes:
        """Strictly decode a bounded base64 upload before writing it to disk."""
        if not isinstance(content_b64, str):
            raise BrowserError("virtual media content must be a base64 string")

        maximum_encoded_length = (
            (self.config.virtual_media_upload_max_bytes + 2) // 3
        ) * 4
        if len(content_b64) > maximum_encoded_length:
            raise BrowserError("virtual media upload exceeds configured size limit")

        try:
            content = base64.b64decode(content_b64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise BrowserError("virtual media content must be strict base64") from error
        if len(content) > self.config.virtual_media_upload_max_bytes:
            raise BrowserError("virtual media upload exceeds configured size limit")
        return content

    @staticmethod
    def _validate_virtual_media_upload(kind: str, temporary_path: Path) -> None:
        """Require uploaded bytes to contain the requested media stream kind."""
        stream_kind = _VIRTUAL_MEDIA_STREAM_KINDS[kind]
        stream_selector = _VIRTUAL_MEDIA_STREAM_SELECTORS[kind]
        try:
            probe = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    f"{stream_selector}:0",
                    "-show_entries",
                    "stream=codec_type",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(temporary_path),
                ],
                capture_output=True,
                check=False,
                text=True,
                timeout=_VIRTUAL_MEDIA_PROBE_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise BrowserError("virtual media upload validation failed") from error
        if probe.returncode != 0 or probe.stdout.strip() != stream_kind:
            raise BrowserError(
                f"virtual media upload must contain a {stream_kind} stream"
            )

    @classmethod
    def _write_virtual_media_upload(
        cls,
        destination: Path,
        content: bytes,
        kind: str,
    ) -> None:
        """Validate then atomically store media at a private, contained target."""
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=".virtual-media-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                os.fchmod(temporary_file.fileno(), 0o600)
                temporary_file.write(content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            cls._validate_virtual_media_upload(kind, temporary_path)
            os.replace(temporary_path, destination)
            _resolve_virtual_media_source(destination.name, destination.parent)
        except OSError as error:
            raise BrowserError("virtual media upload could not be stored") from error
        finally:
            if temporary_path and temporary_path.exists():
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    log.warning(
                        "virtual media temporary upload cleanup failed",
                        extra={"reason": "temporary_upload_cleanup"},
                    )

    async def is_healthy(self) -> bool:
        """Probe whether the browser context + page are still usable.

        Camoufox/Firefox can die mid-session (OOM, segfault, killed) while
        the Python app stays alive. Playwright leaves the dead Page object
        in self._page and every subsequent call fails with
        "Connection closed while reading from the driver" or
        "Target page, context or browser has been closed".

        `self._context.pages` is just a cached Python list — it returns
        without round-tripping to Firefox, so it can't tell us the process
        died. We do an actual RPC (`context.cookies()`) to force Playwright
        to talk to the driver. If the driver is gone, this raises.

        Returns False if anything in the chain is dead so the caller can
        relaunch.
        """
        if self._context is None or self._browser is None:
            return False
        try:
            # Round-trip to the driver. Cheap, side-effect-free, fails fast
            # if Firefox is dead with "Connection closed" / "Target ... closed".
            await self._context.cookies()
        except Exception as e:
            log.warning("browser: health probe failed: %s", e)
            return False
        if self._page is not None:
            try:
                if self._page.is_closed():
                    # Page is dead but context may still be fine — caller
                    # should pick another page from the pool.
                    self._page = None
            except Exception:
                return False
        return True

    async def ensure_healthy(self) -> bool:
        """If the browser died, tear down + relaunch.

        Returns True if the browser is healthy (or was successfully
        relaunched), False if relaunch failed. Logs every recovery attempt
        so failed runs aren't silent.
        """
        if await self.is_healthy():
            return True
        log.warning(
            "browser: unhealthy state detected — tearing down and relaunching",
        )
        # Capture as much post-mortem context as we can BEFORE tearing down.
        # Crashes are usually OOM (Facebook etc. + accumulated persistent
        # profile state), but they can also be Firefox segfaults / asserts.
        _log_browser_postmortem()
        return await self.relaunch()

    async def relaunch(self) -> bool:
        """Tear the browser down and start it again on the same profile.

        Returns False if the new launch failed. Cookies and storage survive
        because the context is persistent on disk.
        """
        try:
            await self.stop()
        except Exception as e:
            log.warning("browser: stop during recovery failed: %s", e)
        try:
            await self.start()
        except Exception as e:
            log.error("browser: relaunch failed: %s", e)
            return False
        log.info("browser: relaunched successfully")
        return True

    def _on_page_crash(self, page: Any) -> None:
        """Playwright fires this when a page's renderer process crashes.

        Logged at WARNING so it shows up in operational logs even if the
        recovery path successfully relaunches afterwards. Tells the
        operator WHICH page died (URL) which the health probe alone can't.
        """
        url = ""
        try:
            url = page.url
        except Exception:
            pass
        log.warning("browser: page crashed url=%s", url)

    def _on_context_close(self) -> None:
        """Playwright fires this when the browser context is gone — Camoufox
        process exited (clean or crashed). Logged so the death event is
        visible in ops logs rather than only surfacing as the next request's
        'Connection closed' error."""
        log.warning("browser: context closed — Camoufox process exited")

    async def start(self) -> None:
        """Start browser."""
        if self.is_running:
            return

        if self._redis_sync:
            await self._redis_sync.start()
        await self._launch_browser()
        if self._redis_sync and self._context:
            await self._redis_sync.set_context(self._context)

    async def stop(self) -> None:
        """Stop browser and cleanup."""
        if self._redis_sync:
            self._redis_sync.clear_context()

        if self._page:
            try:
                await self._page.close()
            except Exception:
                pass
            self._page = None

        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
            self._context = None

        if self._browser:
            try:
                await self._browser.close()
            except Exception:
                pass
            self._browser = None

        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

        if self._redis_sync:
            await self._redis_sync.stop()

        if self._fontconfig_directory:
            try:
                self._fontconfig_directory.cleanup()
            except OSError as error:
                log.warning(
                    "runtime fontconfig cleanup failed",
                    extra={"reason": "fontconfig_cleanup_failed"},
                    exc_info=error,
                )
            self._fontconfig_directory = None

        if self._captcha_solver_addon:
            try:
                self._captcha_solver_addon.cleanup()
            except OSError as error:
                log.warning(
                    "CAPTCHA solver runtime extension cleanup failed",
                    extra={"reason": "captcha_solver_cleanup_failed"},
                    exc_info=error,
                )
            self._captcha_solver_addon = None

        self._state = BrowserState()

    async def goto(self, url: str, wait_until: str = "networkidle") -> BrowserState:
        """Navigate to URL and update state."""
        if not self.is_running:
            await self.start()

        page = await self._get_page()
        timeout_ms = int(self.config.timeout * 1000)

        await page.goto(url, timeout=timeout_ms, wait_until=wait_until)
        await self._update_state()
        return self._state

    async def solve_captcha(
        self,
        task: Any,
        timeout: Any,
        poll_interval: Any,
    ) -> dict[str, Any]:
        """Submit and poll one API-backed CAPTCHA task off the event loop."""
        try:
            return await asyncio.to_thread(
                solve_captcha_task,
                self.config.captcha_solver,
                task,
                timeout,
                poll_interval,
            )
        except CaptchaSolverError as error:
            raise BrowserError(str(error)) from error

    async def screenshot(self, full_page: bool = False, quality: int = 80) -> str:
        """Take screenshot, return base64 string."""
        if not self._page:
            return ""

        try:
            data = await self._page.screenshot(
                type="jpeg",
                quality=quality,
                full_page=full_page,
            )
            b64 = base64.b64encode(data).decode()
            self._state.screenshot_b64 = b64
            return b64
        except Exception:
            return ""

    async def refresh(self) -> BrowserState:
        """Refresh current page."""
        if not self._page:
            return self._state

        await self._page.reload()
        await self._update_state()
        return self._state

    async def back(self) -> BrowserState:
        """Go back."""
        if not self._page:
            return self._state

        await self._page.go_back()
        await self._update_state()
        return self._state

    async def forward(self) -> BrowserState:
        """Go forward."""
        if not self._page:
            return self._state

        await self._page.go_forward()
        await self._update_state()
        return self._state

    async def click(self, selector: str) -> None:
        """Click element."""
        if not self._page:
            return

        await self._page.click(selector)
        await self._update_state()

    async def fill(self, selector: str, value: str) -> None:
        """Fill input field."""
        if not self._page:
            return

        await self._page.fill(selector, value)

    async def type(self, selector: str, text: str, delay: float = 0.05) -> None:
        """Type text with delay between keystrokes."""
        if not self._page:
            return

        await self._page.type(selector, text, delay=int(delay * 1000))

    async def wait_for(self, selector: str, state: str = "visible") -> None:
        """Wait for element."""
        if not self._page:
            return

        timeout_ms = int(self.config.timeout * 1000)
        await self._page.wait_for_selector(selector, state=state, timeout=timeout_ms)

    async def evaluate(self, expression: str) -> Any:
        """Evaluate JavaScript."""
        if not self._page:
            return None

        return await self._page.evaluate(expression)

    async def get_interactive_elements(self, visible_only: bool = True) -> list[dict]:
        """Get all interactive elements on the page.

        Returns list of element dicts with keys:
            i: index
            tag: HTML tag name
            id: element ID or None
            text: visible text content (truncated to 60 chars)
            selector: CSS selector or XPath
            x, y: center coordinates
            w, h: dimensions
            visible: whether in viewport
        """
        if not self._page:
            return []

        js_path = os.path.join(_SCRIPT_DIR, "get_elements.js")
        with open(js_path) as f:
            js_code = f.read()

        return await self._page.evaluate(js_code, visible_only)

    async def _launch_browser(self) -> None:
        """Launch Camoufox with proper C++ level fingerprint injection."""
        from camoufox.addons import DefaultAddons
        from camoufox.fingerprints import Screen
        from camoufox.pkgman import installed_verstr
        from camoufox.utils import launch_options
        from playwright.async_api import async_playwright

        # Get window size from XVFB_RESOLUTION
        width, height = _get_default_viewport()

        # A persisted identity keeps every value it already has. Without one,
        # Camoufox generates a full Linux identity during launch_options and
        # the result is persisted below.
        config = _load_persisted_config()
        is_new_identity = not config
        if is_new_identity:
            config = {}
        else:
            _update_config_screen(config, width, height)
            _align_firefox_version(config, installed_verstr().split(".", 1)[0])
            _drop_stock_default_overrides(config)
            _prepare_linux_font_families(config)
            _drop_unknown_webgl_identity(config)

        # Use system locale or default to en-US
        locale = os.environ.get("LANG", "en_US.UTF-8").split(".")[0].replace("_", "-")
        if locale == "C" or not locale:
            locale = "en-US"

        # Get timezone from TZ env var (set via docker -e TZ=Europe/Bucharest)
        timezone_id = os.environ.get("TZ")

        self._playwright = await async_playwright().start()
        try:
            self._captcha_solver_addon = await asyncio.to_thread(
                prepare_captcha_solver_addon,
                self.config.captcha_solver,
            )
            addons = (
                [str(self._captcha_solver_addon.path)]
                if self._captcha_solver_addon
                else None
            )
            # Build launch options with proper fingerprint injection
            # This generates env vars with CAMOU_CONFIG_* for C++ level spoofing
            # Permissive screen constraints keep generation working for small
            # Xvfb resolutions; the real display size is applied afterwards.
            # Values already in config take precedence via merge_into.
            screen = Screen(
                min_width=1024,
                max_width=1920,
                min_height=768,
                max_height=1080,
            )
            opts = launch_options(
                config=config,
                screen=screen,
                os=_FINGERPRINT_OS,
                headless=False,
                locale=locale,
                humanize=True,  # Human-like mouse movement
                addons=addons,
                # Allows MAIN_WORLD_PREFIX scripts; nothing runs in the page's
                # world unless a call asks for it.
                main_world_eval=True,
                firefox_user_prefs=dict(_FIREFOX_PREFS),
                i_know_what_im_doing=True,  # We're using our persisted config
                # uBlock Origin ships via distribution/policies.json
                # (scripts/install_extensions.py). Camoufox's own default-addon
                # download leaves an empty addons/UBO cache dir behind on a failed
                # fetch and never re-validates it, so every later launch raises
                # InvalidAddonPath and crash-loops the browser. Exclude it here so
                # that cache path can never poison startup.
                exclude_addons=[DefaultAddons.UBO],
            )
            # launch_options fills every key missing from config from a fresh
            # random fingerprint, so the released window geometry and stock
            # defaults are removed again after it.
            _update_config_screen(config, width, height)
            _drop_stock_default_overrides(config)
            if is_new_identity:
                _prepare_linux_font_families(config)
            _refresh_camoufox_environment(config, opts)
            self._configure_runtime_fontconfig(opts)
            _save_config(config)

            # Once per process: a relaunch after a crash must not wait for it.
            if not self._ublock_lists_checked:
                self._ublock_lists_checked = True
                await asyncio.to_thread(
                    refresh_ublock_lists,
                    Path(opts["executable_path"]).parent,
                    Path(DEFAULT_USER_DATA_DIR),
                    os.environ.get("PROXY_URL", ""),
                )

            # Add persistent context settings
            opts["user_data_dir"] = DEFAULT_USER_DATA_DIR

            # Handle viewport
            use_viewport = os.environ.get("USE_VIEWPORT", "").lower() == "true"
            if use_viewport:
                opts["viewport"] = {"width": width, "height": height}
            else:
                opts["no_viewport"] = True

            # Set timezone if explicitly configured
            if timezone_id and timezone_id != "UTC":
                opts["timezone_id"] = timezone_id

            # Proxy support
            proxy_url = os.environ.get("PROXY_URL", "")
            if proxy_url:
                p = _urlparse(proxy_url)
                proxy: dict[str, str] = {
                    "server": f"{p.scheme}://{p.hostname}:{p.port}"
                }
                if p.username:
                    proxy["username"] = p.username
                if p.password:
                    proxy["password"] = p.password
                opts["proxy"] = proxy

            # Accept file downloads
            opts["accept_downloads"] = True
            if (
                self.config.virtual_media_dynamic
                or self.config.virtual_camera_file
                or self.config.virtual_microphone_file
            ):
                # Added to launch_options' prefs, which carry identity
                # settings (scrollbars, locale, WebGL) that must not be lost.
                opts["firefox_user_prefs"].update(_VIRTUAL_MEDIA_FIREFOX_PREFS)

            self._context = await self._playwright.firefox.launch_persistent_context(
                **opts
            )
            self._browser = self._context
            await self._configure_virtual_media()
            await self._warm_up_canvas_contexts()
            self._context.on("page", self._on_new_page_color_scheme)
            if self._color_scheme is not None:
                for open_page in self._context.pages:
                    await self.apply_color_scheme(open_page)

            # Crash diagnostics — Playwright fires these events when the
            # browser / page processes die. Without them the only signal is
            # the next request returning "Connection closed while reading
            # from the driver", which leaves the operator guessing whether
            # it was OOM / segfault / external SIGKILL / etc.
            try:
                self._context.on("close", self._on_context_close)
                self._context.on(
                    "page",
                    lambda p: p.on("crash", lambda: self._on_page_crash(p)),
                )
                for existing_page in self._context.pages:
                    existing_page.on(
                        "crash", lambda p=existing_page: self._on_page_crash(p)
                    )
            except Exception as e:
                log.warning("browser: failed to wire crash diagnostics: %s", e)

            # Resize window to fill Xvfb screen using xdotool
            await asyncio.sleep(1)  # Wait for window to appear
            result = subprocess.run(
                ["xdotool", "search", "--onlyvisible", "--name", "Camoufox"],
                capture_output=True,
                text=True,
            )
            for wid in result.stdout.strip().split("\n"):
                if not wid:
                    continue
                subprocess.run(["xdotool", "windowmove", wid, "0", "0"])
                _fit_window_to_screen(wid, width, height)

            # Grant Firefox content widget initial keyboard focus.
            # Under Openbox, a freshly mapped Firefox window gives X focus to
            # the chrome (URL bar) by default, so OS-level keys from PyAutoGUI
            # don't reach the page until something focuses content. A single
            # click into the content area transfers Firefox's internal focus
            # to the content widget, and that focus persists across goto,
            # new_tab, switch_tab. Click well below the chrome toolbar
            # (~80px) on a coordinate that has no clickable element on a
            # fresh about:blank or first page.
            subprocess.run(["xdotool", "mousemove", "5", "200"])
            subprocess.run(["xdotool", "click", "1"])
        except Exception as e:
            await self.stop()
            raise BrowserError(f"Failed to launch browser: {e}") from e

    async def _warm_up_canvas_contexts(self) -> None:
        """Initialize main and worker canvas font fallback before readiness."""
        if not self._context:
            raise BrowserError("browser context is unavailable for canvas warmup")
        pages = self._context.pages
        page = pages[0] if pages else await self._context.new_page()
        try:
            await page.evaluate(_CANVAS_CONTEXT_WARMUP_SCRIPT)
        except Exception as error:
            raise BrowserError("canvas context warmup failed") from error

    def _configure_runtime_fontconfig(self, options: dict[str, Any]) -> None:
        """Point fontconfig at Camoufox's bundled Linux fonts and aliases."""
        executable_path = options.get("executable_path")
        if not isinstance(executable_path, str) or not executable_path:
            raise BrowserError("Camoufox launch options have no executable path")

        browser_root = Path(executable_path).parent
        fonts_directory = browser_root / "fonts"
        if not fonts_directory.is_dir():
            raise BrowserError("Camoufox bundled fonts directory is missing")
        missing_directories = [
            directory
            for directory in _LINUX_SYSTEM_FONT_DIRECTORIES
            if not directory.is_dir()
        ]
        if missing_directories:
            raise BrowserError("required Linux system font directory is missing")

        source_path = next(
            (
                browser_root / relative_path
                for relative_path in _CAMOUFOX_FONTCONFIG_RELATIVE_PATHS
                if (browser_root / relative_path).is_file()
            ),
            None,
        )
        if source_path is None:
            raise BrowserError("Camoufox Linux fonts.conf is missing")

        try:
            source = source_path.read_text(encoding="utf-8")
        except OSError as error:
            raise BrowserError("Camoufox Linux fonts.conf could not be read") from error
        if _CAMOUFOX_FONTCONFIG_DIRECTORY_MARKER not in source:
            raise BrowserError("Camoufox Linux fonts.conf has an unsupported layout")

        environment = options.setdefault("env", {})
        if not isinstance(environment, dict):
            raise BrowserError("Camoufox launch environment is invalid")
        if self._fontconfig_directory:
            self._fontconfig_directory.cleanup()
        self._fontconfig_directory = tempfile.TemporaryDirectory(
            prefix="stealthy-fontconfig-"
        )
        runtime_path = Path(self._fontconfig_directory.name) / "fonts.conf"
        font_directories = (fonts_directory, *_LINUX_SYSTEM_FONT_DIRECTORIES)
        directory_entries = "\n".join(
            f"<dir>{_xml_escape(str(directory.resolve()))}</dir>"
            for directory in font_directories
        )
        alias_entries = "\n".join(
            (
                '<match target="pattern">'
                '<test name="family" compare="eq">'
                f"<string>{_xml_escape(source_family)}</string>"
                "</test>"
                '<edit name="family" mode="assign" binding="strong">'
                f"<string>{_xml_escape(target_family)}</string>"
                "</edit>"
                "</match>"
            )
            for source_family, target_family in _LINUX_CANVAS_FONT_ALIASES.items()
        )
        runtime_source = source.replace(
            _CAMOUFOX_FONTCONFIG_DIRECTORY_MARKER,
            f"{directory_entries}\n{alias_entries}",
            1,
        )
        try:
            runtime_path.write_text(runtime_source, encoding="utf-8")
        except OSError as error:
            raise BrowserError("runtime fontconfig could not be written") from error

        environment.pop("FONTCONFIG_PATH", None)
        environment["FONTCONFIG_FILE"] = str(runtime_path)

    async def _configure_virtual_media(self) -> None:
        """Install file-backed getUserMedia streams before page navigation."""
        if not self._context:
            return
        if (
            not self.config.virtual_media_dynamic
            and not self._virtual_media_sources[_VIRTUAL_MEDIA_CAMERA]
            and not self._virtual_media_sources[_VIRTUAL_MEDIA_MICROPHONE]
        ):
            return

        async def fulfill_virtual_media(route: Any) -> None:
            request_path = _urlparse(route.request.url).path
            if request_path == "/state":
                await route.fulfill(
                    body=json.dumps(self.virtual_media_state()),
                    content_type="application/json",
                    headers={
                        "Access-Control-Allow-Origin": "*",
                        "Cache-Control": "no-store",
                    },
                )
                return

            kind = _VIRTUAL_MEDIA_ROUTE_KINDS.get(request_path)
            source = self._virtual_media_sources.get(kind) if kind else None
            if source is None:
                await route.abort()
                return
            try:
                media_dir = _virtual_media_directory()
                source_name = source.relative_to(media_dir).as_posix()
                source = _resolve_virtual_media_source(source_name, media_dir)
            except (BrowserError, ValueError):
                await route.abort()
                return
            content_type = mimetypes.guess_type(source.name)[0]
            await route.fulfill(
                path=str(source),
                content_type=content_type or "application/octet-stream",
                headers={"Access-Control-Allow-Origin": "*"},
            )

        await self._context.route(f"{VIRTUAL_MEDIA_ORIGIN}/**", fulfill_virtual_media)
        init_config = {
            "cameraUrl": (
                VIRTUAL_CAMERA_URL
                if (
                    self.config.virtual_media_dynamic
                    or self._virtual_media_sources[_VIRTUAL_MEDIA_CAMERA]
                )
                else None
            ),
            "microphoneUrl": (
                VIRTUAL_MICROPHONE_URL
                if (
                    self.config.virtual_media_dynamic
                    or self._virtual_media_sources[_VIRTUAL_MEDIA_MICROPHONE]
                )
                else None
            ),
            "dynamic": self.config.virtual_media_dynamic,
            "stateUrl": VIRTUAL_MEDIA_STATE_URL,
            "initialState": self.virtual_media_state(),
            "changeEvent": _VIRTUAL_MEDIA_CHANGE_EVENT,
        }
        # The override must replace getUserMedia where the page calls it, so
        # it runs in the page's world, not Camoufox's isolated one.
        await self._context.add_init_script(
            script=(
                f"{MAIN_WORLD_PREFIX}"
                f"({_VIRTUAL_MEDIA_INIT_SCRIPT})({json.dumps(init_config)});"
            ),
        )
        log.info("virtual media configured", extra=self.virtual_media_state())

    async def _get_page(self) -> Any:
        """Get or create page. Auto-relaunches browser if it died."""
        # Health check first — if Camoufox crashed, restart before doing
        # anything else so the caller gets a real working page rather than
        # a Playwright handle pointing at a dead process.
        if not await self.ensure_healthy():
            raise BrowserError("browser is dead and could not be relaunched")

        if self._page:
            try:
                if not self._page.is_closed():
                    return self._page
            except Exception:
                pass
            self._page = None

        # Reuse existing page from context if available
        pages = self._context.pages
        if pages:
            self._page = pages[0]
            return self._page

        self._page = await self._context.new_page()
        return self._page

    def focus_tab_window(self, index: int) -> None:
        """Raise + focus the X window for the page at `index`.

        Two problems this solves, both stemming from Playwright's Firefox
        backend opening each new_page() as a SEPARATE OS window (not a tab in
        a shared window), and page.bring_to_front() being a no-op on Firefox:

        1. VISUAL — switching the active page otherwise leaves the display
           (screenshots / recordings / VNC) showing whatever window was last
           raised. `xdotool windowactivate` raises the correct window.
        2. KEYBOARD — after raising a window, its Firefox content widget does
           NOT hold X keyboard focus (same Openbox chrome-focus quirk the
           launch routine works around). Without a focus gesture, OS-level
           input (send_key / system_type / system_click) lands nowhere on
           the switched-to tab. The focus does NOT survive navigation or
           switching away, so it must be re-established on the live page
           every switch — a one-time gesture at tab creation is not enough.

        Camoufox windows get incrementing X window IDs in creation order,
        matching context.pages order. Sort visible Camoufox window IDs
        ascending and index-match to the page index.

        The focus gesture is a plain LEFT-click at screen (5, 200). A click
        into the content viewport transfers X keyboard focus to the content
        widget. The problem is that (5, 200) — after the chrome offset — lands
        on top-left page content, which is exactly where site logos / nav
        links live; a plain click there would fire the DOM `click` (Firefox
        dispatches click to the nearest common ancestor of mousedown/mouseup
        regardless of a small pixel move, so a "drag" doesn't help) and
        navigate the tab. To make the click harmless the CALLER first injects
        a full-viewport transparent max-z-index overlay so the click lands on
        the overlay (an inert div) instead of any link/button, then removes it
        immediately — focus transfers, nothing is activated. See
        _FOCUS_CLICK_OVERLAY_* and the tab handlers in main.py.

        Rejected alternatives: a bare left-click activates whatever is at
        (5, 200); a left "drag" (moved mouseup) still fires the click on the
        common-ancestor element; a right-click renders the native context menu
        (no pref / userChrome.css suppresses it under Camoufox) and a
        right-drag both renders the menu and fails to focus; a scroll gesture
        doesn't transfer X keyboard focus at all; keyboard-only (Tab / F6) has
        no focus anchor on a freshly-raised window.

        Best-effort: logs a warning and returns on any failure rather than
        breaking the tab operation.
        """
        try:
            result = subprocess.run(
                ["xdotool", "search", "--onlyvisible", "--class", "Camoufox"],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError) as e:
            log.warning(
                "focus_tab_window: xdotool search failed", extra={"error": str(e)}
            )
            return

        wids = sorted(int(w) for w in result.stdout.split() if w.strip().isdigit())
        if index < 0 or index >= len(wids):
            log.warning(
                "focus_tab_window: index out of range for window list",
                extra={"index": index, "window_count": len(wids)},
            )
            return

        wid = str(wids[index])
        try:
            subprocess.run(
                ["xdotool", "windowactivate", "--sync", wid],
                capture_output=True,
                timeout=5,
            )
            # Move + size the raised window to fill the screen. Only the
            # initial (launch) window gets positioned to 0,0 and sized to the
            # full display at startup; windows opened later by new_tab come up
            # slightly smaller (e.g. 1918x1055 vs a 1920x1080 screen), so a
            # raised new-tab would leave a strip of the previous window visible
            # at the bottom edge — which screen recording (fixed x11grab
            # region) would capture. Filling the window makes the recording
            # follow the active tab pixel-for-pixel.
            geo = subprocess.run(
                ["xdotool", "getdisplaygeometry"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            dims = geo.stdout.split()
            if len(dims) == 2:
                subprocess.run(["xdotool", "windowmove", wid, "0", "0"], timeout=5)
                subprocess.run(
                    ["xdotool", "windowsize", wid, dims[0], dims[1]], timeout=5
                )
            # Plain left-click to transfer keyboard focus to the content
            # widget. The caller has injected a full-viewport transparent
            # overlay so this click lands on an inert div, not any link/button
            # underneath — focus transfers without activating page content.
            subprocess.run(["xdotool", "mousemove", "5", "200"], timeout=5)
            subprocess.run(["xdotool", "click", "1"], timeout=5)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning(
                "focus_tab_window: activate/focus failed",
                extra={"index": index, "error": str(e)},
            )

    def list_windows(self) -> list[dict[str, int]]:
        """Return visible Camoufox X windows in page creation order."""
        try:
            result = subprocess.run(
                ["xdotool", "search", "--onlyvisible", "--class", "Camoufox"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise BrowserError("failed to list browser windows") from error
        windows: list[dict[str, int]] = []
        for index, window_id in enumerate(
            sorted(int(item) for item in result.stdout.split() if item.isdigit())
        ):
            geometry = _window_geometry(str(window_id))
            windows.append({"index": index, "window_id": window_id, **geometry})
        return windows

    def move_resize_window(
        self,
        index: int,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> dict[str, int]:
        """Move and resize one visible Camoufox X window."""
        windows = self.list_windows()
        if index < 0 or index >= len(windows):
            raise BrowserError("window index out of range")
        if width < 100 or height < 100:
            raise BrowserError("window width and height must be at least 100")
        window_id = str(windows[index]["window_id"])
        try:
            subprocess.run(
                ["xdotool", "windowmove", window_id, str(x), str(y)],
                check=True,
                capture_output=True,
                timeout=5,
            )
            subprocess.run(
                ["xdotool", "windowsize", window_id, str(width), str(height)],
                check=True,
                capture_output=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise BrowserError("failed to move or resize browser window") from error
        return {
            "index": index,
            "window_id": int(window_id),
            **_window_geometry(window_id),
        }

    async def _update_state(self) -> None:
        """Update state from current page."""
        if not self._page:
            return

        try:
            self._state.url = self._page.url
            self._state.title = await self._page.title()
            self._state.content = await self._page.inner_text("body")
        except Exception:
            pass

    # --- Redis-backed state sync methods ---

    async def set_cookie_synced(self, cookie: dict[str, Any]) -> None:
        """Set a cookie with Redis sync if enabled."""
        if self._redis_sync and self._context:
            await self._redis_sync.set_cookie(cookie, self._context)
        elif self._context:
            await self._context.add_cookies([cookie])

    async def get_cookies_synced(self, urls: list[str] | None = None) -> list[dict]:
        """Get cookies with Redis sync if enabled."""
        if self._redis_sync and self._context:
            return await self._redis_sync.get_cookies(self._context, urls)
        elif self._context:
            return await self._context.cookies(urls)
        return []

    async def delete_cookies_synced(self) -> None:
        """Delete all cookies with Redis sync if enabled."""
        if self._redis_sync and self._context:
            await self._redis_sync.delete_cookies(self._context)
        elif self._context:
            await self._context.clear_cookies()

    async def __aenter__(self) -> "Browser":
        """Async context manager entry."""
        await self.start()
        return self

    async def __aexit__(self, *_: Any) -> None:
        """Async context manager exit."""
        await self.stop()
