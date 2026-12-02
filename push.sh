#!/usr/bin/env bash
# MODEL-COUNCIL v20.0.0 release push.
#
# This script is intentionally strict: it only pushes a clean local main
# whose release tag points at HEAD and whose history contains origin/main.
#
# Authentication:
#   GITHUB_TOKEN may be supplied through the environment. It is read by a
#   temporary Git credential-helper process; it is never embedded in a URL,
#   command-line argument, Git remote, or persistent Git configuration.
#   Without GITHUB_TOKEN, the configured Git credential manager is used.
#
# EXIT CODES: 1 preflight/configuration failure; 2 push failure.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

fail() {
    printf 'error: %s\\n' "$1" >&2
    exit 1
}

command -v git >/dev/null 2>&1 || fail "git not found"
command -v python >/dev/null 2>&1 || fail "python not found"

EXPECTED_REPO="tibatechapp-ship-it/model-council"
EXPECTED_ORIGIN_HTTPS="https://github.com/${EXPECTED_REPO}.git"
EXPECTED_ORIGIN_SSH="git@github.com:${EXPECTED_REPO}.git"
EXPECTED_BRANCH="main"
EXPECTED_TAG="v20.0.0"

BRANCH="$(git branch --show-current)"
[[ "${BRANCH}" == "${EXPECTED_BRANCH}" ]] ||
    fail "must run from the main branch (current: ${BRANCH:-detached HEAD})"

ORIGIN="$(git remote get-url origin 2>/dev/null)" ||
    fail "origin remote is missing"
[[ "${ORIGIN}" == "${EXPECTED_ORIGIN_HTTPS}" || "${ORIGIN}" == "${EXPECTED_ORIGIN_SSH}" ]] ||
    fail "origin does not match https://github.com/${EXPECTED_REPO}"

if [[ -n "$(git status --porcelain)" ]]; then
    fail "working tree is not clean; commit or stash changes first"
fi

VERSION="$(python -c 'import model_council; print(model_council.__version__)' 2>/dev/null)" ||
    fail "could not import model_council to verify its version"
[[ "${VERSION}" == "20.0.0" ]] ||
    fail "expected version 20.0.0, found ${VERSION}"

git rev-parse -q --verify "refs/tags/${EXPECTED_TAG}" >/dev/null ||
    fail "tag ${EXPECTED_TAG} does not exist"
TAG_COMMIT="$(git rev-parse "${EXPECTED_TAG}^{}")"
HEAD_COMMIT="$(git rev-parse HEAD)"
[[ "${TAG_COMMIT}" == "${HEAD_COMMIT}" ]] ||
    fail "tag ${EXPECTED_TAG} must point exactly at HEAD"

# Refresh the remote-tracking ref and reject a stale or divergent local main.
git fetch --quiet origin main ||
    fail "could not fetch origin/main"
git merge-base --is-ancestor origin/main HEAD ||
    fail "local main does not contain the current origin/main"

printf '== MODEL-COUNCIL release push ==\\n'
printf 'Repository : %s\\n' "${EXPECTED_REPO}"
printf 'Branch     : %s\\n' "${BRANCH}"
printf 'Commit     : %s\\n' "${HEAD_COMMIT}"
printf 'Tag        : %s\\n\\n' "${EXPECTED_TAG}"

push_release() {
    if [[ -n "${GITHUB_TOKEN:-}" ]]; then
        # Clear inherited credential helpers, then use a shell helper that
        # reads the token from its environment. The token is not a URL/argv.
        export GIT_TERMINAL_PROMPT=0
        export GIT_CONFIG_COUNT=2
        export GIT_CONFIG_KEY_0="credential.helper"
        export GIT_CONFIG_VALUE_0=""
        export GIT_CONFIG_KEY_1="credential.helper"
        export GIT_CONFIG_VALUE_1='!f() { if [ "$1" = get ]; then printf "username=x-access-token\\npassword=%s\\n" "$GITHUB_TOKEN"; fi; }; f'
    fi

    git push origin "HEAD:refs/heads/main" ||
        fail "push to main failed"
    git push origin "refs/tags/${EXPECTED_TAG}:refs/tags/${EXPECTED_TAG}" ||
        fail "tag push failed"
}

push_release

printf '\\nSuccess: main and tag ${EXPECTED_TAG} were pushed to GitHub.\\n'
