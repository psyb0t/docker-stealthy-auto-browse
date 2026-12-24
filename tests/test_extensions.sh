#!/bin/bash
# tests/test_extensions.sh - Default extensions are installed in the running browser

readonly DEFAULT_EXTENSION_IDS=(
    "uBlock0@raymondhill.net"
    "{b86e4813-687a-43e6-ab65-0bde4ab75758}"
    "{74145f27-f039-47ce-a470-a662b129930a}"
    "gdpr@cavi.au.dk"
)
readonly FIREFOX_EXTENSIONS_STATE="/userdata/extensions.json"
readonly FIREFOX_EXTENSION_PREFERENCES="/userdata/extension-preferences.json"
readonly EXTENSION_STATE_WAIT_SECONDS=30

# Prints the IDs of the active add-ons Firefox recorded in the profile.
_active_extension_ids() {
    local target_container="$1"
    docker exec "$target_container" python3 -c "
import json, sys
try:
    state = json.load(open('$FIREFOX_EXTENSIONS_STATE'))
except (OSError, ValueError):
    sys.exit(0)
for addon in state.get('addons', []):
    if addon.get('active'):
        print(addon['id'])
"
}

test_live_captcha_solver_extensions_loaded() {
    local entry provider extension_id name container_ip base
    local providers=(
        "nopecha|nopecha@stealthy-auto-browse.local"
        "capsolver|support@capsolver.com"
        "capmonster|capmonser-cloud-ext-fire@zennolab.com"
        "nocaptchaai|addon@nocaptchaai.com"
        "yescaptcha|{defcf59e-d157-44f0-b224-4b1f78f85e46}"
        "2captcha|{f8b523da-039a-46c6-8782-cb2cb84f2697}"
    )

    for entry in "${providers[@]}"; do
        IFS='|' read -r provider extension_id <<<"$entry"
        name="${CONTAINER_NAME}-${provider}-live-$$"
        if [ "$provider" = "nopecha" ]; then
            container_ip=$(start_extra_container "$name" \
                -e "CAPTCHA_SOLVER_PROVIDER=$provider")
        else
            container_ip=$(start_extra_container "$name" \
                -e "CAPTCHA_SOLVER_PROVIDER=$provider" \
                -e "CAPTCHA_SOLVER_API_KEY=EXAMPLE-DO-NOT-USE")
        fi
        base="http://${container_ip}:${INTERNAL_PORT}"
        if ! wait_for_api "$base" 90; then
            echo "FAIL: $provider browser did not become ready"
            docker logs "$name" 2>&1 | tail -50
            return 1
        fi

        local loaded=false
        for _ in $(seq 1 "$EXTENSION_STATE_WAIT_SECONDS"); do
            if docker exec "$name" python3 -c "
import json, sys
try:
    state = json.load(open('$FIREFOX_EXTENSION_PREFERENCES'))
except (OSError, ValueError):
    sys.exit(1)
sys.exit(0 if '$extension_id' in state else 1)
"; then
                loaded=true
                break
            fi
            sleep 1
        done
        if [ "$loaded" != true ]; then
            echo "FAIL: $provider extension did not become active"
            return 1
        fi
        echo "OK: pinned $provider extension loaded"
    done
}

_missing_extension_ids() {
    local active="$1" extension_id
    for extension_id in "${DEFAULT_EXTENSION_IDS[@]}"; do
        if ! grep -qxF "$extension_id" <<<"$active"; then
            echo "$extension_id"
        fi
    done
}

test_default_extensions_loaded() {
    local resp active missing=""

    resp=$(post "{\"action\": \"goto\", \"url\": \"$TEST_PAGE\"}")
    assert_success "$resp" "default extensions: goto" || return 1

    # Firefox installs force_installed policy extensions asynchronously after
    # startup and records them in extensions.json once they are active.
    for _ in $(seq 1 "$EXTENSION_STATE_WAIT_SECONDS"); do
        active=$(_active_extension_ids "$CONTAINER_NAME")
        missing=$(_missing_extension_ids "$active")
        if [ -z "$missing" ]; then
            echo "OK: default extensions loaded (${#DEFAULT_EXTENSION_IDS[@]} active)"
            return 0
        fi
        sleep 1
    done

    echo "  FAIL: default extensions not active after ${EXTENSION_STATE_WAIT_SECONDS}s: $(echo "$missing" | tr '\n' ' ')"
    return 1
}

