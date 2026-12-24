# Changelog

All notable changes to this project are documented in this file.

## [3.9.9] 2026-12-24

### Changed

- Each container start now downloads the current uBlock Origin filter lists before it opens the browser, so blocking stays up to date without a new image. Saved profiles get them too. The downloads go through `PROXY_URL` when it is set and take at most 20 seconds. A list that cannot be downloaded stays at the copy already installed, and the browser starts either way. uBlock Origin's settings and your own filters in a saved profile are kept.
- The browser now accepts unsigned extensions, because refreshing the lists removes Mozilla's signature from uBlock Origin. Only install extensions you trust.
- Updated the default extensions: uBlock Origin 1.77.4, LocalCDN 2.6.87 and ClearURLs 1.28.0.
- Updated the optional CAPTCHA solver extensions: CapSolver 1.17.2, CapMonster Cloud 1.4.6, noCaptchaAI 1.5.0, YesCaptcha 0.4.11 and 2Captcha 3.7.6.

### Fixed

- Most fresh browsers used up to 3.3 GB of memory shortly after starting, enough to be killed under a 2 or 3 GB limit. uBlock Origin was updating its filter lists while the browser ran, and one of them had grown to 30 MB. Its own updates are now off, because the lists are refreshed before the start. In 8 fresh starts, the whole container peaked at 1.1 GB each time.

## [3.9.8] 2026-12-24

### Fixed

- Browsers sharing cookies through `REDIS_URL` could overwrite each other's cookies forever, even when idle, using most of a CPU core each and writing to disk nonstop. Firefox keeps a separate copy of an embedded site's cookie for each site that embeds it, and the sync took a browser's own older copy for a new change. It now shares only a copy that was not there on the previous check. Upgrade all replicas together, because an older one can keep republishing its copy.

## [3.9.7] 2026-12-19

### Fixed

- A scroll, typed text or pause that was cancelled, for example because its client disconnected, kept driving the display in a background thread after the request lock was released. The next action then raced it and the browser hung with no error. The base image is now auto-linux-desk 0.5.2, which stops that thread and waits for it before the lock is released.

## [3.9.6] 2026-12-08

### Fixed

- An HTTP action whose client disconnected kept running and held the request lock, so every later action on the browser waited behind it with no error. The base image is now auto-linux-desk 0.5.1, which cancels the action when its client disconnects and runs the next request.
- `wait_for_element`, `wait_for_text`, `wait_for_url` and `wait_for_network_idle` accepted any `timeout`. One sent in milliseconds (`15000` meaning 15 seconds) became a wait of over four hours that held the request lock, so every other action on the browser hung with no error. Like `wait_for_dom_change`, they now take seconds above 0 and at most 300 and refuse anything else at once with `timeout must be between 0 and 300`. `wait_for_dom_change` reports a timeout that is not a number with the same message.

## [3.9.5] 2026-11-27

### Changed

