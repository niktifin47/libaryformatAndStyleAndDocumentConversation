#!/usr/bin/env bash
set -euo pipefail

root="$(pwd)"
reports="$root/reports"
mkdir -p "$reports"
failed=0

run_check() {
    local name="$1"
    shift
    local status=0
    "$@" 2>&1 | tee "$reports/$name.log" || status=$?
    printf '%s\t%s\n' "$name" "$status" >> "$reports/results.tsv"
    if [ "$status" -ne 0 ]; then
        failed=1
        echo "FAILED: $name (exit $status)" >&2
    fi
    return "$status"
}

{
    cat /etc/os-release
    python3 -VV
    node --version
    npm --version
} > "$reports/environment.txt" 2>&1

if run_check python-venv python3 -m venv "$root/.venv"; then
    python="$root/.venv/bin/python"
    cd "$root/Linux_MacOs_Windows support"
    if run_check python-install "$python" -m pip install -e ".[all,dev]"; then
        "$python" -m pip freeze >> "$reports/environment.txt"
        run_check python-ruff "$python" -m ruff check . || true
        run_check python-pytest "$python" -m pytest --junitxml="$reports/pytest.xml" || true
        run_check python-build "$python" -m build --outdir "$reports/dist" || true
    fi
fi

cd "$root/npm package"
if run_check node-version node -e '
    const [major, minor] = process.versions.node.split(".").map(Number);
    if (major < 22 || (major === 22 && minor < 18)) {
        console.error("Node.js 22.18 or later is required");
        process.exit(1);
    }
'; then
    if run_check npm-install npm ci; then
        run_check npm-typecheck npm run typecheck || true
        run_check npm-test npm test || true
        run_check npm-build npm run build || true
    fi
fi

exit "$failed"