# The hosts uBlock's filter lists are downloaded from (app/ublock_lists.py).
readonly FILTER_LIST_HOSTS=(
    ublockorigin.github.io
    ublockorigin.pages.dev
    malware-filter.gitlab.io
    curbengh.github.io
    pgl.yoyo.org
    publicsuffix.org
)
readonly UBLOCK_ALLOWED_HOST="allowed-page.test"
readonly UBLOCK_SHIPPED_HOST="adnxs.com"
readonly UBLOCK_REFRESHED_HOST="only-in-refreshed-list.test"

# Prints "blocked" or "loaded" for a request to a host that resolves to the
# container itself, so only an extension can stop it.
_request_outcome() {
    local base="$1" host="$2" script
    script="fetch('http://$host:$INTERNAL_PORT/health', {mode: 'no-cors'})"
    script+=".then(() => 'loaded', () => 'blocked')"
    post_to "$base" "{\"action\": \"eval\", \"expression\": \"$script\"}" |
        jq -r '.data.result'
}

_wait_for_outcome() {
    local base="$1" host="$2" expected="$3" name="$4" outcome=""
    for _ in $(seq 1 "$EXTENSION_STATE_WAIT_SECONDS"); do
        outcome=$(_request_outcome "$base" "$host")
        if [ "$outcome" = "$expected" ]; then
            echo "  OK: $name"
            return 0
        fi
        sleep 1
    done
    echo "  FAIL: $name: $host is '$outcome', expected '$expected'"
    return 1
}

_open_allowed_page() {
    local base="$1" resp
    resp=$(post_to "$base" "{\"action\": \"goto\", \"url\": \"http://$UBLOCK_ALLOWED_HOST:$INTERNAL_PORT/health\"}")
    assert_success "$resp" "$2"
}

test_ublock_refreshed_lists() {
    local name="${CONTAINER_NAME}-ublock-$$" base container_ip host
    local host_args=()
    for host in "${FILTER_LIST_HOSTS[@]}" "$UBLOCK_ALLOWED_HOST" \
        "$UBLOCK_SHIPPED_HOST" "$UBLOCK_REFRESHED_HOST"; do
        host_args+=(--add-host "$host:127.0.0.1")
    done

    container_ip=$(start_extra_container "$name" "${host_args[@]}")
    base="http://${container_ip}:${INTERNAL_PORT}"
    if ! wait_for_api "$base" 60; then
        echo "FAIL: browser did not start without the filter list servers"
        docker logs "$name" 2>&1 | tail -50
        return 1
    fi
    _open_allowed_page "$base" "dead list servers: browser works" || return 1
    _wait_for_outcome "$base" "$UBLOCK_SHIPPED_HOST" blocked \
        "dead list servers: shipped lists block" || return 1
    _wait_for_outcome "$base" "$UBLOCK_REFRESHED_HOST" loaded \
        "control: host is not blocked before the refresh" || return 1

    # Refresh the installed package with a list that names one more host. The
    # downloads are replaced; the rebuild and both package writes are the real ones.
    if ! docker exec -i -u browser "$name" python3 - "$UBLOCK_REFRESHED_HOST" <<'PYTHON'; then
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, "/app")
import ublock_lists

browsers = Path("/home/browser/.cache/camoufox/browsers/official")
root = next(browsers.glob("*/distribution")).parent
package = root / "distribution" / "extensions" / ublock_lists.UBLOCK_PACKAGE_NAME
member = ublock_lists.FILTER_LISTS[0].member
with zipfile.ZipFile(package) as archive:
    content = archive.read(member) + f"\n||{sys.argv[1]}^\n".encode()
with patch.object(ublock_lists, "fetch_lists", return_value={member: content}):
    ublock_lists.refresh_ublock_lists(root, Path("/userdata"), "")
PYTHON
        echo "FAIL: could not refresh the installed package"
        return 1
    fi

    docker restart "$name" >/dev/null
    container_ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$name")
    base="http://${container_ip}:${INTERNAL_PORT}"
    if ! wait_for_api "$base" 60; then
        echo "FAIL: browser did not start with the refreshed package"
        docker logs "$name" 2>&1 | tail -50
        return 1
    fi
    _open_allowed_page "$base" "refreshed lists: browser works" || return 1
    _wait_for_outcome "$base" "$UBLOCK_REFRESHED_HOST" blocked \
        "refreshed lists: a saved profile blocks the new host" || return 1
    _wait_for_outcome "$base" "$UBLOCK_SHIPPED_HOST" blocked \
        "refreshed lists: unchanged lists still block" || return 1
    _wait_for_outcome "$base" "$UBLOCK_ALLOWED_HOST" loaded \
        "refreshed lists: other hosts load" || return 1
    stop_extra_container "$name"
}

ALL_TESTS+=(
    test_default_extensions_loaded
    test_ublock_refreshed_lists
)
