"""MCP tools for browser automation.

Exposes browser actions as MCP tools so AI agents can drive the browser
over the Model Context Protocol. auto-linux-desk serves them at /mcp on the
HTTP port; register() replaces the base tools with these.

When NUM_REPLICAS > 1 (cluster mode), the server exposes only run_script so
all steps execute on the same browser instance behind the load balancer.
"""

from __future__ import annotations

import json
import os
from collections.abc import Awaitable, Callable
from typing import Any

from autolinuxdesk.logger import get_logger
from fastmcp.tools import ToolResult
from fastmcp.utilities.types import Image
from mcp.types import TextContent

log = get_logger(__name__)

_num_replicas = int(os.environ.get("NUM_REPLICAS", "1"))
_cluster_mode = _num_replicas > 1

_INSTRUCTIONS_SINGLE = (
    "Stealth browser automation in Docker. Camoufox (custom Firefox) with "
    "zero Chrome DevTools Protocol exposure and real OS-level mouse/keyboard "
    "input via PyAutoGUI with human timing. No browser is undetectable: detection "
    "results depend on the site, network exit, timezone, browser build and date. "
    "READING PAGE CONTENT: always use get_text() or get_html() first. They are fast and "
    "token-efficient. Only take a screenshot() when you cannot understand the page content "
    "from text alone (e.g. visual layout, images, canvas). "
    "SCREENSHOTS: always pass whLargest=512 unless you need fine detail. "
    "Full-resolution screenshots waste tokens and provide no extra information for most tasks. "
    "INPUT: default to the OS-level actions. They send trusted X11 events with human "
    "timing and leave no DOM injection trail, which is the point of this browser. "
    "Use click(), fill() and other DOM input only when the user asked for it or when "
    "speed matters more than stealth. "
    "CLICKING: use system_click() with a selector, element_id, or the x, y, w, h from "
    "get_interactive_elements. "
    "TEXT INPUT: people paste far more than they type. Enter text with paste_text(), "
    "which puts the text on the clipboard, clicks the field when given a selector or "
    "coordinates, and presses ctrl+a, backspace and ctrl+v with human timing. "
    "Use system_type() only for a few characters: a word, a short search, a small "
    "edit, or a field that blocks pasting. "
    "VISIBLE PAUSES: use human_pause() only when the task naturally needs reading, "
    "review, or composition time. Do not put it between every action or use it as sleep. "
    "Use run_script to execute multi-step workflows atomically."
)

_INSTRUCTIONS_CLUSTER = (
    "Stealth browser automation cluster. Multiple browser replicas behind a load balancer. "
    "IMPORTANT: only run_script is available. All steps execute atomically on ONE browser "
    "instance. This guarantees state consistency (navigation, cookies, page content) across "
    "steps. Build your workflow as a list of steps in a single run_script call. "
    "See the run_script tool documentation for all available actions and their parameters."
)

MCP_SERVER_NAME = "stealthy-auto-browse"


