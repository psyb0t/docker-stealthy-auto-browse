#!/bin/bash
# tests/test_waits.sh - Wait condition tests

# Each case: "label|action_json"
WAIT_CASES=(
    'wait_for_element CSS|{"action": "wait_for_element", "selector": "#submit-btn", "timeout": 5}'
    'wait_for_element XPath|{"action": "wait_for_element", "selector": "xpath=//button[@id=\"submit-btn\"]", "timeout": 5}'
    'wait_for_text|{"action": "wait_for_text", "text": "Submit", "timeout": 5}'
    'wait_for_url|{"action": "wait_for_url", "url": "**/index.html", "timeout": 5}'
    'wait_for_network_idle|{"action": "wait_for_network_idle", "timeout": 10}'
)

test_waits() {
    local entry label action_json resp
    for entry in "${WAIT_CASES[@]}"; do
        IFS='|' read -r label action_json <<< "$entry"
        resp=$(post "$action_json")
        assert_success "$resp" "$label" || return 1
    done
    echo "OK: waits (${#WAIT_CASES[@]} cases passed)"
}

# A wait holds the request lock, so a timeout above 300 seconds (say one sent
# in milliseconds) is refused at once instead of stalling the browser.
WAIT_BOUND_CASES=(
    'wait_for_element|{"action": "wait_for_element", "selector": "#none", "timeout": 15000}'
    'wait_for_text|{"action": "wait_for_text", "text": "absent text", "timeout": 15000}'
    'wait_for_url|{"action": "wait_for_url", "url": "**/never", "timeout": 15000}'
    'wait_for_network_idle|{"action": "wait_for_network_idle", "timeout": 15000}'
    'wait_for_dom_change|{"action": "wait_for_dom_change", "selector": "body", "timeout": 15000}'
    'wait_for_url zero|{"action": "wait_for_url", "url": "**/never", "timeout": 0}'
    'wait_for_text not a number|{"action": "wait_for_text", "text": "x", "timeout": "soon"}'
)

test_wait_timeout_bounds() {
    local entry label action_json resp started
    started=$(date +%s)
    for entry in "${WAIT_BOUND_CASES[@]}"; do
        IFS='|' read -r label action_json <<< "$entry"
        resp=$(post "$action_json")
        if ! echo "$resp" | grep -qE '"success":\s*false' ||
            ! echo "$resp" | grep -q "timeout must be between 0 and 300"; then
            echo "  FAIL: $label was not refused: $resp"
            return 1
        fi
    done
    [ $(($(date +%s) - started)) -le 10 ] || {
        echo "  FAIL: refusals took longer than 10s"
        return 1
    }
    echo "OK: wait timeout bounds (${#WAIT_BOUND_CASES[@]} cases refused)"
}

ALL_TESTS+=(test_waits test_wait_timeout_bounds)