- The published skill now covers only using a browser that is already running: the HTTP API, the MCP server and the actions for pages, input and screenshots. Install steps, container commands and operator setup are out of the skill and stay in the [documentation](https://psyb0t.github.io/docker-stealthy-auto-browse/) and the README. `references/setup.md` is removed.
- The ClawHub publish job no longer sets `pin_images` or `pin_source_urls`, so publishing no longer rewrites the skill's image reference or links to the release.

## [3.9.4] 2026-11-27

### Changed

- The published skill and its setup guide are safer to follow as written. They say where data goes, declare the commands, network access and files the skill uses, tell an agent to delete only the container and profile directory the task created and only when the user asked for the clean-up, and keep `run_command`, `launch_app` and passwordless sudo off unless the user asked for them. The setup guide no longer tells an agent to `shred` the profile or to read the token out of `.env.browser` with `grep`.
- When the skill is published to ClawHub on a release, a bare or `:latest` reference to `psyb0t/stealthy-auto-browse` becomes the exact release tag and digest, and links to files on `main` point at the release tag. The repository keeps its references.
- The image build and publish job runs only on pushes to the default branch. It also sets the Docker Hub repository to public and sets its short description from the GitHub description.

## [3.9.3] 2026-11-27

### Changed

- The MCP instructions, tool descriptions, docs and the published skill now tell agents to default to OS-level input: `system_click` to click and `paste_text` to enter text, with `system_type` for a few characters. `click`, `fill` and other DOM input are for when the caller asked for them or speed matters more than stealth. They used to say the opposite, with `click` as the preferred method and `system_click` as a last resort. No action or parameter changed.

## [3.9.2] 2026-11-24

### Changed

- The README links the video walkthrough, which starts the container, watches it in noVNC, drives it over HTTP with real OS-level input, and runs the bundled examples: <https://www.youtube.com/watch?v=EtlkxOHKnc8>.
- The documentation site is built with Docusaurus instead of Jekyll and has full-text search. Page URLs and heading anchors are unchanged.
- The docs now match the code in places where they were wrong. During a human handoff only a short list of read actions runs, so `detect_challenge`, `eval` and the waits are refused too. `run_script` reports top-level `success: true` even when a step failed, so check `data.success`. In cluster mode, `QUEUE_TIMEOUT` only bounds the queue wait, and HAProxy cuts off a request after 10 minutes with no response data, so a `run_script` that runs longer than that is cut off. `XVFB_DEPTH=32` does not start. `VIRTUAL_MEDIA_UPLOAD_MAX_BYTES` takes plain bytes. With `REDIS_URL` set, `delete_cookies` clears the cookies of every replica. Switching tabs moves the pointer and clicks with no human timing and briefly adds an element to the page. See [HTTP API reference](https://psyb0t.github.io/docker-stealthy-auto-browse/api/).

## [3.9.1] 2026-11-22

### Changed

- The proxy docs show pr0xteus on another machine reached over its Tailscale name, with no host network, and say that a lease lasts 15 minutes and `PROXY_URL` is read once at start, so each run needs a new container with a new lease. A new lease is also the way past a site that refuses after a few signups from one IP. See [configuration](https://psyb0t.github.io/docker-stealthy-auto-browse/configuration/#environment-variables).

### Fixed

- The example page loader `loaders/00_example.yaml` failed on the current example.com, which no longer has an `h1`: its first `eval` threw and `goto` returned `success: false`. It now adds the heading and paragraph when the page has none, so the banner, heading and text appear again. See [page loaders](https://psyb0t.github.io/docker-stealthy-auto-browse/page-loaders/).

## [3.9.0] 2026-11-20

The image now builds on auto-linux-desk 0.5.0 instead of 0.2.3.

### Added

- **`DESK_DARK_MODE=true` turns the browser and the desktop dark.** The browser's toolbar, xterm, window title bars and the background go dark, and every tab starts in the dark color scheme, as `set_color_scheme` with `dark` does, so sites that follow the system theme open dark from the first page. `set_color_scheme` still changes the tabs at runtime. Off by default; a malformed value stops startup. See [configuration](https://psyb0t.github.io/docker-stealthy-auto-browse/configuration/#environment-variables).
- `desktop_accessibility_tree`, `desktop_accessibility_find` and `desktop_accessibility_action` read and act on desktop app controls over AT-SPI2, from the base image. See the base image's [accessibility tree](https://psyb0t.github.io/docker-auto-linux-desk/accessibility/).
- `KEYBINDINGS_FILE` replaces the window manager's key map at startup, and `DESK_SUDO_ENABLED=true` gives the browser user passwordless sudo, both off unless set.

### Changed

- **Window manager shortcuts moved from the Super key to `ctrl+alt`.** The old `win+` shortcuts (`win+left` and `win+right` tiling, `win+return` for a terminal, `win+f`, `win+h`, `win+c`, `win+d` and the `win+shift` moves) are gone, because the Super key leaked into VNC viewers and opened their start menus. Tiling is now `ctrl+alt+left` and `ctrl+alt+right`, with quarters, focusing the browser (`ctrl+alt+b`), the terminal (`ctrl+alt+t`) or a window by number (`ctrl+alt+1` to `ctrl+alt+9`), and window states on `ctrl+alt` too. `desktop_keybindings` lists the current map. See [configuration](https://psyb0t.github.io/docker-stealthy-auto-browse/configuration/#window-manager).
- `AGENTS.md`, the guide for coding agents working on this repository, is now part of the repository, with `CLAUDE.md` and `.claude` linking to `AGENTS.md` and `.agents`.

## [3.8.0] 2026-11-18

### Changed

- The license is now the GNU Affero General Public License v3.0 only (AGPL-3.0-only) instead of the WTFPL. Releases up to 3.7.0 keep the WTFPL. Anyone who runs a modified version as a network service must offer its source to its users. The bundled browser and extensions keep their own licenses, and the OpenClaw plugin stays MIT.

## [3.7.0] 2026-11-18

The image is now built on [auto-linux-desk](https://github.com/psyb0t/docker-auto-linux-desk), which provides the desktop, VNC, the HTTP and MCP server, script mode, recording, the clipboard and the humanized input. The browser is a plugin of that server. Action names, parameters and responses, MCP tools and their schemas, HTTP routes, ports, environment variables, the `browser` user at UID 1000, `/home/browser`, `/userdata` persistence and script-mode output are unchanged; a snapshot of the old and new images differs only in the additions listed here.

### Added

- `paste_text` action and MCP tool: enters text the way people do. It puts the text on the clipboard, clicks the field with the real mouse when given an element target or coordinates, then presses `ctrl+a`, `backspace` and `ctrl+v` with human timing and irregular pauses between the keys. `replace: false` pastes at the caret.
- The desktop actions from auto-linux-desk work over HTTP and in scripts: `desktop_list_windows`, `desktop_focus_window`, `desktop_move_resize_window`, `desktop_set_window_state`, `desktop_close_window`, `desktop_keybindings`, `desktop_screenshot`, `list_actions`, `list_launched` and `kill_launched`. Openbox now has keyboard shortcuts for a terminal, half-screen tiling and window states.
- `run_command` and `launch_app` exist but are refused unless `DESK_EXEC_ENABLED=true`, because they run any command or program in the container. Deployments without `AUTH_TOKEN` do not gain shell access on upgrade.
- `GET /state` also reports the screen resolution, whether a handoff is active, the input surface and the loaded plugins.
- `get_resolution`, `list_actions`, `desktop_screenshot`, `desktop_list_windows`, `desktop_keybindings` and `list_launched` also run during a human handoff.

### Changed

- The MCP instructions, the agent skill, the README and the API and script-mode docs tell agents to enter text with `paste_text` and keep `system_type` for a few characters: a word, a short search, a small edit, or a field that blocks pasting. The `system_type`, `set_clipboard` and `run_script` tool descriptions say the same.
- The API reference links to the auto-linux-desk documentation for the humanized input model and options, events, recording, the clipboard and the script format, and keeps what is specific to the browser: viewport coordinates, element targets, typo safety in page fields and page conditions.
- `sleep` rejects a `duration` below 0 or above 3600 seconds, and the screenshot endpoints reject a size outside 1 to 20000 pixels with HTTP 400 instead of failing with 500. `GET /screenshot/browser` answers 400 rather than 503 in the rare case that no page can be opened.
- The noVNC viewer keeps redrawing the pointer when viewers send no input; x11vnc previously stopped updating it after about 30 idle seconds.

## [3.6.0] 2026-11-17

### Added

- Publish dark-themed documentation with searchable navigation, setup and security guidance, agent integration, development, and troubleshooting references.
- Automatically synchronize website-created cookies, changes, expiry, and deletions across Redis-connected browsers.
- Add a Buy Me a Coffee funding link and a README Sponsor section linked from the contents.

### Changed

- Use `stealthy-auto-browse` as the README title.
- Load the visitor analytics script on every documentation page.
- Run lint, tests and the security scan on pushes to every branch. Images still build only from `main` and tags.

### Fixed

- Correct cluster request examples, viewer authentication guidance, profile persistence claims, and detection guarantees in the documentation.
- Keep `system_double_click` presses inside the browser's double-click time. A long first hold plus the gap between clicks could register as two single clicks.

## [3.5.1] 2026-11-08

### Fixed

- Read and write persisted browser properties as UTF-8 regardless of the default text encoding.

## [3.5.0] 2026-11-06

### Added

- Add shared selector, role, iframe, open-shadow, and stable element-reference targeting across DOM and trusted OS-level actions.
- Add accessibility snapshots and role lookup, DOM change waits, trusted double-click, right-click, held-button and drag actions, popup and X window controls, and guarded noVNC human handoff with trusted activity counts.
- Add bounded browser events through actions and authenticated SSE, request interception rules, opt-in request and response body capture, HAR 1.2 export, permissions, geolocation, element and full-page PNG capture, and HTML, PNG, and file-list clipboard formats.

### Changed

- Keep existing selector-only, text clipboard, viewport screenshot, tab, logging, HTTP, MCP, YAML, `run_script`, and cluster script behavior compatible. New behavior is opt-in.
- Configure Openbox with one desktop so wheel input over an uncovered screen edge cannot switch away from the browser.

## [3.4.0] 2026-11-06

### Added

- Add `human_pause` to the HTTP API, MCP, `run_script`, and YAML script mode. It models a visible reading, review, or composition pause with a mostly still pointer and optional sparse, bounded human-shaped drift. It does not run in the background or replace ordinary `sleep`.

### Changed

- Agent guidance now prefers the real clipboard followed by `Ctrl+V` for substantial text. `system_type` remains available for short edits, paste-hostile fields, and tests that need per-keystroke behavior.

## [3.3.1] 2026-11-04

### Changed

- Release tag pipelines now wait for the matching successful `main` pipeline and promote its tested multi-architecture image by digest instead of rebuilding it. GitHub, ClawHub, and MCP publication start only after image promotion succeeds.

### Fixed

- The README now keeps setup and feature summaries at the project entry point and links to the detailed guides under `docs/`. Its Docker Hub overview copy stays within Docker Hub's 25,000-character limit, so metadata synchronization no longer fails after a successful image push.

## [3.3.0] 2026-11-04

### Added

- Add opt-in CAPTCHA solver providers. NopeCHA, CapSolver, CapMonster Cloud, NoCaptchaAI, YesCaptcha, and 2Captcha use pinned, checksum-verified official Firefox extensions. Anti-Captcha uses a `solve_captcha` HTTP, MCP, and script action because its official extension is Chrome-only. All providers accept a direct API key or mounted key file, and NopeCHA also supports keyless mode. Existing installations remain unchanged until a provider is configured.

## [3.2.0] 2026-10-22

### Added

- The HTTP API, MCP server, `run_script`, and YAML script mode now expose `set_clipboard` and `get_clipboard` for the real X11 text clipboard shared with Camoufox and noVNC. Clipboard text is UTF-8, limited to 1 MiB, and redacted from request logs.
- The noVNC framebuffer now shows the actual automated pointer position by default. Set `VNC_SHOW_CURSOR=false` to hide it. Invalid values stop startup with an error.

## [3.1.5] 2026-10-17

### Changed

- Documentation only. The agent skill runs `psyb0t/stealthy-auto-browse:latest` instead of a pinned digest, and the cluster setup downloads the compose file from `main` instead of an old release tag.

## [3.1.4] 2026-10-14

### Fixed

- Since 3.1.0 the browser started with none of its four default extensions (uBlock Origin, LocalCDN, ClearURLs, Consent-O-Matic). camoufox 0.5 moved the browser into a versioned folder under its cache, named by `active_version` in `config.json`, and Firefox reads only the `distribution/policies.json` beside its own binary. The image build still wrote the extension policy to the cache root, which Firefox never reads. The build now writes it into the folder the browser runs from, and fails if that folder has no `camoufox-bin`, so a future layout change breaks the build instead of shipping a browser without extensions.

## [3.1.3] 2026-10-12

3.1.0, 3.1.1, and 3.1.2 failed CI and were never published to Docker Hub, ClawHub, or the MCP registry. 3.1.3 is the first published release with their changes below.

### Fixed

- The image build failed on CI runners. `camoufox fetch` lists browser releases through the unauthenticated GitHub API, which rate-limits shared runners, so the browser was never installed. The build now downloads the pinned browser archive by its release URL, checks it against the pinned sha256, and lays it out the way camoufox expects, with no API call.

## [3.1.2] 2026-10-12

3.1.0 and 3.1.1 failed CI and were never published to Docker Hub, ClawHub, or the MCP registry. 3.1.2 is the first published release with the 3.1.0 and 3.1.1 changes below.

### Fixed

- The arm64 image failed to build. camoufox 0.5.8 depends on `indexed-zstd`, which has no arm64 wheel, and the image had no compiler. The build now installs a compiler and the zstd headers for that one step and removes them in the same layer.
- A humanized click could occasionally land within 1 px of the target's centre, which some detectors flag. The aim kept a 1 px offset before the pointer snapped to a whole pixel, and the occasional slip while the button is held could move it back toward the centre. The aim now keeps at least 1.5 px, and the slip always moves away from the centre.

## [3.1.1] 2026-10-12

### Fixed

- The container exited at startup when a file inside `/userdata`, `/loaders`, or `/recordings` belonged to a different user than the browser, for example a saved profile copied in as root. The entrypoint only checked the directory's own owner, so the browser could not rewrite its saved identity. It now fixes ownership whenever any entry inside belongs to someone else.

## [3.1.0] 2026-10-11

### Changed

- Upgrade the browser from Camoufox 152.0.4-beta.28 (Firefox 152) to 156.0.1-beta.36 (Firefox 156), the `camoufox` package from 0.4.11 to 0.5.8, and Playwright from 1.53.0 to 1.62.0. The three are pinned together, and the build checks the browser archive against a pinned sha256.
- New identities are generated by Camoufox's fpgen model instead of BrowserForge. Camoufox now draws the font list, speech voices, media devices, GPU, and screen so they fit together, and reports stock Firefox values for Do Not Track, Global Privacy Control, `Accept-Encoding`, and history length.
- Identities saved in `/userdata` by older images keep working. On the first start the saved User-Agent moves to Firefox 156, the four stock-default values above are dropped, missing voices, media devices, and audio seed are added, and a GPU without WebGL data is replaced. The rest of the identity is kept. The file is rewritten in place, so keep a copy of `/userdata` if you may roll back to a 3.0.x image.
- The page now sees the browser window's real size and position instead of fixed values. The window is sized to fit inside the display under the window manager's title bar; it used to extend 40 px below the screen, so OS-level input could not reach the bottom of the page. Firefox 156's taller toolbar also made the fixed values report a window taller than the screen. At the default 1920x1080 display the page area is now about 953 px tall instead of the claimed 1000. Coordinates from `get_interactive_elements` already match; hard-coded coordinates near the bottom edge may need adjusting.
- Playwright selectors and the image's own page reads (challenge detection, element scans, input checks) run in Camoufox's isolated JavaScript world, which page scripts cannot see or hook. `evaluate` calls no longer mark the page as user-activated.

### Added

- `eval` and the MCP `eval_js` tool take `world`: `page` (default, unchanged behavior) runs in the page's own JavaScript world and can read site globals; `isolated` sees only the DOM and is invisible to page scripts.

### Fixed

- Turning on virtual camera or microphone replaced the Firefox preferences Camoufox sets for the identity instead of adding to them.

### Documentation

- `AGENTS.md` is now part of the repository. It covers the project's ground rules, the pinned browser stack and how to upgrade it, the isolated JavaScript world, identity persistence, window fitting, the humanized input design, and how the test suites work.

## [3.0.3] 2026-10-11

### Added

- `make test-real` scores the humanized input on hosted behavior detectors: the DeviceAndBrowserInfo login test and the FCaptcha demo in checkbox and invisible modes. Each check runs the same task with humanized system input, Playwright DOM input, and raw PyAutoGUI from one container and IP. The humanized run must pass, and both robotic runs must fail or score worse. The default suite still makes no third-party requests.

### Changed

- Documentation only. The README gains a "Behavioral detection results" section and `docs/stealth.md` a "Behavioral checks" section, each comparing humanized, Playwright, and raw PyAutoGUI input on the hosted and offline behavior detectors. The README lists what the humanized input models as one bullet per input type. Both files no longer claim that page JavaScript cannot tell raw OS-level input from a person, and the stealth guide's agent section points to `.agents/skills/` and the README install commands instead of a `.skills/` directory that no longer exists.

## [3.0.2] 2026-10-10

### Changed

- Documentation only. The README's agent integrations section names [peen](https://github.com/psyb0t/peen) as an example of an agent that reads `.agents/skills/`.

## [3.0.1] 2026-10-10

### Fixed

- `system_click`, `mouse_click`, `mouse_move`, `scroll` with coordinates and `scroll_to_bottom_humanized` missed their target after the page moved on screen (entering or leaving fullscreen, opening a tab window, a browser relaunch) until the caller called `calibrate` again. They now re-measure the window position before every move, so `calibrate` is never required. If the position cannot be read, they keep the last measured one instead of falling back to (0, 0).
- `viewport` recordings reused the offset from the last `calibrate` and cropped off part of the page after fullscreen. They now measure the page position when the recording starts.
- The docs, skill and MCP tool descriptions no longer tell callers to run `calibrate` before `system_click` or after fullscreen changes, and the README no longer lists `system_click` reliability as a known issue.

## [3.0.0] 2026-10-10

### Breaking

- **The OS-level input actions validate their parameters and reject requests they used to accept.** `mouse_click` and `scroll` with only one of `x` and `y` now fail with `x and y must be given together` instead of ignoring the coordinate. `scroll` with an `amount` of 0 fails with `amount must be a non-zero integer`, and a fractional `amount` fails with `amount must be an integer` instead of being truncated. `mouse_move` and `system_click` without coordinates report `x is required` (or `y is required`) instead of `x,y required`. `scroll_to_bottom_humanized` requires `min_clicks` and `max_clicks` to be integers from 1 to 50 with `min_clicks` not above `max_clicks`. Numeric strings are still accepted. To migrate, send both coordinates or neither, send whole non-zero wheel amounts, and match on the new error strings if you parse them.
- **Default OS-level input timing is slower and human-like.** `system_type` without `interval` types at a per-container typist speed (roughly 100-250 ms between keys) instead of a fixed 0.08 s, `send_key` holds each key about 100 ms, clicks hold the button about 100 ms, and `scroll` spaces wheel notches out. Pass `interval`, `key_hold`, `click_hold`, `notch_gap` or `send_key`'s `instant: true` to get faster input back.
- **`scroll_to_bottom_humanized` stops after at most 500 gestures by default** (`max_gestures`, 1-10000) and returns to the top with the Home key instead of a script jump. It used to loop until the page stopped moving with no cap.

### Changed

- Rebuild the OS-level input actions (`system_click`, `mouse_click`, `mouse_move`, `system_type`, `send_key`, `scroll`, `scroll_to_bottom_humanized`) on models fitted to human motor data. The Playwright `click`, `type` and `fill` actions and the JS `scroll_to_bottom` are unchanged.
- Mouse moves are overlapping sigma-lognormal strokes with Fitts's-law timing, an early speed peak, overshoot and correction on about a third of moves, and hand tremor, posted at a 125 Hz mouse rate. They replace the straight eased line with per-step noise.
- Clicks pause before the press, hold the button about 100 ms instead of 0 ms, occasionally slip 1-2 px while pressed, and land at a scattered point inside the target instead of near its exact centre. Pass the target's `w` and `h` from `get_interactive_elements`.
- `system_type` holds every key, overlaps keys for fast typists, never overlaps a key with itself, varies the rhythm by key pair and word position, and presses Shift with the opposite hand before capitals. Characters outside the US layout are typed instead of silently dropped. Without `interval`, typing speed comes from a per-container typist profile instead of a fixed 0.08 s.
- `scroll` sends one wheel notch at a time with a flick or controlled rhythm instead of all notches at once. `scroll_to_bottom_humanized` adds reading pauses, pointer drift and occasional scroll-backs, and returns to the top with the Home key (or wheel flicks when a text field has focus) instead of a script jump. It stops after two gestures in a row move nothing, and after at most 500 gestures by default.
- `send_key` holds keys and releases combos in reverse order. Pass `instant: true` for the previous press with no hold.
- OS-level input runs in a worker thread, so `/health`, screenshots and MCP no longer stall while a long `system_type` or scroll plays.
- When the X server stalls in the middle of a gesture, the rest of the input shifts back instead of going out in a burst.

### Added

- Per-request tuning for the OS-level actions. Pointer actions take `speed`, `curvature`, `tremor`, `click_hold` and `click_delay`. `system_type` takes `key_hold`, `rollover`, `typos` and `typo_rate`. `send_key` takes `key_hold`, or `instant: true` to skip human timing. Wheel actions take `notch_gap`, and `scroll_to_bottom_humanized` also takes `max_gestures`, `return_to_top`, `scroll_back` and `drift`. Out-of-range values are rejected. The MCP tools expose the same options.
- Optional typos for `system_type` (`typos: true`). They are always corrected and only made in plain text fields. Password, email, maxlength and similar fields refuse them and the response gives a `typos_disabled_reason`.
- `mouse_move`, `mouse_click` and `system_click` return `landed_at`.
- Tests drive the browser against a probe page, check what the page observed against human data, and score the session with the open-source motion-attestation and Gaitcha bot detectors, fetched at pinned commits during the test run. A robotic control session must fail the same checks.

### Fixed

- `mouse_click` treated an `x` or `y` of 0 as missing.
- `mouse_click` with coordinates jumped straight to the point. It now moves there first.
- The MCP `run_script` reference called `mouse_click` coordinates screen coordinates. They are viewport coordinates.

## [2.7.1] 2026-10-08

### Fixed

- Update the `new_tab` navigation unit test for the color scheme step that
  `new_tab` now runs. The 2.7.0 pipeline failed on this test before it
  published the image, so 2.7.1 is the first published release with
  `set_color_scheme`.

## [2.7.0] 2026-10-08

### Added

- `set_color_scheme` action. It makes every open tab, and every tab opened
  later, report `dark`, `light`, or `no-preference` for
  `prefers-color-scheme`, so sites that follow the system theme switch to it
  for screenshots and recordings. `default` turns it off. It takes effect at
  once, survives a browser relaunch, and changes page content only, not the
  browser toolbar. Firefox has no `no-preference` media value, so pages see
  `light` for it. Available through the HTTP API, script mode, and the MCP
  `browser_action` tool.

## [2.6.12] 2026-09-23

### Fixed

- Recover after the last tab closes. Every action that needed a page used to
  fail with `No active page`, and `GET /screenshot/browser` returned 503, until
  the container restarted. The next action that needs a page, including
  `new_tab`, now relaunches the browser on the same profile and continues on
  the fresh tab. Cookies and storage survive the relaunch. Reported in issue
  #8.
- Serialize that recovery so screenshots and actions that arrive together
  trigger one relaunch instead of tearing each other down.
- `list_tabs` reports an empty tab list as `count: 0` and does not relaunch the
  browser.

## [2.6.11] 2026-09-13

### Fixed

- Keep page canvas and worker `OffscreenCanvas` font resolution consistent
  while exposing a Linux font set that agrees with the generated Linux browser
  profile.
- Allow ffmpeg up to 20 seconds to create its first recording output under CPU
  contention.
- Make page-content and proxy integration assertions safe under `pipefail`.

### Added

- Add an opt-in `make test-real` regression against liarjs.dev. The default
  suite remains local and deterministic.

## [2.6.10] 2026-09-13

### Fixed

- Resolve Camoufox's bundled Linux fonts through a valid absolute fontconfig
  file. Generic `sans-serif`, `serif`, and `monospace` families now map to their
  distinct bundled families instead of collapsing to one fallback metric.
- Persist the complete generated fingerprint after Camoufox fills its font,
  WebGL, and noise properties. WebGL now reuses one saved renderer cohort and
  removes mobile-only ASTC and ETC texture extensions from desktop profiles.
  This fixes the consistency failures reported in issue #9 without changing
  the HTTP, MCP, or script action contracts.
- Wait until ffmpeg creates the temporary MP4 before reporting that screen
  recording started. This prevents short recordings from failing on a busy host
  before ffmpeg has opened its output file.

## [2.6.9] 2026-09-01

### Fixed

- Exclude Camoufox's bundled uBlock Origin from browser launch. Camoufox
  downloads its own uBlock Origin the first time it starts and leaves an empty
  addon cache directory behind when that download fails or is interrupted, then
  never re-validates it. Every later launch aborts with `InvalidAddonPath:
  manifest.json is missing` and the container crash-loops. The image already
  installs uBlock Origin through the extension policy, so the bundled copy is
  redundant and is now excluded at launch, which removes the crash.

## [2.6.8] 2026-08-26

### Changed

- Update the pr0xteus proxy docs for pr0xteus v0.11.0. `POST /v1/proxies` no
  longer returns a top-level `url`; it now returns `proxies.socks5` and a new
  `proxies.http`. The docs use the HTTP forward-proxy, because Camoufox does not
  reliably support authenticated SOCKS5 and pr0xteus leases are credentialed.
  The example reaches pr0xteus's controller proxy over the host network,
  replacing the removed egress-network cell join, and moves the browser API to
  port 8090 so it does not collide with the proxy on 8080.

## [2.6.7] 2026-08-23

### Fixed

- Pin and checksum-verify the Camoufox browser archive used by the image. This
  keeps fresh builds on the compatible browser release instead of silently
  fetching a newer incompatible one.

## [2.6.6] 2026-08-23

### Fixed

- Make the ephemeral virtual-media test fixture writable by the browser user
  when the Docker-backed test runner uses a different UID.

## [2.6.5] 2026-08-23

### Fixed

- Print the tail of each failed test log in CI so a failure includes the
  assertion or runtime error that caused it.

## [2.6.4] 2026-08-23

### Fixed

- Include Docker Compose in the Docker-backed development image so the complete
  cluster suite can run in CI.
- Let that isolated test runner join its temporary cluster network, then detach
  during teardown. Test reports now name only tests that actually failed.

## [2.6.3] 2026-08-23

### Fixed

- Include the Docker CLI in the development image so the complete test suite
  can create its Docker fixtures from inside that image.

## [2.6.2] 2026-08-23

### Fixed

- Allow the ClawHub publish workflow to read the tagged source. This fixes the
  release pipeline after the code workflow permission tightening in 2.6.1.

## [2.6.1] 2026-08-23

### Added

- Docker-backed `make lint`, `make test`, `make test-unit`, and `make sec`
  commands. The complete test suite gets the Docker socket. Linting, focused
  tests, and security scanning do not.
- The pipeline now runs those code checks before badges, image publishing, and
  registry publishing. Security findings upload as SARIF to GitHub Security.

### Security

- Browser extension downloads now require HTTPS from Mozilla's extension host
  and verify a pinned SHA-256 digest before installation.

## [2.6.0] 2026-08-23

### Added

- `goto`, `refresh`, and `new_tab` now use explicit app-owned navigation
  controls. Each attempt defaults to a 30-second timeout, one timeout retry,
  and a one-second retry delay. Callers can set `timeout`, `retry_count`, and
  `retry_delay`, including `retry_count: 0` to disable retries. Values are
  bounded, and a request cannot reserve more than 120 seconds of navigation
  time.

## [2.5.2] 2026-08-14

Documented running the browser through a private pr0xteus WireGuard/SOCKS5
cell.

- `PROXY_URL` now explicitly documents HTTP and SOCKS5 URL support.
- Added a complete allocation-to-browser example that keeps the cell on
  pr0xteus's private Docker network, plus links from the README and agent setup
  reference.

## [2.5.1] 2026-08-01

CI plumbing only. No code in this repo changed. Both commits in this release
touch `.github/workflows/issue-pull.yml`.

The pipeline split (building and publishing in `pipeline.yml`, everything that
leaves the host beside it in `mirror-and-archive.yml`), the Codeberg mirror
alongside GitLab, and the archiving to the Wayback Machine, Software Heritage
and archive.org all shipped earlier. What this release adds:

- Issues opened on either mirror are copied back to GitHub every six hours, and
  closed here when the original closes.
- Only the scheduled run is jittered; a manually triggered one starts
  immediately.

Pull requests remain switched off on the mirrors. GitHub force-pushes to them,
so the next sync would destroy anything merged there. Issues and forking stay
enabled.

## [2.5.0] 2026-08-01

### Added

- **Challenge viewport handoff.** `detect_challenge` now accepts `scroll_into_view: true` through HTTP, MCP, script mode, and `run_script`. It brings the first rendered detected frame or widget into the viewport for VNC handoff without clicking, focusing, solving, submitting, or entering the challenge frame.

## [2.4.0] 2026-07-31

### Added

- **Read-only challenge detection.** `detect_challenge` reports bounded, privacy-minimised evidence for documented Turnstile, reCAPTCHA, hCaptcha, Friendly Captcha, ALTCHA, Arkose, AWS WAF, and GeeTest integrations, plus conservative visible generic cues. It is available through HTTP, script mode, `run_script`, and MCP; it never clicks, solves, enters frames, or exposes query strings, site keys, or response tokens.

### Security

- Arkose resource evidence now redacts key-bearing path segments before an API, script, or MCP response can return it.

## [2.3.0] 2026-07-30

### Added

- **Bounded script control flow.** Script mode and `run_script` now support nested `if` branches plus `repeat` and `while` loops. Conditions cover CSS element state, visible text, URL globs, boolean JavaScript results, and prior named outputs. Caps on loop iteration, total loop work, condition timeout, and nesting keep submitted scripts finite.

### Changed

- The HTTP API, MCP tool description, README, script-mode reference, and published agent skill now document script-control behavior and limits.

## [2.2.0] 2026-07-30

### Added

- **Runtime-switchable virtual media.** Set `VIRTUAL_MEDIA_DYNAMIC=true` to select an existing contained camera or microphone file with `set_virtual_media_source`, or upload bounded base64 media with `upload_virtual_media`. Both paths preserve camera and microphone track identities already acquired by a page, so authorized compatibility tests can change their input without re-requesting `getUserMedia()`.
- Dynamic uploads use generated collision-safe filenames, strict base64 decoding, a configurable `VIRTUAL_MEDIA_UPLOAD_MAX_BYTES` limit (50 MiB by default), and `ffprobe` stream validation before storage or activation. Source selection accepts only regular files contained in `VIRTUAL_MEDIA_DIR`; remote URLs, WebSocket feeds, arbitrary host paths, and other live ingress remain unsupported.
- `get_virtual_media_state` now reports dynamic-mode state, active source basenames, and the source revision without exposing source paths or uploaded bytes.

### Changed

- The HTTP API, MCP descriptions, README, configuration guide, and published agent skill now document runtime source switching, writable-volume requirements for uploads, authentication, and static-mode compatibility.

## [2.1.0] 2026-07-29

### Added

- **File-backed virtual media.** Configure a video and/or audio file inside a mounted `/media` directory and pages receive camera/microphone tracks from those files through `navigator.mediaDevices.getUserMedia()`. Startup validation, including symlink resolution, keeps paths inside the configured media directory. Requests for an unconfigured kind fail rather than falling back to a native device.
- **DOM inspection actions.** `get_page_info`, `get_element`, `get_elements`, and `get_computed_style` provide scraper-style page and CSS data without requiring custom JavaScript. `get_virtual_media_state` reports configured virtual source types.
- Browser fixture coverage now visibly starts both virtual media tracks, verifies rendered camera pixels and a non-silent encoded microphone stream, and covers each single-source configuration.

### Changed

- Cluster browser replicas now default to a 5GB memory limit with a configurable 512MB reservation. The previous 512MB hard limit OOM-killed Camoufox at the default display size.
- Cluster mode now starts five browser replicas by default, reducing the default fleet's potential memory allocation from 50GB to 25GB.
- `get_elements` now consistently defaults to 20 results across the HTTP API, MCP documentation, and test fixture.

### Fixed

- Browser recovery retries the one startup navigation race that can occur immediately after Camoufox relaunches.
- Default-user containers no longer recursively change ownership of the already-owned Camoufox home directory before startup.
- Multi-browser integration tests now isolate their resource-heavy runs and clean up their exact temporary containers on every exit path.

## [2.0.0] 2026-07-29

### Breaking

- **Removed query-string authentication.** When `AUTH_TOKEN` is configured, authenticated endpoints now reject requests containing `?auth_token=<token>` with HTTP 401. Send the token only in the `Authorization: Bearer <token>` header for both the HTTP API and MCP endpoint.

### Changed

- Token comparison now uses a constant-time comparison.
- Codex and OpenClaw plugin metadata now tracks the release version.

## [1.4.7] 2026-07-27

### Fixed

- **Codex install command was missing from the README.** The "Agent integrations" Codex subsection told readers to run `codex plugin marketplace add psyb0t/agents` and then stopped, never showing the actual install step. It now also shows `codex plugin add stealthy-auto-browse@psyb0t`. The surrounding prose now distinguishes the two invocation forms. Installed via the marketplace, the skill invokes as `$stealthy-auto-browse:stealthy-auto-browse`. Codex's automatic pickup of any repo's own `.agents/skills/` (no install needed) invokes as plain `$stealthy-auto-browse`.

## [1.4.6] 2026-07-27

### Added

- **Agent-integration manifests.** `.agents/.codex-plugin/plugin.json` and `.agents/.claude-plugin/plugin.json` make the existing skill and MCP-bridge plugin installable natively via `claude plugin install stealthy-auto-browse@psyb0t` and `codex plugin marketplace add psyb0t/agents`. A new README "Agent integrations" section documents install commands for Claude Code, Codex, and OpenClaw (including the `openclaw plugins install clawhub:@psyb0t/stealthy-auto-browse` MCP bridge). Metadata only, no code or behavior change.

## [1.4.5] 2026-07-27

### Added

- Added a GitHub Actions CI status badge to the README.

## [1.4.4] 2026-07-27

### Added

- Added self-hosted version and license badges plus a Docker Hub pulls badge; wired a badges job into pipeline.yml.

## [1.4.3] 2026-07-26

### Added

- Added `server.json` and published it to the official Model Context Protocol Registry (`registry.modelcontextprotocol.io`) as `io.github.psyb0t/stealthy-auto-browse`, pointing at the `psyb0t/stealthy-auto-browse` Docker image. An `io.modelcontextprotocol.server.name` LABEL on the image proves ownership; publishing runs on tag pushes via GitHub OIDC (secretless). Also added a `glama.json` maintainer claim.

## [1.4.2] 2026-07-26

### Added

- **Third-party license notices.** `THIRD_PARTY.md` + `LICENSES/` documenting the image-baked Camoufox browser (MPL-2.0) and the bundled browser extensions: uBlock Origin (GPL-3.0), LocalCDN (MPL-2.0), ClearURLs (LGPL-3.0), Consent-O-Matic (MIT). The project's own code stays WTFPL. Documentation only, no behavior change.

## [1.4.1] 2026-07-26

### Changed

- **Hardened the skill docs with explicit destructive-operation guardrails and auth/exfil warnings.** `SKILL.md` gained a "Security & safety" section (right after the intro) summarizing authorized-target scope, the power of the data-capture actions (`get_text`, `get_html`, `get_interactive_elements`, `eval`, screenshots), the dialog auto-accept default, and the `AUTH_TOKEN`-unset no-auth risk. The "Page Inspection" and "Dialogs" sections each gained an inline callout at the point where the behavior is documented. The "Dialogs" section now spells out that an agent should disable/scope auto-accept before driving stateful sites. Documentation only; no action, endpoint, or default behavior changed.

## [1.4.0] 2026-07-25

### Added

- **`@psyb0t/stealthy-auto-browse` code plugin** (`.agents/plugins/stealthy-auto-browse/`), a stdio↔HTTP MCP bridge (`mcp-remote`) to the container's `/mcp` endpoint, so an OpenClaw/MCP agent can drive the stealth browser as a tool. MIT-licensed. CI now publishes the plugin alongside the skill via the reusable `clawhub-publish.yml`.

### Changed

- Skill: minor accuracy fixes to `SKILL.md` / `references/setup.md`.

## [1.3.8] 2026-07-24

### Changed

- **Trimmed the published ClawHub skill to clear the security review.** ClawHub's scanner rated the skill "suspicious", the decisive concern being the bundled `scripts/websearch.py` Google/Bing/Brave scraper, flagged as expanding the skill "beyond owned or authorized QA targets" past its defensive-testing purpose. The fix excluded `scripts/` from the published skill via a new `.agents/skills/stealthy-auto-browse/.clawhubignore` (the script stays in the repo for local use, just isn't shipped as part of the ClawHub artifact), removed its section from `SKILL.md`, and made the auto-dialog-accept and URL-triggered-loader warnings prominent (both were flagged as under-emphasized user-control risks). The stealth-browser core was already accepted by the reviewer as expected for authorized/defensive testing, so no functionality changed.

## [1.3.7] 2026-07-24

### Changed

- **Pinned the base image `python:3.12-slim-bookworm` by digest** (`@sha256:d50fb7…`). Tags are mutable; a digest is content-addressed, so the build can't silently shift under a re-tagged base. This is the same supply-chain hygiene as the pinned `camoufox==0.4.11` / `playwright==1.53.0`. Re-resolve on a conscious base bump with `docker buildx imagetools inspect python:3.12-slim-bookworm --format '{{.Manifest.Digest}}'`.

## [1.3.6] 2026-07-24

### Fixed

- **Docker build no longer breaks on camoufox drift.** `camoufox[geoip]` was unpinned, so a fresh build pulled whatever was newest, and camoufox 0.5.x reshaped the browser's on-disk `distribution/` layout (no default `policies.json`), and `install_extensions.py` crashed mid-build with `FileNotFoundError: .../distribution/policies.json`. Two-part fix: (1) pinned `camoufox[geoip]==0.4.11` in the `Dockerfile`, the Firefox 135 build that matches the already-pinned `playwright==1.53.0` (bump both in lockstep); (2) `install_extensions.py` now creates `policies.json` (starting from `{"policies": {}}`) when the browser build didn't ship a default one, instead of assuming it exists.

## [1.3.5] 2026-07-24

### Added

- **CI publishes the skill to ClawHub on tag pushes.** `pipeline.yml` gained a `publish-skills-to-clawhub` job that calls the reusable `clawhub-skills-publish-workflow.yml` to publish every skill under `.agents/skills/` (currently `stealthy-auto-browse`) to ClawHub. It runs on tag pushes only and `needs:` the Docker image workflow, so it fires only after the image build/push + GitHub Release succeed. Requires the `CLAWHUB_TOKEN` repo secret.
- **Screen recording is now documented in the skill.** `SKILL.md` gained a "Screen Recording" section (`start_recording` / `stop_recording` / `recording_status`, modes, cluster-mode `run_script` requirement) and `references/setup.md` documents the `/recordings` mount. The recording feature itself shipped earlier; this fills the documentation gap.

### Changed

- **Renamed the skill directory `.agents/.skills/` → `.agents/skills/`** (drops the leading dot on the `skills` dir). `.dockerignore` now excludes `.agents` (instead of the old `.skills`) so the skill tree stays out of the image.
- **`pipeline.yml`: the Grype image scan no longer fails the run** (`scan_fail_build: false`). camoufox/Go carry known-unfixable upstream criticals, so the scan reports findings to the repo **Security → Code scanning** tab (via the reusable workflow's SARIF upload; the job grants `security-events: write`) instead of blocking. This is also what lets the ClawHub publish job depend on the build succeeding.

## [1.3.4] 2026-07-04

### Fixed

- **Switching tabs no longer navigates the page.** The tab focus gesture in `Browser.focus_tab_window()` (`app/browser.py`) clicks the content at screen (5, 200) to transfer OS keyboard focus into the page. After the browser chrome offset, that point lands on the top-left of page content, exactly where site logos and nav links live, so on some pages the click activated a link and navigated the tab (e.g. a top-left `<a href="/">` logo reset a single-page app back to its home view). The previous mitigation (a small left "drag", a moved mouseup) did not help, because Firefox dispatches the DOM `click` to the nearest common ancestor of mousedown/mouseup regardless of a few pixels of movement. Now, before the focus click, the tab handlers in `app/main.py` inject a full-viewport transparent `position:fixed` overlay at maximum `z-index` (`2147483647`) so the click lands on that inert div instead of any link/button, then remove it immediately. Keyboard focus still transfers and nothing on the page activates. The gesture is now a plain `xdotool click 1` and the old drag + `getSelection().removeAllRanges()` selection-cleanup path is gone.
- **New-tab windows are resized to fill the screen so screen recording follows the active tab pixel-for-pixel.** Playwright's Firefox backend opens each tab as its own OS window; windows created after startup came up slightly smaller than the display (e.g. 1918×1055 on a 1920×1080 screen), so raising a new tab left a thin strip of the previous window visible at the bottom edge, which the fixed-region `ffmpeg` x11grab recorder captured. `focus_tab_window()` now moves the raised window to 0,0 and sizes it to `xdotool getdisplaygeometry` before focusing, matching the launch window's full-screen geometry.

### Added

- Regression test `test_switch_tab_no_link_activation` in `tests/test_tabs.sh` (and registered in `test.sh`). It switches to a tab whose page is a full-viewport link with an `onclick` marker and asserts the focus click does not fire it (the overlay absorbs the click) while keyboard input still reaches the content (`send_key pagedown` scrolls the page).

## [1.3.3] 2026-07-04

### Fixed

- **Screen recording now works at any `XVFB_RESOLUTION`, not just 1920×1080.** `entrypoint.sh` started Xvfb with a fixed `-screen 0 1920x1080` framebuffer and then used `xrandr` to switch to the requested resolution. But `xrandr` can only select modes that fit inside the initial framebuffer allocation and cannot grow it, so at a larger/taller size (e.g. `1920x1920`) the reported mode changed while the real root framebuffer stayed 1920×1080. Viewport recording then computed its capture area from `XVFB_RESOLUTION` and `ffmpeg` x11grab tried to capture outside the actual screen, failing with `Capture area … outside the screen size 1920x1080` and producing no file. The fix allocates the framebuffer at the requested size up front (`Xvfb :99 -screen 0 "${XVFB_RESOLUTION}x${XVFB_DEPTH}"`) and drops the xrandr resize step. Recording now succeeds at square/tall resolutions.

### Changed

- `XVFB_RESOLUTION` no longer has a 1920×1080 cap. Xvfb allocates the framebuffer to match, so any width/height works (larger = more memory, slower software rendering, but no hard limit). Updated the docs to match.

## [1.3.2] 2026-07-04

### Fixed

- **Pinned Playwright to 1.53.0 to stop driver crash-loops on many sites (reddit.com, anything throwing uncaught page errors).** `camoufox` 0.4.11 declares an unpinned `playwright` dependency, so a fresh image build pulled the newest Playwright (1.61.0). Playwright ≥ 1.60 is incompatible with Camoufox's custom Firefox 135 build: its driver throws on certain protocol events (an uncaught page error with no source location deref's `pageError.location.url`; WebSocket-open events hit similar asserts), which kills the driver's Node process. The Python side then sees "Connection closed while reading from the driver" and relaunches into a crash-loop. Reproduces reliably on reddit.com and any page with CSP/cross-origin script errors. Pinning `playwright==1.53.0` in the `Dockerfile` (a pre-1.60 release matching the Camoufox 0.4.11 / Firefox 135 protocol) fixes the entire class of crashes at the source. Refs: daijro/camoufox#617, microsoft/playwright#39767. Bump the pin in lockstep with any future `camoufox` upgrade.

## [1.3.1] 2026-07-03

### Fixed

- **`switch_tab` / `new_tab` / `close_tab` now foreground the target tab and focus its content.** Playwright's Firefox backend opens each tab as a separate OS window and `page.bring_to_front()` is a no-op there, so previously these actions only moved an internal pointer for where subsequent commands landed. The display (screenshots, recordings, VNC) kept showing whatever tab was last on top, and OS-level keyboard input (`send_key` / `system_type`) never reached the switched tab. New `Browser.focus_tab_window()` (in `app/browser.py`) raises the correct window with `xdotool windowactivate` (matching page-creation order to X window-ID order) and transfers keyboard focus into the page content. Wired into all three tab actions in `app/main.py`; `get_active_page()` is now async and heals a dead browser before use.
- **Content focus uses a menu-free mouse gesture.** The focus transfer is a left-button press → 6px move → release rather than a click. The moved release fires no `click` event (so no link/button under the cursor activates) and the left button renders no context menu (the previous right-click flashed the native menu on every tab switch, which looked ugly in recordings). `app/main.py` clears any stray drag-selection via `getSelection().removeAllRanges()`.

### Added

- Regression tests `test_switch_tab_foreground` (asserts the desktop pixels follow the switched tab via screenshot sampling) and `test_switch_tab_keyboard` (asserts `send_key` reaches switched-tab content) in `tests/test_tabs.sh`.

## [1.3.0] 2026-06-21

### Fixed

- **Auto-recovery from Camoufox crashes.** Reported by @shadowjig: after 3 executions of an n8n workflow hitting Facebook, every subsequent `goto` returned `Page.goto: Connection closed while reading from the driver` until the container was manually restarted. The root cause was that `app/browser.py:_get_page` cached `self._page` forever. When Camoufox died mid-session (OOM was the usual culprit), the cached Page reference pointed at a dead Playwright Page object and the python app had no recovery path. Now `Browser.is_healthy()` round-trips to the driver (`context.cookies()`) on every page acquisition; if the probe fails, `Browser.ensure_healthy()` tears down + relaunches `launch_persistent_context` (persistent profile survives intact). Both `_get_page()` and the top-level `main.get_active_page()` now route through `ensure_healthy()`. A cold restart costs ~4-5s for the request that triggered recovery; subsequent requests run at full speed. New regression test (`tests/test_recovery.sh::test_recovery_camoufox_crash`) simulates the crash via `pkill -9 -f camoufox-bin` and asserts the next request succeeds.

### Added

- **Crash postmortem logging.** When the health probe trips and `ensure_healthy` decides to relaunch, the new `_log_browser_postmortem()` writes structured diagnostics at WARNING so the operator doesn't have to guess what killed Camoufox: `pgrep` inventory of remaining `camoufox-bin` processes, last 200 lines of `dmesg` grepped for OOM / camoufox / firefox kills, `/proc/meminfo` snapshot (MemTotal / MemAvailable / SwapFree), `/proc/loadavg`. For the typical Facebook + persistent-profile OOM case, the dmesg block surfaces `Killed process N (camoufox-bin) total-vm:…` so the answer is in the log rather than the operator's head.
- **Playwright lifecycle handlers** registered at launch (`context.on("close")` and `page.on("crash")`), so the death event lands in the log as soon as Playwright sees it, not when the next request fails.
- **Structured JSON logging overhaul.** `app/logger.py` rewritten:
  - ISO 8601 UTC timestamps with microsecond precision (`"time": "2026-06-21T22:41:13.499770Z"`)
  - Nested `source.{function, file, line}` instead of the previous flat `module:func:line` string
  - `trace_id` on every log line (auto-generated per HTTP request via ContextVar)
  - `request_id` on HTTP request lines, seeded from the incoming `X-Request-Id` header (shape-validated against `^[A-Za-z0-9._-]{1,64}$`) or generated as a fresh UUID4-hex if missing/invalid
  - Logger-level redactor masks `password|token|secret|api_key|authorization|cookie|set-cookie|auth_token|access_token|refresh_token|client_secret|private_key|session` keys to `[REDACTED]` at format time, so structured logging of headers / cookies / request bodies / DSN structs is safe by default
  - Default sink switched from `stdout` to `stderr` (Docker captures stderr to `docker logs`; stdout is reserved for the `--script` mode JSON result)
  - Optional rotating file via `LOG_FILE` env var (10MB × 5 backups)
  - `LOG_LEVEL` env var honored (DEBUG / INFO / WARN / ERROR)
  - Exception stack trace included as a structured `exception` field when `exc_info` is set
- **HTTP trace middleware** in `main.py` wraps the auth middleware so even 401s carry a `trace_id` in logs. Response headers gain `X-Request-Id` (echoed) and `X-Trace-Id` (always set) so callers (n8n, MCP clients, operator curl) can correlate their side with the server logs.

### Changed

- `main.get_active_page()` is now `async` and calls `await browser.ensure_healthy()` before reading the page list. All call sites in `main.py` updated to `await` it.
- A handful of f-string log calls converted to structured form (`extra={...}`) so the redactor can do its job: `dialog received`, `download`, `invalid request JSON`, `log_request`/`log_response`. The rest of the codebase still has f-string log calls, flagged for a follow-up pass. Not a behavior change today.

## [1.2.0] 2026-06-20

### Added

- **`show_cursor` parameter on `start_recording`** (default `true`). Controls ffmpeg's `-draw_mouse` flag. Set `false` to record without the OS-level mouse cursor sprite, for visual-regression captures or any case where cursor pixels add noise. Default `true` preserves v1.1.x behavior. The flag round-trips. `start_recording` echoes `show_cursor` in its descriptor so callers can confirm what ffmpeg actually got.
- `test_recording_hide_cursor` in `tests/test_recording.sh` exercises `show_cursor: false` end-to-end (start → stop → MP4 validity) and asserts the descriptor echoes the requested value; also asserts the default-omitted case reports `True`.
- `test_recording_viewport_uses_calibration` registered in `tests/test_recording.sh`'s `ALL_TESTS+=` block (it was already in `test.sh` but missing from the file's own list, so extra-container runs would have skipped it).

### Changed

- `docs/api.md` `start_recording` row gained the `show_cursor` parameter.
- `app/mcp_server.py` `run_script` docstring's RECORDING section documents `show_cursor` so MCP clients see it in the tool schema.

## [1.1.1] 2026-06-20

### Fixed

- **Doc sync gaps from v1.1.0.** `README.md` had no mention of screen recording. Added a TOC entry, ffmpeg row in the "What's Inside" table, and a "Screen Recording" section with quick-start + curl example. `docs/script-mode.md` gained an "Example: Record a Flow" showing `start_recording` / `stop_recording` as YAML steps with the `/recordings` mount. `docs/cluster-mode.md` got a paragraph in the script-only-mode section spelling out that `start_recording` and `stop_recording` must live in the same `run_script` call so both hit the same sticky-routed instance. Corrected the `docs/api.md` viewport-mode wording. It previously said "crops the ~81px chrome strip" (the v1.0.x hardcoded behavior) but now uses the calibrated `mozInnerScreenX/Y` offset.

## [1.1.0] 2026-06-20

### Added

- **Screen recording subsystem** (`app/recorder.py`). ffmpeg `x11grab` against Xvfb (DISPLAY=:99) writes to `/recordings/<slug>.mp4`. Mouse cursor included (`-draw_mouse 1`, XFixes). Three modes:
  - `window` (default): full Camoufox window incl. chrome
  - `viewport`: crops chrome using the calibrated `window_offset` (mozInnerScreenX/Y), so this mode tracks browser layout instead of a hardcoded chrome height
  - `desktop`: entire Xvfb screen
- New API actions: `start_recording {mode, fps}`, `stop_recording {slug}`, `recording_status`. One active recording at a time per container. `slug` is provided at stop time so the caller names the file after the run, not before. Slug allowlist `[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}` (no path traversal). Filename collision auto-renames to `<slug>-2.mp4`, `<slug>-3.mp4`, etc.
- `start_recording` requires the `/recordings` mount, validates it at call time, and fails fast if it is missing or not writable. `Dockerfile` creates the dir; `entrypoint.sh` chowns it alongside `/userdata` and `/loaders`.
- Crash safety: a SIGINT-then-wait shutdown finalizes the MP4 cleanly. App startup sweeps orphan tmp files (`/recordings/.tmp-*.mp4`) older than 1h.
- 6 regression tests in `tests/test_recording.sh`: basic record + ftyp magic + size check, stop-without-start error, double-start error, bad-slug rejection (path traversal), viewport mode uses calibrated offset (verified via `capture_size`), slug-collision rename to `-2`.
- MCP tool docstrings updated: `run_script` now documents the RECORDING action group; `browser_action`'s "useful for" list mentions recording.
- Added `.demo-recordings/` to `.gitignore`.

### Fixed

- **`get_window_offset_js` silent swallow** (`app/main.py:249`). Previously `except Exception: return {"x": 0, "y": 0}`, so a failure was indistinguishable from a valid `(0, 0)` result on a fullscreen window, so a broken calibrate silently produced wrong coordinates for every subsequent `system_click`. Now logs a warning on exception AND validates the JS result shape (must be a dict with numeric x/y), logs a warning and falls back to `(0, 0)` if Firefox returns anything unexpected (e.g. a future Camoufox version that spoofs `mozInnerScreen*`). Per `rules/05-error-handling.md` "never silently swallow".

## [1.0.1] 2026-06-10

### Fixed

- **`send_key` regression introduced in v0.22.5 / v1.0.0**: PageDown (and every other key sent via `send_key`) silently did nothing because the Openbox WM added in v0.22.5 changed how Firefox got initial X keyboard focus. A freshly mapped Camoufox window gave focus to the chrome (URL bar) instead of the content widget, so PyAutoGUI keystrokes never reached the page. Now, at browser launch, after the xdotool window resize, the app issues a one-time `xdotool mousemove 5 200 && xdotool click 1` to transfer Firefox's internal focus to the content widget. The focus persists across `goto`, `new_tab`, and `switch_tab`, so `send_key` works for the lifetime of the container as before. Reported by @shadowjig.

### Added

- `test_send_key_pagedown` regression test in `tests/test_input.sh` sends `pagedown` via `send_key` and verifies both that the document-level `keydown` listener captured `PageDown` and that `window.scrollY` advanced.

## [1.0.0] 2026-04-20

### BREAKING

- **Cluster mode restricts API to `run_script` only.** When `NUM_REPLICAS > 1`, both the HTTP API and MCP server only allow `run_script` (plus `ping` and `sleep`). Individual actions like `goto`, `get_text`, `click` are rejected with an error directing users to `run_script`. This prevents stale-content bugs caused by sequential calls hitting different browser instances when MCP gateways or HTTP clients fail to maintain session stickiness.

### Changed

- **MCP server**: Only `run_script` tool exposed in cluster mode, with a description documenting every available action and its parameters so LLMs know what steps to use.
- **HTTP API**: Actions not in `{run_script, ping, sleep}` return an error with guidance in cluster mode. `run_script` internally dispatches all actions with no restriction inside scripts.
- **docker-compose.cluster.yml**: Passes `NUM_REPLICAS` env var to browser containers.

### Added

- `test_mcp_cluster_mode`: 10 assertions covering MCP tool restriction, action docs, `run_script` execution, and HTTP API enforcement.
- MCP test for nonexistent tool error handling.
- Exact MCP tool count assertion (17 tools in single-instance mode).

## [0.22.5] 2026-04-20

### Added

- **Openbox window manager**, a lightweight WM that adds title bars and resize handles to popup windows (OAuth dialogs, etc.) that would otherwise be too small to interact with. Zero stealth impact.
- Parallel test runner for faster CI.

### Fixed

- Cluster test stability improvements.

## [0.22.4] 2026-04-19

### Fixed

- Pin Debian Bookworm base image for reproducible builds.
- Re-enable BrowserScan test (last in suite).

## [0.22.3] 2026-04-19

### Fixed

- Various bug fixes and stability improvements.

## [0.22.2] 2026-04-19

### Fixed

- Various bug fixes and stability improvements.

## [0.22.1] 2026-04-19

### Fixed

- Various bug fixes and stability improvements.

## [0.22.0] 2026-04-18

### Added

- **PUID/PGID support**: run the container as a custom user via `PUID` and `PGID` environment variables.

## [0.21.1] 2026-04-17

### Fixed

- Restrict `/__queue/status` endpoint to private networks only.

## [0.21.0] 2026-04-17

### Changed

- Improved LLM-facing documentation and action descriptions.

## [0.20.0] 2026-04-17

### Changed

- **Rename `MAX_CONCURRENT` to `NUM_REPLICAS`** for clarity.
- Inline HAProxy config directly in docker-compose instead of separate file.

## [0.19.0] 2026-04-16

### Added

- **Centralized JSON logger** with source file, function name, and line number in every log entry.

## [0.18.1] 2026-04-16

### Fixed

- MCP backend: remove `maxconn 1` from HAProxy to allow concurrent SSE + POST connections.

## [0.18.0] 2026-04-16

### Changed

- Move skills directory to `.agents/`.
- Add MCP server information to skill docs.
- HAProxy MCP routing support.
- Cluster MCP integration test.

## [0.17.2] 2026-04-15

### Fixed

- Documentation: add `AUTH_TOKEN`, `run_script`, request serialization details. Fix hardcoded counts.

## [0.17.1] 2026-04-15

### Fixed

- Skill docs: `run_script`, `auth_token` query param, request serialization.

## [0.17.0] 2026-04-15

### Added

- **`run_script` API**: execute multi-step scripts in a single request. Steps run atomically on one browser instance.
- **Request serialization**: the server queues concurrent requests automatically in single-instance mode.
- **`AUTH_TOKEN` authentication**: Bearer token auth on all endpoints (except `/health`). Supports header and query param.

### Changed

- Test suite refactored for `run_script` and auth coverage.

## [0.16.0] 2026-04-14

### Added

- **MCP server**: Model Context Protocol server at `/mcp` using Streamable HTTP transport. AI agents can drive the browser directly over MCP.
- **Memory limits**: container resource constraints.
- **Redis persistence**: Redis data survives container restarts.
- 500-request stress test.

## [0.15.0] 2026-04-13

### Added

- **Cluster mode**: run multiple browser instances behind HAProxy with request queuing, sticky sessions, and Redis cookie sync. Configurable via `NUM_REPLICAS` (originally `MAX_CONCURRENT`).
- Documentation for cluster mode.

## [0.14.0] 2026-04-12

### Added

- **Console log capture**: `enable_console_log`, `disable_console_log`, `get_console_log`, `clear_console_log`.
- **`getclear` actions**: atomic get-and-clear for both console and network logs.

## [0.13.0] 2026-04-11

### Added

- **Configurable listen host/port**: `HTTP_LISTEN_HOST`, `HTTP_LISTEN_PORT`, `VNC_LISTEN_HOST`, `VNC_LISTEN_PORT` environment variables.

### Changed

- Restructure skill documentation.
- Remove `INSTRUCTIONS.md` (consolidated into skill docs).

## [0.12.0] 2026-04-10

### Added

- **`referer` param on `goto`**: set a custom Referer header when navigating.

## [0.11.0] 2026-04-09

### Added

- **Script execution mode**: pipe YAML scripts via stdin, get JSON results on stdout. No HTTP server. For CI, cron jobs, one-shot scraping.

### Changed

- Move skills to `.skills/` directory.
- Remove URL argument (use `goto` action instead).

## [0.10.0] 2026-04-08

### Added

- **`refresh` action** with optional `wait_until` parameter.

### Removed

- `back`/`forward` actions. Camoufox persistent context doesn't support browser history (`page.goto()` doesn't create history entries).

### Fixed

- Documentation accuracy: dialog handling, XVFB_RESOLUTION limits, loader `last_result` format, `get_interactive_elements` fields, scroll action categorization, login flow example wording, `handle_dialog` tips.

## [0.9.1] 2026-04-07

### Changed

- Page loaders now live-reload when YAML files change (no container restart needed).

## [0.9.0] 2026-04-06

### Added

- **Tabs**: `list_tabs`, `new_tab`, `switch_tab`, `close_tab`.
- **Dialogs**: `handle_dialog`, `get_last_dialog`.
- **Cookies**: `get_cookies`, `set_cookie`, `delete_cookies`.
- **Storage**: `get_storage`, `set_storage`, `clear_storage` (local + session).
- **Downloads**: `get_last_download`.
- **Uploads**: `upload_file` (Playwright `set_input_files`).
- **Network logging**: `enable_network_log`, `disable_network_log`, `get_network_log`, `clear_network_log`.
- **Wait conditions**: `wait_for_element`, `wait_for_text`, `wait_for_url`, `wait_for_network_idle`.
- **Proxy support**: `PROXY_URL` environment variable.
- **XPath selectors**: `xpath=` prefix on all element actions.
- Modular test suite (50 tests across 13 files).

## [0.8.0] 2026-04-05

### Added

- Screenshot resize query params: `?width=`, `?height=`, `?whLargest=`.

## [0.7.1] 2026-04-04

### Fixed

- Calibration reliability improvements.
- Better test coverage.

## [0.7.0] 2026-04-04

### Changed

- Remove runtime resolution setter (use `XVFB_RESOLUTION` env var instead).

## [0.6.0] 2026-04-03

### Fixed

- Fingerprint injection now uses Camoufox C++ level spoofing instead of JS injection.

## [0.5.0] 2026-04-02

### Added

- **Dynamic resolution control** with mobile viewport support.

## [0.4.0] 2026-04-01

### Added

- Page loaders (Greasemonkey-style URL-triggered action sequences).

## [0.3.0] 2026-03-31

### Added

- **`send_key` action**: send keyboard shortcuts and special keys via PyAutoGUI.

## [0.2.1] 2026-03-30

### Fixed

- Various bug fixes.

## [0.2.0] 2026-03-29

### Changed

- Full stealth overhaul. Passes all major bot detectors.

## [0.0.2] 2026-03-28

### Fixed

- Early bug fixes and improvements.

## [0.0.1] 2026-03-27

### Added

- Initial release. Camoufox + Xvfb + PyAutoGUI + HTTP API in Docker.