class _ToolCollector:
    """Collect the tool functions below, in order, for register()."""

    def __init__(self) -> None:
        self.tools: list[Callable[..., Any]] = []

    def tool(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        self.tools.append(fn)
        return fn


mcp = _ToolCollector()

# registry.call: dispatches under the base request lock and drops None params.
_caller: Callable[..., Awaitable[dict]] | None = None


def register(registry: Any) -> None:
    """Replace the base MCP tools and instructions with the browser ones."""
    global _caller
    _caller = registry.call
    for name in list(registry.mcp_tools):
        registry.remove_mcp_tool(name)
    for fn in mcp.tools:
        registry.register_mcp_tool(fn)
    registry.set_mcp_identity(
        MCP_SERVER_NAME,
        _INSTRUCTIONS_CLUSTER if _cluster_mode else _INSTRUCTIONS_SINGLE,
    )
    if _cluster_mode:
        registry.set_mcp_mode("script_only")


async def _call(action: str, **params: Any) -> dict:
    """Run an action through the base dispatcher under the request lock."""
    if _caller is None:
        return {"success": False, "error": "Browser not ready"}
    return await _caller(action, **params)


def _text_result(result: dict) -> str:
    """Convert dispatch_action result to text for MCP response."""
    r = {k: v for k, v in result.items() if k != "_binary"}
    return json.dumps(r, default=str)


# =========================================================================
# run_script: always registered (the ONLY tool in cluster mode)
# =========================================================================


@mcp.tool
async def run_script(
    steps: list[dict],
    name: str = "mcp_script",
    on_error: str = "stop",
) -> str:
    """Run multiple browser actions as a single atomic script.

    All steps execute sequentially on the SAME browser instance under a single
    request lock. This is the only safe way to do multi-step workflows in a
    load-balanced cluster.

    Each step is a dict with "action" and its parameters. Add "output_id" to
    any action step to collect its result in the response outputs dict. Steps
    can also use control nodes: {"if": {"condition": ..., "then": [...]}}
    selects a branch; {"repeat": {"count": 1, "steps": [...]}} repeats a
    bounded body; and {"while": {"condition": ..., "max_iterations": 1,
    "steps": [...]}} runs only within its explicit bound. Conditions support
    element, text, URL-glob, JavaScript-boolean, and prior-output checks.

    steps example: [{"action": "goto", "url": "https://example.com",
    "wait_until": "networkidle"}, {"action": "get_text", "output_id":
    "page_text"}, {"action": "save_screenshot", "output_id": "shot",
    "whLargest": 512}]

    on_error: "stop" (default) halts on first failure, "continue" keeps going.

    The top-level "success" is true whenever the script was valid and ran,
    even if a step failed. Check data.success and data.step_results[].error.

    AVAILABLE ACTIONS AND PARAMETERS:

    ELEMENT TARGETS:
        Element actions accept exactly one of selector, element_id, or role.
        Role targets may include name. Selector and role targets may include
        frames, an ordered iframe selector chain. CSS selectors pierce open
        shadow roots. create_element_reference returns a reusable element_id;
        release_element_reference disposes it.

    NAVIGATION:
        goto: Navigate to a URL.
            - url (str, required): Target URL.
            - wait_until (str): "domcontentloaded" (default), "load", "networkidle".
            - referer (str): Optional Referer header value.
            - timeout (float): Seconds per navigation attempt. Default 30.
            - retry_count (int): Timeout retries, 0-2. Default 1; 0 disables retries.
            - retry_delay (float): Base retry delay in seconds. Default 1; later
              retries double it. Total attempt and delay budget is 120 seconds.
        refresh: Reload current page.
            - wait_until (str): "domcontentloaded" (default), "load", "networkidle".
            - timeout (float): Seconds per navigation attempt. Default 30.
            - retry_count (int): Timeout retries, 0-2. Default 1; 0 disables retries.
            - retry_delay (float): Base retry delay in seconds. Default 1; later
              retries double it. Total attempt and delay budget is 120 seconds.

    PAGE CONTENT:
        get_text: Get visible text from current page (truncated to 10,000 chars).
            No parameters.
        get_html: Get full HTML source of the current page.
            No parameters.
        detect_challenge: Detect documented challenge widgets and conservative generic
            challenge cues in the current page. Read-only: never clicks, solves, or
            enters frames. Returns detected (bool) and status `absent`, `present`,
            or `unknown`, plus bounded vendor, confidence, location, and
            sanitised frame-path evidence.
            - scroll_into_view (bool): When true, scroll the first visible detected
              frame or widget into the viewport without clicking or focusing it.
        solve_captcha: Submit an Anti-Captcha API task and wait for its solution.
            Requires server-side CAPTCHA_SOLVER_PROVIDER=anticaptcha configuration.
            - task (dict, required): Anti-Captcha task object without clientKey.
            - timeout (float): Total wait in seconds, 5-600. Default 120.
            - poll_interval (float): Poll interval in seconds, 1-30. Default 5.
        get_page_info: Get current URL, title, ready state, viewport, document, and scroll data.
            No parameters.
        get_element: Get one element's tag, text, attributes, bounding box, and visibility.
            - selector, element_id, or role plus optional name and frames.
        get_elements: Get a bounded list of matching element summaries.
            - selector (str, required): CSS selector or XPath.
            - frames (list[str]): Optional ordered iframe selector chain.
            - limit (int): 1-100, default 20.
        get_accessibility_tree: Return an ARIA snapshot for the page or target.
        get_by_role: Return bounded summaries for an accessible role and name.
        get_computed_style: Get selected computed CSS properties for one element.
            - selector (str, required): CSS selector or XPath.
            - properties (list[str]): Up to 50 CSS property names. Defaults to display,
              visibility, color, and background-color.
        get_virtual_media_state: Report whether configured virtual camera and microphone
            sources are active for getUserMedia(), plus dynamic-source state.
            No parameters.
        set_virtual_media_source: In opt-in dynamic-media mode, select an existing
            contained file for future and already-acquired virtual tracks.
            - kind (str, required): "camera" or "microphone".
            - source (str, required): Safe relative file path below VIRTUAL_MEDIA_DIR.
        upload_virtual_media: In opt-in dynamic-media mode, store a bounded base64
            audio or video file under VIRTUAL_MEDIA_DIR and optionally activate it.
            - kind (str, required): "camera" or "microphone".
            - filename (str, required): Safe basename for the stored file.
            - content_base64 (str, required): Strict base64 media bytes.
            - activate (bool): Activate the uploaded source. Default false.
        get_interactive_elements: Find all interactive elements (buttons, links, inputs).
            - visible_only (bool): Only viewport-visible elements. Default true.
            Returns: list of elements with x, y (centre), w, h, text, selector,
              and element_id where one could be created. Pass x, y, w, h to
              system_click. selector is a best-effort guess, may need an
              xpath= prefix, and is not always unique; element_id is its
              first match, so it can belong to another element. When the
              selector is not unique, use x, y, w, h.
        eval: Execute JavaScript and return result.
            - expression (str, required): JS expression to evaluate.
            - world (str): "page" (default) runs in the page's own world and can
              read site globals; "isolated" sees only the DOM and page scripts
              cannot observe it.

    CLICKING (default to system_click; use click only when the user asked
    for DOM input or speed matters more than stealth):
        click: Click element by CSS selector or XPath. Fast, but a DOM event
            a page can tell apart from a real click.
            - selector, element_id, or role plus optional name and frames.
        hover, double_click, right_click, drag_and_drop: DOM pointer actions
            using the shared target format. Drag accepts source and target.
        system_click: Move like a human to viewport coordinates, then click with a
            human press and hold. The window position is re-measured first, so
            calibrate is not needed.
            - x (int, required): Viewport X coordinate of the target centre.
            - y (int, required): Viewport Y coordinate of the target centre.
            - w (int): Target width (from get_interactive_elements). The click
              lands at a human offset inside the target, never dead centre.
            - h (int): Target height.
            - duration (float): Scale the movement to this many seconds.
            - speed (float): Speed multiplier, 0.1-10 (2 = twice as fast).
            - curvature (float): Main stroke bend multiplier, 0-5 (0 = straight).
            - tremor (float): Hand tremor in px, 0-5 (default 0.35).
            - click_hold (float): Median button hold in seconds, 0.01-5.
            - click_delay (float): Median pause before pressing, 0-10 s.
        mouse_click: Click at the current pointer position, or move to viewport
            coordinates first when x and y are given.
            - x (int): Viewport X coordinate.
            - y (int): Viewport Y coordinate.
            - w (int), h (int), and the system_click tuning options.
        system_hover, system_double_click, system_right_click: Trusted pointer
            actions using the shared element target format.
        system_mouse_down, system_mouse_up: Trusted held-button controls.
        system_drag: Trusted source-to-target drag with humanized movement.

    TEXT INPUT:
        People paste far more than they type. Enter text with paste_text. Use
        system_type only for a few characters: a word, a short search, a small
        edit, or a field that blocks pasting.
        paste_text: Put text on the clipboard, click the field when a target is
            given, then press ctrl+a, backspace and ctrl+v with human timing.
            For GUI text fields; terminals bind those keys differently.
            - text (str, required): Up to 1 MiB.
            - selector / element_id / role / name / frames, or x and y with
              optional w and h: The field to click first.
            - replace (bool): Default true. False pastes at the caret.
        fill: Set input field value instantly (clears first, no keystrokes).
            DOM input: only when the user asked for it or speed matters more
            than stealth.
            - selector (str, required): CSS selector of input element.
            - value (str, required): Value to set.
        type: Type into element with per-key delay (generates keystroke events).
            - selector (str, required): CSS selector of input element.
            - text (str, required): Text to type.
            - delay (float): Delay between keys in seconds. Default 0.05.
        system_type: Type with real OS-level keystrokes and human timing (key
            holds, overlapping keys, Shift before capitals).
            - text (str, required): Text to type. Non-ASCII characters work.
            - interval (float): Median gap between key presses in seconds.
              Default: the session's typist speed.
            - typos (bool): Make and correct occasional typos. Default false.
              Refused on password, email, number, maxlength and similar
              fields (see typos_disabled_reason in the response). Fails if a
              page script leaves the field different from the text.
              Response: typed_len, typos, typos_disabled_reason.
            - typo_rate (float): Typos per letter, 0-0.2 (default 0.02).
            - key_hold (float): Median key hold in seconds, 0.01-2.
            - rollover (float): Chance of keeping a key overlap when the next
              key comes before the last is released, 0-1.
        send_key: Send keyboard key or combo.
            - key (str, required): Key name or combo, e.g. "enter", "ctrl+a",
              "ctrl+shift+t", "tab", "escape", "backspace".
            - key_hold (float): Median key hold in seconds, 0.01-2.
            - instant (bool): Press and release at once with no human
              timing. Faster, but easy for a page to spot. Default false.

    MOUSE:
        mouse_move: Move mouse to viewport coordinates (human-like movement).
            - x (int, required): Viewport X coordinate.
            - y (int, required): Viewport Y coordinate.
            - w (int), h (int): Target size; the pointer lands inside it.
            - duration (float): Scale the movement to this many seconds.
            - speed, curvature, tremor: as for system_click.
        scroll: Scroll using the mouse wheel, one notch at a time with human
            rhythm.
            - amount (int): Wheel notches, non-zero. Negative=down, positive=up.
              Default -3.
            - x (int): X coordinate to move to before scrolling.
            - y (int): Y coordinate to move to before scrolling.
            - notch_gap (float): Median seconds between notches, 0.015-5.
        scroll_to_bottom: Scroll to page bottom programmatically.
            - delay (float): Delay between scroll steps in seconds. Default 0.4.
        scroll_to_bottom_humanized: Scroll to bottom with mouse wheel gestures,
            reading pauses, idle pointer drift and occasional scroll-backs.
            - min_clicks (int): Min wheel notches per gesture, 1-50. Default 2.
            - max_clicks (int): Max wheel notches per gesture, 1-50. Default 6.
            - delay (float): Median reading pause between gestures. Default 0.5.
            - max_gestures (int): Stop after this many gestures, 1-10000.
              Default 500.
            - return_to_top (bool): Go back to the top with the Home key (wheel
              flicks when a text field has focus).
              Default true.
            - notch_gap (float): Median seconds between notches, 0.015-5.
            - scroll_back (float): Chance per gesture of scrolling back up a
              little, 0-1. Default 0.06.
            - drift (float): Chance per pause of drifting the pointer, 0-1.
              Default 0.4.
        human_pause: Wait during visible reading, review, or composition while
            leaving the pointer mostly still. Do not insert it between every
            action and do not use it as a generic replacement for sleep.
            - duration (float): Pause duration, 0.1-300 seconds. Default 1.
            - x (int), y (int): Optional centre of a safe parking region.
            - w (int), h (int): Safe region size, 4-10000 px. Default 80.
            - drift (bool): Allow sparse irregular pointer drift. Default true.
            - drift_interval (float): Median seconds between drift chances,
              1-120. Default 12.
            - drift_distance (float): Maximum drift distance, 0-500 px.
              Default 60.
            - speed, curvature, tremor: as for mouse_move.

    SCREENSHOTS:
        save_screenshot: Capture screenshot (prefer get_text/get_html instead).
            - type (str): "browser" (default) or "desktop".
            - selector, element_id, or role: Optional browser element target.
            - full_page (bool): Capture the full browser page.
            - width (int): Resize to width (keeps aspect ratio).
            - height (int): Resize to height (keeps aspect ratio).
            - whLargest (int): Resize largest dimension to this. Use 512 for LLMs.
            - path (str): Optional file path to save PNG to disk.

    WAIT CONDITIONS:
        wait_for_element: Wait for element to reach a state.
            - selector, element_id, or role plus optional name and frames.
            - state (str): "visible" (default), "hidden", "attached", "detached".
            - timeout (float): Max wait in seconds, above 0 and at most 300. Default 30.
        wait_for_text: Wait for text to appear on page.
            - text (str, required): Substring to wait for.
            - timeout (float): Max wait in seconds, above 0 and at most 300. Default 30.
        wait_for_url: Wait for URL to match pattern.
            - url (str, required): URL pattern to match.
            - timeout (float): Max wait in seconds, above 0 and at most 300. Default 30.
        wait_for_network_idle: Wait for no network activity.
            - timeout (float): Max wait in seconds, above 0 and at most 300. Default 30.
        wait_for_dom_change: Wait for added, removed, text, attribute,
            visible, hidden, or moved changes on a shared element target.
        sleep: Pause execution.
            - duration (float): Seconds to sleep. Default 1.

    TABS:
        list_tabs: List all open tabs with index, URL, and active status.
        new_tab: Open a new tab.
            - url (str): Optional URL to navigate to.
            - wait_until (str): Navigation wait condition.
            - timeout (float): Seconds per navigation attempt. Default 30.
            - retry_count (int): Timeout retries, 0-2. Default 1; 0 disables retries.
            - retry_delay (float): Base retry delay in seconds. Default 1; later
              retries double it. Total attempt and delay budget is 120 seconds.
        switch_tab: Switch to a tab by index.
            - index (int, required): Tab index.
        close_tab: Close a tab.
            - index (int): Tab index. Closes active tab if omitted.

    COOKIES:
        get_cookies: Get all cookies (or for specific URLs).
            - urls (list[str]): Optional list of URLs to filter by.
        set_cookie: Set a cookie.
            - name (str, required): Cookie name.
            - value (str, required): Cookie value.
            - domain (str): Cookie domain.
            - path (str): Cookie path.
            - expires (float): Expiry timestamp.
            - httpOnly (bool): HTTP-only flag.
            - secure (bool): Secure flag.
            - sameSite (str): "Strict", "Lax", or "None".
        delete_cookies: Delete all cookies.

    STORAGE:
        get_storage: Get localStorage or sessionStorage contents.
            - type (str): "local" (default) or "session".
        set_storage: Set a storage item.
            - type (str): "local" (default) or "session".
            - key (str, required): Item key.
            - value (str, required): Item value.
        clear_storage: Clear all storage items.
            - type (str): "local" (default) or "session".

    DIALOGS:
        handle_dialog: Configure how to handle the next browser dialog.
            - accept (bool): Accept (true, default) or dismiss (false).
            - text (str): Text to enter for prompt dialogs.
        get_last_dialog: Get info about the last dialog that appeared.

    CLIPBOARD:
        set_clipboard: Replace one X11 clipboard target. format accepts text,
            html, image/png, or files. PNG uses content_base64. Files uses a
            bounded list of absolute existing regular file paths.
        get_clipboard: Return text, HTML, base64 PNG, or file URI data for the
            requested format.

    FILE UPLOAD:
        upload_file: Upload a file to a file input element.
            - selector (str, required): CSS selector of file input.
            - file_path (str, required): Path to file on disk.

    DOWNLOADS:
        get_last_download: Get info about the last downloaded file.

    NETWORK LOGGING:
        enable_network_log: Start recording requests and responses, with
            optional bounded request and response body capture.
        disable_network_log: Stop recording.
        get_network_log: Get recorded network log entries.
        clear_network_log: Clear the network log.
        getclear_network_log: Get and clear in one call.
        set_network_rules: Install ordered future-request block, abort,
            continue, redirect, or fulfill rules.
        clear_network_rules: Remove all request rules.
        export_har: Return a bounded HAR 1.2 object and optionally save it.

    WINDOWS AND HANDOFF:
        list_windows, focus_window, move_resize_window: Inspect and control X11
            browser windows.
        wait_for_popup, close_window: Wait for or close browser pages/windows.
        begin_handoff: Refuse every action except a short read-only list
            (page text, HTML and info, tabs, screenshots, events) while noVNC
            remains usable.
        handoff_status: Return trusted pointer, keyboard, and wheel counts.
        end_handoff: End the handoff and resume automation.

    EVENTS:
        get_events: Read the bounded process-local browser event ring.
        wait_for_event: Wait for matching events without polling.

    PERMISSIONS AND LOCATION:
        set_permissions, clear_permissions: Manage allowlisted browser grants.
        set_geolocation: Set validated finite coordinates and accuracy.

    CONSOLE LOGGING:
        enable_console_log: Start recording console messages.
        disable_console_log: Stop recording.
        get_console_log: Get recorded console messages.
        clear_console_log: Clear the console log.
        getclear_console_log: Get and clear in one call.

    DISPLAY:
        calibrate: Return the browser window offset used for OS-level pointer
            coordinates. Optional: pointer actions re-measure it themselves.
        get_resolution: Get current display resolution.
        set_color_scheme: Make every open and future tab report a color scheme.
            - scheme (str, required): "dark", "light", "no-preference", or
              "default" to turn emulation off.
        enter_fullscreen: Enter browser fullscreen mode.
        exit_fullscreen: Exit browser fullscreen mode.

    RECORDING (ffmpeg x11grab captures Xvfb to /recordings/<slug>.mp4 with mouse cursor):
        start_recording: Begin a recording. Requires /recordings volume mount.
            One active recording per container; second start while active errors.
            - mode (str): "window" (default, full Camoufox window incl. chrome),
              "viewport" (crops chrome at the page position measured at start),
              "desktop" (entire Xvfb screen).
            - fps (int): 1-60, default 15.
            - show_cursor (bool): True (default) draws the OS-level mouse cursor
              in the recording. False omits it for pure page-pixel captures.
        stop_recording: Stop active recording and rename tmp file to <slug>.mp4.
            - slug (str, required): [a-zA-Z0-9][a-zA-Z0-9_-]{0,62}. Collisions
              auto-rename to <slug>-2, <slug>-3, etc.
        recording_status: Check whether a recording is active and its elapsed time.

    UTILITY:
        ping: Health check. Returns current URL.
    """
    return _text_result(
        await _call("run_script", steps=steps, name=name, on_error=on_error)
    )


# =========================================================================
# Individual tools: only registered in single-instance mode
# =========================================================================

if not _cluster_mode:

    @mcp.tool
    async def goto(
        url: str,
        wait_until: str = "domcontentloaded",
        referer: str | None = None,
        timeout: float | None = None,
        retry_count: int | None = None,
        retry_delay: float | None = None,
    ) -> str:
        """Navigate the browser to a URL.

        Args:
            url: The URL to navigate to.
            wait_until: When to consider navigation done.
                "domcontentloaded" (default), "load", or "networkidle".
            referer: Optional HTTP Referer header value.
            timeout: Seconds allowed per attempt. Omit for the app default of 30.
            retry_count: Timeout retries from 0 through 2. Omit for the app default of 1.
            retry_delay: Base seconds before a retry. Omit for the app default of 1.
        """
        return _text_result(
            await _call(
                "goto",
                url=url,
                wait_until=wait_until,
                referer=referer,
                timeout=timeout,
                retry_count=retry_count,
                retry_delay=retry_delay,
            )
        )

    @mcp.tool
    async def get_text() -> str:
        """Get all visible text content from the current page (truncated to 10,000 chars)."""
        return _text_result(await _call("get_text"))

    @mcp.tool
    async def get_html() -> str:
        """Get the full HTML source of the current page."""
        return _text_result(await _call("get_html"))

    @mcp.tool
    async def set_clipboard(text: str) -> str:
        """Replace the real X11 clipboard with UTF-8 text up to 1 MiB.

        To enter text into a field, use paste_text, which sets the clipboard
        and pastes with human timing in one call.
        """
        return _text_result(await _call("set_clipboard", text=text))

    @mcp.tool
    async def get_clipboard(format: str = "text") -> str:
        """Read text, HTML, PNG, or file URIs from the real X11 clipboard."""
        return _text_result(await _call("get_clipboard", format=format))

    @mcp.tool
    async def set_clipboard_data(
        format: str,
        text: str | None = None,
        content_base64: str | None = None,
        files: list[str] | None = None,
    ) -> str:
        """Set HTML, PNG, or file-list clipboard data.

        Use `text` for `html`, `content_base64` for `image/png`, and `files`
        for `files`. Use set_clipboard for ordinary UTF-8 text.
        """
        return _text_result(
            await _call(
                "set_clipboard",
                format=format,
                text=text,
                content_base64=content_base64,
                files=files,
            )
        )

    @mcp.tool
    async def get_events(
        after_id: int = 0,
        types: list[str] | None = None,
        limit: int = 100,
    ) -> str:
        """Read buffered browser events after an event ID."""
        return _text_result(
            await _call("get_events", after_id=after_id, types=types, limit=limit)
        )

    @mcp.tool
    async def wait_for_event(
        after_id: int = 0,
        types: list[str] | None = None,
        timeout: float = 30,
    ) -> str:
        """Wait for a matching browser event without polling."""
        return _text_result(
            await _call(
                "wait_for_event",
                after_id=after_id,
                types=types,
                timeout=timeout,
            )
        )

    @mcp.tool
    async def begin_handoff() -> str:
        """Pause automation while a person controls the browser in noVNC.

        Until end_handoff, every action is refused except a short read-only
        list: get_text, get_html, get_page_info, list_tabs, list_windows,
        save_screenshot (screenshot), get_events, wait_for_event,
        handoff_status, end_handoff, ping, sleep and a few desktop reads.
        detect_challenge, eval and the waits are refused too.
        """
        return _text_result(await _call("begin_handoff"))

    @mcp.tool
    async def handoff_status() -> str:
        """Return whether human handoff is active."""
        return _text_result(await _call("handoff_status"))

    @mcp.tool
    async def end_handoff() -> str:
        """Return control to automation after human handoff."""
        return _text_result(await _call("end_handoff"))

    @mcp.tool
    async def detect_challenge(scroll_into_view: bool = False) -> str:
        """Detect a challenge widget without clicking, solving, or entering its frame.

        Returns a best-effort `absent`, `present`, or `unknown` status. Known matches
        include vendor, confidence, locations, and sanitised frame origin/path evidence.
        An absent result is not proof a site will never show a custom or later challenge.

        Args:
            scroll_into_view: Scroll the first visible detected frame or widget into
                the viewport. This never clicks, focuses, solves, or submits it.
        """
        return _text_result(
            await _call("detect_challenge", scroll_into_view=scroll_into_view)
        )

    @mcp.tool
    async def solve_captcha(
        task: dict[str, Any],
        timeout: float = 120.0,
        poll_interval: float = 5.0,
    ) -> str:
        """Submit an Anti-Captcha task using the server-side configured API key.

        The task follows Anti-Captcha's task schema and must not contain clientKey.
        This tool never accepts or returns the configured API key.

        Args:
            task: Anti-Captcha task object without clientKey.
            timeout: Total wait in seconds, from 5 through 600.
            poll_interval: Poll interval in seconds, from 1 through 30.
        """
        return _text_result(
            await _call(
                "solve_captcha",
                task=task,
                timeout=timeout,
                poll_interval=poll_interval,
            )
        )

    @mcp.tool
    async def get_interactive_elements(visible_only: bool = True) -> str:
        """Find all interactive elements on the page (buttons, links, inputs, etc.).

        Returns each element's viewport coordinates (x, y), dimensions,
        text content, and CSS selector. Use the coordinates with system_click.

        Args:
            visible_only: Only return elements visible in the viewport.
        """
        return _text_result(
            await _call("get_interactive_elements", visible_only=visible_only)
        )

    @mcp.tool
    async def screenshot(
        screenshot_type: str = "browser",
        width: int | None = None,
        height: int | None = None,
        whLargest: int | None = None,
        selector: str | None = None,
        element_id: str | None = None,
        role: str | None = None,
        name: str | None = None,
        frames: list[str] | None = None,
        full_page: bool = False,
    ) -> ToolResult:
        """Take a screenshot of the browser viewport or full desktop.

        LAST RESORT. Prefer get_text() or get_html() instead. Screenshots cost
        many more tokens and only help when visual layout or images matter.
        When you do take a screenshot, always use whLargest=512 unless you
        specifically need fine detail. Full resolution is wasteful.

        Args:
            screenshot_type: "browser" for page viewport, "desktop" for full virtual screen.
            width: Resize to this width (keeps aspect ratio if height omitted).
            height: Resize to this height (keeps aspect ratio if width omitted).
            whLargest: Resize so the largest dimension is this many pixels. Use 512 by default.
            selector: Optional element selector. Returns only that element.
            element_id: Optional stable element reference instead of selector.
            role: Optional accessible role instead of selector.
            name: Optional accessible name used with role.
            frames: Ordered iframe selector chain for selector or role targeting.
            full_page: Capture the full page instead of the viewport.
        """
        result = await _call(
            "save_screenshot",
            type=screenshot_type,
            width=width,
            height=height,
            whLargest=whLargest,
            selector=selector,
            element_id=element_id,
            role=role,
            name=name,
            frames=frames,
            full_page=full_page,
        )
        binary = result.pop("_binary", None)
        if binary:
            img = Image(data=binary, format="png")
            return ToolResult(content=[img])
        return ToolResult(content=[TextContent(type="text", text=_text_result(result))])

    @mcp.tool
    async def system_click(
        x: int | None = None,
        y: int | None = None,
        selector: str | None = None,
        element_id: str | None = None,
        role: str | None = None,
        name: str | None = None,
        frames: list[str] | None = None,
        w: int | None = None,
        h: int | None = None,
        duration: float | None = None,
        speed: float | None = None,
        curvature: float | None = None,
        tremor: float | None = None,
        click_hold: float | None = None,
        click_delay: float | None = None,
    ) -> str:
        """Click at viewport coordinates using real OS-level mouse movement.

        The default way to click: a trusted OS-level click with human movement,
        which leaves no DOM injection trail. Use click() instead only when the
        user asked for DOM input or speed matters more than stealth. The window
        position is re-measured before every move, so it stays correct after
        fullscreen, new tabs and browser relaunches.

        Args:
            x: Viewport X coordinate of the target centre (from
                get_interactive_elements).
            y: Viewport Y coordinate of the target centre.
            selector: Element selector instead of coordinates.
            element_id: Stable element reference instead of coordinates.
            role: Accessible role instead of coordinates.
            name: Optional accessible name used with role.
            frames: Ordered iframe selector chain for selector or role targeting.
            w: Target width from get_interactive_elements. The click lands at a
                human offset inside the target instead of dead centre.
            h: Target height from get_interactive_elements.
            duration: Scale the movement to this many seconds (human timing
                from Fitts's law if omitted).
            speed: Movement speed multiplier (0.1-10, 2 = twice as fast).
            curvature: Main stroke bend multiplier (0-5, 0 = straight).
            tremor: Hand tremor amplitude in px (0-5, default 0.35).
            click_hold: Median seconds the button is held (0.01-5).
            click_delay: Median seconds between arriving and pressing (0-10).
        """
        return _text_result(
            await _call(
                "system_click",
                x=x,
                y=y,
                selector=selector,
                element_id=element_id,
                role=role,
                name=name,
                frames=frames,
                w=w,
                h=h,
                duration=duration,
                speed=speed,
                curvature=curvature,
                tremor=tremor,
                click_hold=click_hold,
                click_delay=click_delay,
            )
        )

    @mcp.tool
    async def system_type(
        text: str,
        interval: float | None = None,
        typos: bool = False,
        typo_rate: float | None = None,
        key_hold: float | None = None,
        rollover: float | None = None,
    ) -> str:
        """Type a few characters with real OS-level keystrokes.

        For short input only: a word, a short search, a small edit, or a
        field that blocks pasting. People rarely type anything longer; they
        paste it. Use paste_text for everything else.

        Holds and releases keys with human timing: rhythm that depends on
        the key pair, overlapping keys for fast typists, and Shift pressed
        before capitals. Also types characters outside the US layout.
        You must focus an input field first (e.g. with system_click).

        Args:
            text: The text to type.
            interval: Median gap between key presses in seconds. Defaults to
                the session's typist speed.
            typos: Make and correct occasional typos. Refused on password,
                email, number, maxlength and similar fields (see
                typos_disabled_reason). Fails if a page script leaves the
                field different from the text.
            typo_rate: Typos per letter (0-0.2, default 0.02 when typos is on).
            key_hold: Median seconds each key is held (0.01-2).
            rollover: Chance of keeping a key overlap when the next key comes
                before the last is released (0-1).
        """
        return _text_result(
            await _call(
                "system_type",
                text=text,
                interval=interval,
                typos=typos or bool(typo_rate),
                typo_rate=typo_rate,
                key_hold=key_hold,
                rollover=rollover,
            )
        )

    @mcp.tool
    async def paste_text(
        text: str,
        selector: str | None = None,
        element_id: str | None = None,
        role: str | None = None,
        name: str | None = None,
        frames: list[str] | None = None,
        x: int | None = None,
        y: int | None = None,
        w: int | None = None,
        h: int | None = None,
        replace: bool = True,
    ) -> str:
        """Enter text the way people do: paste it, with human key timing.

        The default way to put text into a field. Puts the text on the real
        X11 clipboard, clicks the field when a target or coordinates are
        given, then presses ctrl+a, backspace and ctrl+v with human timing and
        irregular pauses between them. Use system_type only for a few
        characters.

        Args:
            text: The text to enter, up to 1 MiB.
            selector: Field selector to click first.
            element_id: Stable element reference to click first.
            role: Accessible role of the field to click first.
            name: Optional accessible name used with role.
            frames: Ordered iframe selector chain for selector or role targeting.
            x: Viewport X of the field to click first, instead of a target.
            y: Viewport Y of the field to click first.
            w: Field width; the click lands at a human offset inside it.
            h: Field height.
            replace: Select all and clear before pasting (default true).
                False pastes at the caret.
        """
        return _text_result(
            await _call(
                "paste_text",
                text=text,
                selector=selector,
                element_id=element_id,
                role=role,
                name=name,
                frames=frames,
                x=x,
                y=y,
                w=w,
                h=h,
                replace=replace,
            )
        )

    @mcp.tool
    async def send_key(
        key: str,
        key_hold: float | None = None,
        instant: bool = False,
    ) -> str:
        """Send a keyboard key or combo.

        Examples: "enter", "tab", "escape", "backspace", "ctrl+a", "ctrl+shift+t".

        Args:
            key: Key name or combo using PyAutoGUI key names.
            key_hold: Median seconds the key is held (0.01-2).
            instant: Press and release at once with no human timing. Faster,
                but easy for a page to spot.
        """
        return _text_result(
            await _call("send_key", key=key, key_hold=key_hold, instant=instant)
        )

    @mcp.tool
    async def mouse_move(
        x: int,
        y: int,
        w: int | None = None,
        h: int | None = None,
        duration: float | None = None,
        speed: float | None = None,
        curvature: float | None = None,
        tremor: float | None = None,
    ) -> str:
        """Move the mouse to viewport coordinates with human-like movement (no click).

        Use to hover over elements (trigger dropdowns, tooltips).

        Args:
            x: Viewport X coordinate.
            y: Viewport Y coordinate.
            w: Target width; the pointer lands inside the target.
            h: Target height.
            duration: Scale the movement to this many seconds.
            speed: Movement speed multiplier (0.1-10).
            curvature: Main stroke bend multiplier (0-5, 0 = straight).
            tremor: Hand tremor amplitude in px (0-5).
        """
        return _text_result(
            await _call(
                "mouse_move",
                x=x,
                y=y,
                w=w,
                h=h,
                duration=duration,
                speed=speed,
                curvature=curvature,
                tremor=tremor,
            )
        )

    @mcp.tool
    async def scroll(
        amount: int = -3,
        x: int | None = None,
        y: int | None = None,
        notch_gap: float | None = None,
    ) -> str:
        """Scroll using the mouse wheel.

        Args:
            amount: Wheel notches, non-zero. Negative = down, positive = up.
            x: Optional X coordinate to move mouse to before scrolling.
            y: Optional Y coordinate to move mouse to before scrolling.
            notch_gap: Median seconds between wheel notches (0.015-5).
                Default: human flick/controlled rhythm.
        """
        return _text_result(
            await _call("scroll", amount=amount, x=x, y=y, notch_gap=notch_gap)
        )

    @mcp.tool
    async def human_pause(
        duration: float = 1.0,
        x: int | None = None,
        y: int | None = None,
        w: int | None = None,
        h: int | None = None,
        drift: bool = True,
        drift_interval: float | None = None,
        drift_distance: float | None = None,
        speed: float | None = None,
        curvature: float | None = None,
        tremor: float | None = None,
    ) -> str:
        """Pause for visible reading, review, or composition.

        The pointer stays still most of the time. When drift is enabled, zero
        or a few irregular moves use the same human mouse profile as other OS
        input. Use this only when the visible task naturally needs thought or
        reading time. Do not call it between every action or instead of sleep.

        Args:
            duration: Pause duration in seconds, from 0.1 through 300.
            x: Optional viewport X centre of a safe parking region.
            y: Optional viewport Y centre of a safe parking region.
            w: Safe region width in pixels, from 4 through 10000.
            h: Safe region height in pixels, from 4 through 10000.
            drift: Allow sparse irregular pointer drift. Default true.
            drift_interval: Median seconds between drift chances, from 1
                through 120. Default 12.
            drift_distance: Maximum drift distance in pixels, from 0 through
                500. Default 60.
            speed: Movement speed multiplier, from 0.1 through 10.
            curvature: Main stroke bend multiplier, from 0 through 5.
            tremor: Hand tremor amplitude in pixels, from 0 through 5.
        """
        return _text_result(
            await _call(
                "human_pause",
                duration=duration,
                x=x,
                y=y,
                w=w,
                h=h,
                drift=drift,
                drift_interval=drift_interval,
                drift_distance=drift_distance,
                speed=speed,
                curvature=curvature,
                tremor=tremor,
            )
        )

    @mcp.tool
    async def click(
        selector: str | None = None,
        element_id: str | None = None,
        role: str | None = None,
        name: str | None = None,
        frames: list[str] | None = None,
    ) -> str:
        """Click an element by CSS selector or XPath with a DOM event (fast, not stealthy).

        Use system_click by default: it sends a trusted OS-level click a page
        cannot tell from a person's. Use this only when the user asked for DOM
        input or speed matters more than stealth.
        XPath example: "xpath=//button[@id='submit']".

        Args:
            selector: CSS selector or XPath (prefix with "xpath=").
        """
        return _text_result(
            await _call(
                "click",
                selector=selector,
                element_id=element_id,
                role=role,
                name=name,
                frames=frames,
            )
        )

    @mcp.tool
    async def fill(
        value: str,
        selector: str | None = None,
        element_id: str | None = None,
        role: str | None = None,
        name: str | None = None,
        frames: list[str] | None = None,
    ) -> str:
        """Set an input field's value instantly by CSS selector (fast, not stealthy).

        Clears existing content first. Does not generate individual keystrokes
        or a paste, so a page can tell it apart from a person. Use paste_text
        by default; use this only when the user asked for DOM input or speed
        matters more than stealth.

        Args:
            selector: CSS selector of the input element.
            value: The value to set.
        """
        return _text_result(
            await _call(
                "fill",
                value=value,
                selector=selector,
                element_id=element_id,
                role=role,
                name=name,
                frames=frames,
            )
        )

    @mcp.tool
    async def eval_js(expression: str, world: str = "page") -> str:
        """Execute JavaScript in the page and return the result.

        Examples: "document.title", "document.querySelectorAll('a').length".

        Args:
            expression: JavaScript expression to evaluate.
            world: "page" (default) runs in the page's own JavaScript world and
                can read page globals such as window.__NEXT_DATA__. "isolated"
                sees only the DOM; page scripts cannot observe or hook it.
        """
        return _text_result(await _call("eval", expression=expression, world=world))

    @mcp.tool
    async def wait_for_element(
        selector: str | None = None,
        state: str = "visible",
        timeout: float = 30,
        element_id: str | None = None,
        role: str | None = None,
        name: str | None = None,
        frames: list[str] | None = None,
    ) -> str:
        """Wait for an element to reach a state.

        Args:
            selector: CSS selector or XPath.
            state: "visible" (default), "hidden", "attached", or "detached".
            timeout: Max wait time in seconds.
        """
        return _text_result(
            await _call(
                "wait_for_element",
                selector=selector,
                element_id=element_id,
                role=role,
                name=name,
                frames=frames,
                state=state,
                timeout=timeout,
            )
        )

    @mcp.tool
    async def wait_for_text(text: str, timeout: float = 30) -> str:
        """Wait for specific text to appear anywhere on the page.

        Args:
            text: Substring to wait for.
            timeout: Max wait time in seconds.
        """
        return _text_result(await _call("wait_for_text", text=text, timeout=timeout))

    @mcp.tool
    async def browser_action(action: str, params: dict | None = None) -> str:
        """Execute any browser action not covered by the other tools.

        Useful for: cookies (get_cookies, set_cookie, delete_cookies),
        tabs (list_tabs, new_tab, switch_tab, close_tab),
        storage (get_storage, set_storage, clear_storage),
        dialogs (handle_dialog, get_last_dialog),
        downloads (get_last_download, upload_file),
        clipboard (set_clipboard, get_clipboard),
        virtual media (get_virtual_media_state, set_virtual_media_source,
        upload_virtual_media),
        challenge detection (detect_challenge),
        DOM targets and references (get_accessibility_tree, get_by_role,
        create_element_reference, release_element_reference, wait_for_dom_change),
        pointer control (hover, double_click, right_click, drag_and_drop,
        system_hover, system_double_click, system_right_click,
        system_mouse_down, system_mouse_up, system_drag),
        windows and handoff (list_windows, focus_window, move_resize_window,
        wait_for_popup, close_window, begin_handoff, handoff_status, end_handoff),
        permissions (set_permissions, clear_permissions, set_geolocation),
        network logging and interception (enable_network_log, get_network_log,
        set_network_rules, clear_network_rules, export_har),
        browser events (get_events, wait_for_event),
        console logging (enable_console_log, get_console_log, etc.),
        display (calibrate, get_resolution, set_color_scheme, enter_fullscreen,
        exit_fullscreen),
        recording (start_recording, stop_recording, recording_status),
        scrolling and visible pauses (scroll_to_bottom,
        scroll_to_bottom_humanized, human_pause),
        navigation (refresh), wait (wait_for_url, wait_for_network_idle),
        utility (ping, sleep).

        Args:
            action: The action name (e.g. "get_cookies", "set_cookie").
            params: Optional dict of action parameters.
        """
        p = params or {}
        return _text_result(await _call(action, **p))
