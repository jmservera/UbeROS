#!/bin/sh
# Wave 3 and PR-13 validation harness (installer wizard, workspace provisioning,
# release-tag helper, release-compose generator, and release-mode installation).
#
# Covers the Wave 3 success criteria:
#   * accepting defaults completes setup, a config file installs silently, and
#     invalid port/path/overlay values are rejected with actionable errors
#   * a fresh install creates an external workspace and migration preserves
#     content without deleting the source
#   * the generated compose.release.yaml has no build contexts, pins every
#     service image, validates with docker compose, mounts nothing that the
#     release bundle does not ship, and the unpinned-tag guard rejects moving
#     tags
#
# Installer flows run inside a disposable sandbox (a copy of install.sh plus a
# stub compose.yaml) so the harness never touches the developer's .env or
# workspace. Exits non-zero on the first failure.
set -eu

# The installer reads UBEROS_WORKSPACE from the environment. Clear it so the
# results do not depend on whatever the developer happens to have exported.
unset UBEROS_WORKSPACE || true
unset UBEROS_DOCKER_SOCKET || true

REPO="$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)"
cd "${REPO}"

SANDBOX=""
# The generator writes compose.release.yaml into the repo root. Remember whether
# the developer already had one so a validation run never leaves a stray
# artifact (or clobbers theirs) behind.
RELEASE_COMPOSE="${REPO}/compose.release.yaml"
RELEASE_COMPOSE_BACKUP=""
[ -f "${RELEASE_COMPOSE}" ] && RELEASE_COMPOSE_BACKUP="${RELEASE_COMPOSE}.validate-bak"
[ -n "${RELEASE_COMPOSE_BACKUP}" ] && cp "${RELEASE_COMPOSE}" "${RELEASE_COMPOSE_BACKUP}"

cleanup() {
  [ -n "${SANDBOX}" ] && rm -rf "${SANDBOX}"
  if [ -n "${RELEASE_COMPOSE_BACKUP}" ]; then
    mv "${RELEASE_COMPOSE_BACKUP}" "${RELEASE_COMPOSE}"
  else
    rm -f "${RELEASE_COMPOSE}"
  fi
}
trap cleanup EXIT INT TERM

pass() { printf 'PASS  %s\n' "$*"; }
fail() { printf 'FAIL  %s\n' "$*" >&2; exit 1; }

# Assert that a command fails and that its combined output mentions $1.
expect_failure() {
  _needle="$1"; shift
  if out="$("$@" 2>&1)"; then
    fail "expected failure from: $* (needle: ${_needle})"
  fi
  case "${out}" in
    *"${_needle}"*) return 0 ;;
    *) fail "error message missing '${_needle}': ${out}" ;;
  esac
}

printf '== shell syntax ==\n'
for f in install.sh scripts/gen-compose-release.sh scripts/validate-release-tag.sh scripts/release.sh scripts/validate-wave3.sh; do
  sh -n "$f" || fail "$f syntax"
  pass "$f syntax"
done

printf '\n== release tag validation (FR-A1) ==\n'
for tag in v0.4.1 v0.4.1-beta.2 v1.0.0; do
  sh scripts/validate-release-tag.sh "$tag" >/dev/null \
    || fail "validator rejected supported release tag ${tag}"
done
pass "accepts supported full release tags"

for tag in \
  v0.4.1+sha.1 \
  0.4.1 \
  v01.4.1 \
  v0.04.1 \
  v0.4.01 \
  v0.4.1-beta.02 \
  v0.4 \
  v0.4.1-; do
  expect_failure 'invalid release tag' sh scripts/validate-release-tag.sh "$tag"
done
pass "rejects build metadata, malformed versions, and leading-zero identifiers"
expect_failure 'exactly one release tag' sh scripts/validate-release-tag.sh
pass "requires exactly one release tag"

max_oci_tag="v1.2.3-a$(printf '%0121d' 0)"
sh scripts/validate-release-tag.sh "${max_oci_tag}" >/dev/null \
  || fail "validator rejected a 128-character image tag"
expect_failure 'OCI image tag limit of 128 characters' \
  sh scripts/validate-release-tag.sh "${max_oci_tag}0"
pass "enforces the OCI tag length limit after stripping the leading v"

# --- Installer sandbox -------------------------------------------------------
SANDBOX="$(mktemp -d "${TMPDIR:-/tmp}/uberos-wave3.XXXXXX")"

# Exercise release-helper behavior in an isolated local repository. The fake
# origin is never contacted because the helper only prints the push command.
RELEASE_HELPER_ROOT="${SANDBOX}/release-helper"
mkdir -p "${RELEASE_HELPER_ROOT}/scripts"
cp scripts/release.sh scripts/validate-release-tag.sh "${RELEASE_HELPER_ROOT}/scripts/"
git -C "${RELEASE_HELPER_ROOT}" init -q
git -C "${RELEASE_HELPER_ROOT}" config user.name "UbeROS Release Test"
git -C "${RELEASE_HELPER_ROOT}" config user.email "release-test@example.invalid"
printf 'release helper fixture\n' > "${RELEASE_HELPER_ROOT}/fixture.txt"
git -C "${RELEASE_HELPER_ROOT}" add fixture.txt scripts/release.sh scripts/validate-release-tag.sh
git -C "${RELEASE_HELPER_ROOT}" commit -qm "Create release helper fixture"
git -C "${RELEASE_HELPER_ROOT}" remote add origin https://example.invalid/uberos.git

printf '\n== local release helper (FR-005) ==\n'
release_output="$(sh "${RELEASE_HELPER_ROOT}/scripts/release.sh" v0.4.1)" \
  || fail "release helper did not create an annotated tag"
[ "$(git -C "${RELEASE_HELPER_ROOT}" cat-file -t refs/tags/v0.4.1)" = tag ] \
  || fail "release helper did not create an annotated tag"
printf '%s\n' "$release_output" \
  | grep -q '^  git push origin refs/tags/v0.4.1$' \
  || fail "release helper did not print the exact push command"
pass "creates the annotated tag locally and prints the push command"

expect_failure 'invalid release tag' \
  sh "${RELEASE_HELPER_ROOT}/scripts/release.sh" v0.4.2+sha.1
if git -C "${RELEASE_HELPER_ROOT}" show-ref --verify --quiet refs/tags/v0.4.2+sha.1; then
  fail "invalid release tag was created"
fi
pass "invalid release tag is rejected before tag creation"

expect_failure 'tag already exists' \
  sh "${RELEASE_HELPER_ROOT}/scripts/release.sh" v0.4.1
pass "existing release tags are immutable"

git -C "${RELEASE_HELPER_ROOT}" remote remove origin
expect_failure 'no origin remote is configured' \
  sh "${RELEASE_HELPER_ROOT}/scripts/release.sh" v0.4.2
if git -C "${RELEASE_HELPER_ROOT}" show-ref --verify --quiet refs/tags/v0.4.2; then
  fail "release tag was created without a push remote"
fi
git -C "${RELEASE_HELPER_ROOT}" remote add origin https://example.invalid/uberos.git
pass "missing release remote is rejected before tag creation"

printf 'uncommitted change\n' >> "${RELEASE_HELPER_ROOT}/fixture.txt"
expect_failure 'working tree must be clean' \
  sh "${RELEASE_HELPER_ROOT}/scripts/release.sh" v0.4.2
if git -C "${RELEASE_HELPER_ROOT}" show-ref --verify --quiet refs/tags/v0.4.2; then
  fail "release tag was created from a dirty working tree"
fi
pass "dirty working tree is rejected before tag creation"

INSTALL_ROOT="${SANDBOX}/checkout"
mkdir -p "${INSTALL_ROOT}/services" "${INSTALL_ROOT}/workspace/src/demo_pkg"
cp install.sh .env.template "${INSTALL_ROOT}/"
cp compose.override.gpu.yaml compose.override.intel.yaml compose.override.wsl.yaml \
  "${INSTALL_ROOT}/"
printf 'services: {}\n' > "${INSTALL_ROOT}/compose.yaml"
printf '# demo\n' > "${INSTALL_ROOT}/workspace/src/demo_pkg/package.xml"
INSTALL="${INSTALL_ROOT}/install.sh"

printf '\n== installer CLI (FR-D2, FR-G4) ==\n'
sh "${INSTALL}" --version >/dev/null || fail "--version"
pass "--version"
sh "${INSTALL}" --help | grep -q -- '--non-interactive' || fail "--help lists --non-interactive"
pass "--help"
expect_failure 'unknown option' sh "${INSTALL}" --bogus
pass "unknown option rejected"

printf '\n== input validation (FR-E4) ==\n'
expect_failure 'invalid port' sh "${INSTALL}" -y --port 70000 --dry-run
pass "out-of-range port rejected"
expect_failure 'invalid port' sh "${INSTALL}" -y --port abc --dry-run
pass "non-numeric port rejected"
expect_failure 'invalid GPU overlay' sh "${INSTALL}" -y --gpu amd --dry-run
pass "unknown GPU overlay rejected"
expect_failure 'must be an absolute path' \
  sh "${INSTALL}" -y --workspace relative/path --dry-run
pass "relative workspace rejected"
expect_failure 'inside the source checkout' \
  sh "${INSTALL}" -y --workspace "${INSTALL_ROOT}/inside" --dry-run
pass "workspace inside the checkout rejected"
expect_failure "unknown key 'NOPE'" sh -c "
  printf 'NOPE=1\n' > '${SANDBOX}/bad.conf'
  sh '${INSTALL}' --config '${SANDBOX}/bad.conf' --dry-run
"
pass "unknown config key rejected"

# An existing, writable workspace must be accepted even when its parent is not
# writable (a user-owned /opt/uberos-workspace under a root-owned /opt): nothing
# has to be created in the parent. Root ignores permission bits, so the check
# would prove nothing there.
if [ "$(id -u)" -ne 0 ]; then
  RO_PARENT="${SANDBOX}/ro-parent"
  mkdir -p "${RO_PARENT}/ws/src"
  chmod a-w "${RO_PARENT}"
  if sh "${INSTALL}" -y --workspace "${RO_PARENT}/ws" --no-migrate --dry-run >/dev/null 2>&1; then
    chmod u+w "${RO_PARENT}"
  else
    chmod u+w "${RO_PARENT}"
    fail "existing workspace under a non-writable parent was rejected"
  fi
  rm -f "${INSTALL_ROOT}/.env"
  pass "existing workspace accepted under a non-writable parent"

  # The flip side: relaxing the parent check must not make the validation
  # toothless. A workspace the user cannot write to is still a hard error.
  RO_WS="${SANDBOX}/ro-ws"
  mkdir -p "${RO_WS}"
  chmod a-w "${RO_WS}"
  if sh "${INSTALL}" -y --workspace "${RO_WS}" --no-migrate --dry-run >/dev/null 2>&1; then
    chmod u+w "${RO_WS}"
    fail "a non-writable workspace was accepted"
  fi
  chmod u+w "${RO_WS}"
  rm -f "${INSTALL_ROOT}/.env"
  pass "non-writable existing workspace still rejected"
else
  pass "existing workspace under a non-writable parent (skipped: running as root)"
  pass "non-writable existing workspace rejected (skipped: running as root)"
fi

printf '\n== silent install from a config file (FR-E2, FR-F2) ==\n'
WS="${SANDBOX}/ws"
cat > "${SANDBOX}/answers.conf" <<EOF
UBEROS_WORKSPACE=${WS}
UBEROS_PORT=9090
UBEROS_GPU=none
UBEROS_MIGRATE=yes
EOF
sh "${INSTALL}" --config "${SANDBOX}/answers.conf" --dry-run >/dev/null \
  || fail "config-file install"
[ -d "${WS}/src" ] || fail "workspace src not created"
pass "external workspace created at ${WS}/src"
grep -q "^UBEROS_WORKSPACE=${WS}$" "${INSTALL_ROOT}/.env" || fail ".env workspace"
grep -q '^UBEROS_PORT=9090$' "${INSTALL_ROOT}/.env" || fail ".env port"
pass ".env written with the configured answers"
[ "$(grep -c '^UBEROS_WORKSPACE=' "${INSTALL_ROOT}/.env")" -eq 1 ] \
  || fail "duplicate UBEROS_WORKSPACE keys in .env"
[ "$(grep -c '^UBEROS_PORT=' "${INSTALL_ROOT}/.env")" -eq 1 ] \
  || fail "duplicate UBEROS_PORT keys in .env"
pass "no duplicate keys in the generated .env"

printf '\n== workspace migration (FR-F4) ==\n'
[ -f "${WS}/src/demo_pkg/package.xml" ] || fail "migration did not copy demo_pkg"
pass "repo-local workspace copied into the external workspace"
[ -f "${INSTALL_ROOT}/workspace/src/demo_pkg/package.xml" ] \
  || fail "migration deleted the source workspace"
pass "source workspace left untouched"

# A populated target must never be merged into, not even with --migrate: tar
# extraction would silently replace same-path files.
WS_FULL="${SANDBOX}/ws-populated"
mkdir -p "${WS_FULL}/src/mine"
printf 'keep me\n' > "${WS_FULL}/src/mine/package.xml"
sh "${INSTALL}" -y --workspace "${WS_FULL}" --migrate --dry-run >/dev/null \
  || fail "install into a populated workspace"
[ "$(cat "${WS_FULL}/src/mine/package.xml")" = 'keep me' ] \
  || fail "migration overwrote an existing workspace file"
[ ! -e "${WS_FULL}/src/demo_pkg" ] \
  || fail "migration merged into a populated workspace"
pass "populated workspace never merged into, even with --migrate"

# A copy that fails part-way must not leave a partial workspace behind: the
# emptiness guard above would then refuse to retry the migration, stranding the
# user with half their packages. An unreadable source file makes tar fail.
if [ "$(id -u)" -ne 0 ]; then
  BAD_ROOT="${SANDBOX}/checkout-unreadable"
  mkdir -p "${BAD_ROOT}/services" "${BAD_ROOT}/workspace/src/demo_pkg"
  cp install.sh .env.template "${BAD_ROOT}/"
  printf 'services: {}\n' > "${BAD_ROOT}/compose.yaml"
  printf '# demo\n' > "${BAD_ROOT}/workspace/src/demo_pkg/package.xml"
  printf '# secret\n' > "${BAD_ROOT}/workspace/src/demo_pkg/unreadable.xml"
  chmod 000 "${BAD_ROOT}/workspace/src/demo_pkg/unreadable.xml"
  WS_FAIL="${SANDBOX}/ws-failed"
  if sh "${BAD_ROOT}/install.sh" -y --workspace "${WS_FAIL}" --migrate --dry-run >/dev/null 2>&1; then
    chmod 644 "${BAD_ROOT}/workspace/src/demo_pkg/unreadable.xml"
    fail "migration reported success despite an unreadable source file"
  fi
  chmod 644 "${BAD_ROOT}/workspace/src/demo_pkg/unreadable.xml"
  [ -d "${WS_FAIL}/src" ] || fail "rollback removed ${WS_FAIL}/src instead of emptying it"
  [ -z "$(ls -A "${WS_FAIL}/src" 2>/dev/null || true)" ] \
    || fail "failed migration left a partial copy in ${WS_FAIL}/src"
  pass "failed migration rolls back the partial copy"
else
  pass "failed migration rollback (skipped: running as root)"
fi

printf '\n== defaults accepted non-interactively (FR-E1) ==\n'
rm -f "${INSTALL_ROOT}/.env"
HOME="${SANDBOX}/home" && mkdir -p "${HOME}"
HOME="${HOME}" sh "${INSTALL}" -y --no-migrate --dry-run >/dev/null || fail "default install"
[ -d "${SANDBOX}/home/uberos-workspace/src" ] || fail "default workspace not created"
grep -q '^UBEROS_PORT=8080$' "${INSTALL_ROOT}/.env" || fail "default port not applied"
pass "defaults produce a complete setup"

printf '\n== re-run preserves hand-edited .env values ==\n'
sh "${INSTALL}" -y --port 7000 --workspace "${SANDBOX}/keep" --no-migrate --dry-run >/dev/null \
  || fail "install with explicit port"
HOME="${SANDBOX}/home" sh "${INSTALL}" -y --no-migrate --dry-run >/dev/null || fail "re-run"
grep -q '^UBEROS_PORT=7000$' "${INSTALL_ROOT}/.env" \
  || fail "re-run reset the configured port back to the default"
grep -q "^UBEROS_WORKSPACE=${SANDBOX}/keep$" "${INSTALL_ROOT}/.env" \
  || fail "re-run reset the configured workspace back to the default"
pass "re-running the installer keeps the existing port and workspace"

printf '\n== unset HOME fails with guidance (FR-E4) ==\n'
rm -f "${INSTALL_ROOT}/.env"
expect_failure 'workspace path is empty' env -u HOME sh "${INSTALL}" -y --dry-run
pass "missing HOME reports how to recover"

printf '\n== paths with shell-special characters ==\n'
rm -f "${INSTALL_ROOT}/.env"
ODD="${SANDBOX}/w s&p|e"
sh "${INSTALL}" -y --workspace "${ODD}" --no-migrate --dry-run >/dev/null \
  || fail "install with special characters in the workspace path"
grep -q "^UBEROS_WORKSPACE=${ODD}$" "${INSTALL_ROOT}/.env" \
  || fail ".env corrupted by special characters"
pass "workspace path with & and | written verbatim"

printf '\n== answer precedence (CLI > --config > environment) ==\n'
rm -f "${INSTALL_ROOT}/.env"
UBEROS_WORKSPACE="${SANDBOX}/from-env" \
  sh "${INSTALL}" -y --no-migrate --dry-run >/dev/null \
  || fail "install with an exported UBEROS_WORKSPACE"
grep -q "^UBEROS_WORKSPACE=${SANDBOX}/from-env$" "${INSTALL_ROOT}/.env" \
  || fail "exported UBEROS_WORKSPACE was ignored"
pass "an exported UBEROS_WORKSPACE is used when nothing else supplies one"

rm -f "${INSTALL_ROOT}/.env"
cat > "${SANDBOX}/override.conf" <<EOF
UBEROS_WORKSPACE=${SANDBOX}/from-config
UBEROS_MIGRATE=no
EOF
UBEROS_WORKSPACE="${SANDBOX}/from-env" \
  sh "${INSTALL}" --config "${SANDBOX}/override.conf" --dry-run >/dev/null \
  || fail "install with both an exported workspace and a config file"
grep -q "^UBEROS_WORKSPACE=${SANDBOX}/from-config$" "${INSTALL_ROOT}/.env" \
  || fail "exported UBEROS_WORKSPACE silently overrode the --config answer"
pass "--config overrides an exported UBEROS_WORKSPACE"

rm -f "${INSTALL_ROOT}/.env"
UBEROS_WORKSPACE="${SANDBOX}/from-env" \
  sh "${INSTALL}" --config "${SANDBOX}/override.conf" --workspace "${SANDBOX}/from-cli" --dry-run >/dev/null \
  || fail "install with a CLI workspace plus a config file"
grep -q "^UBEROS_WORKSPACE=${SANDBOX}/from-cli$" "${INSTALL_ROOT}/.env" \
  || fail "--workspace did not win over --config"
pass "--workspace overrides --config"

printf '\n== GPU overlay contract (FR-D5) and persistence (FR-D6) ==\n'
rm -f "${INSTALL_ROOT}/.env"
sh "${INSTALL}" -y --workspace "${SANDBOX}/gpu-ws" --gpu nvidia --no-migrate --dry-run >/dev/null \
  || fail "PRD CLI name --gpu nvidia was rejected"
grep -q '^UBEROS_GPU=nvidia$' "${INSTALL_ROOT}/.env" || fail "UBEROS_GPU not persisted"
pass "--gpu nvidia accepted and recorded in .env"

sh "${INSTALL}" -y --no-migrate --dry-run >/dev/null || fail "re-run after --gpu nvidia"
grep -q '^UBEROS_GPU=nvidia$' "${INSTALL_ROOT}/.env" \
  || fail "re-run silently dropped the GPU overlay back to none"
pass "re-running the installer keeps the configured GPU overlay"

sh "${INSTALL}" -y --gpu gpu --no-migrate --dry-run >/dev/null \
  || fail "legacy --gpu gpu alias was rejected"
pass "legacy --gpu gpu alias still accepted"

# --- Release-mode installer (PR-13) -----------------------------------------
printf '\n== release-mode installer (FR-D1, FR-D4, FR-D5, FR-D6) ==\n'
RELEASE_ROOT="${SANDBOX}/release"
RELEASE_WS="${SANDBOX}/release-ws"
FAKE_BIN="${SANDBOX}/fake-bin"
DOCKER_LOG="${SANDBOX}/docker.log"
mkdir -p "${RELEASE_ROOT}" "${FAKE_BIN}"
cp install.sh .env.template compose.override.gpu.yaml \
  compose.override.intel.yaml compose.override.wsl.yaml "${RELEASE_ROOT}/"
printf 'services: {}\n' > "${RELEASE_ROOT}/compose.release.yaml"
printf '0.4.0-beta\n' > "${RELEASE_ROOT}/VERSION"
(
  cd "${RELEASE_ROOT}"
  find . -type f ! -name checksums.txt -print0 \
    | sort -z \
    | xargs -0 sha256sum > checksums.txt
)
cat > "${FAKE_BIN}/docker" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >> "${DOCKER_LOG}"
case "\$*" in
  'compose version') exit 0 ;;
  'info --format {{json .SecurityOptions}}')
    [ "\${TEST_DOCKER_INFO_FAIL:-0}" = 0 ] || exit 1
    printf '%s\n' "\${TEST_DOCKER_SECURITY:-[]}"
    ;;
  'info --format {{.ID}}') printf '%s\n' test-daemon ;;
  'context inspect'*)
    printf '%s\n' "\${TEST_DOCKER_ENDPOINT:-unix:///var/run/docker.sock}"
    ;;
  *' run --rm --no-deps -T control node -e '*)
    printf 'socket=%s\n' "\${UBEROS_DOCKER_SOCKET:-}" >> "${DOCKER_LOG}"
    [ "\${TEST_SOCKET_FAIL:-0}" = 0 ] || exit 1
    ;;
  *' config --services')
    printf '%s\n' discovery-server ros gazebo turtlesim editor frontend control proxy
    ;;
esac
exit 0
EOF
chmod +x "${FAKE_BIN}/docker"

printf '\n== Docker socket portability ==\n'
SOCKET_ROOT="${SANDBOX}/sockets"
SOCKET_WS="${SANDBOX}/socket-ws"
mkdir -p "${SOCKET_ROOT}/services"
cp install.sh .env.template "${SOCKET_ROOT}/"
printf 'services: {}\n' > "${SOCKET_ROOT}/compose.yaml"

# Rootful/Desktop bind paths are daemon-side, not client-side. This covers WSL
# integration, Desktop Linux/macOS Unix endpoints, and Windows CLI endpoints.
for endpoint in unix:///var/run/docker.sock \
  unix:///mnt/wsl/docker-desktop/shared-sockets/guest-services/docker.sock \
  unix:///home/example/.docker/desktop/docker.sock \
  unix:///Users/example/.docker/run/docker.sock \
  npipe:////./pipe/docker_engine ssh://example-host; do
  rm -f "${SOCKET_ROOT}/.env"
  PATH="${FAKE_BIN}:${PATH}" TEST_DOCKER_ENDPOINT="${endpoint}" \
    DOCKER_HOST="${endpoint}" DOCKER_CONTEXT='' \
    sh "${SOCKET_ROOT}/install.sh" -y --workspace "${SOCKET_WS}" --no-migrate >/dev/null \
    || fail "rootful/Desktop endpoint ${endpoint}"
  grep -q '^UBEROS_DOCKER_SOCKET=/var/run/docker.sock$' "${SOCKET_ROOT}/.env" \
    || fail "rootful/Desktop used its client socket as the bind source"
done
pass "rootful and Desktop keep the daemon-side standard socket"

rm -f "${SOCKET_ROOT}/.env"
: > "${DOCKER_LOG}"
PATH="${FAKE_BIN}:${PATH}" TEST_DOCKER_SECURITY='["name=rootless"]' \
  TEST_DOCKER_ENDPOINT=unix:///run/user/1234/docker.sock \
  env -u DOCKER_HOST -u DOCKER_CONTEXT sh "${SOCKET_ROOT}/install.sh" -y \
  --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "rootless context detection"
grep -q '^UBEROS_DOCKER_SOCKET=/run/user/1234/docker.sock$' "${SOCKET_ROOT}/.env" \
  || fail "rootless context socket not persisted"
grep -q 'run --rm --no-deps -T control node -e' "${DOCKER_LOG}" \
  || fail "installer did not verify access inside the control image"
pass "native rootless context socket is persisted and verified"

rm -f "${SOCKET_ROOT}/.env"
PATH="${FAKE_BIN}:${PATH}" TEST_DOCKER_SECURITY='["name=rootless"]' \
  DOCKER_HOST=unix:///custom/runtime/docker.sock env -u DOCKER_CONTEXT \
  sh "${SOCKET_ROOT}/install.sh" -y --workspace "${SOCKET_WS}" --no-migrate >/dev/null \
  || fail "rootless DOCKER_HOST detection"
grep -q '^UBEROS_DOCKER_SOCKET=/custom/runtime/docker.sock$' "${SOCKET_ROOT}/.env" \
  || fail "DOCKER_HOST socket not used"
pass "rootless honors DOCKER_HOST"

rm -f "${SOCKET_ROOT}/.env"
PATH="${FAKE_BIN}:${PATH}" TEST_DOCKER_SECURITY='["name=rootless"]' \
  TEST_DOCKER_ENDPOINT=unix:///context/docker.sock DOCKER_CONTEXT=rootless-test \
  DOCKER_HOST=unix:///ignored/docker.sock sh "${SOCKET_ROOT}/install.sh" -y \
  --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "context precedence"
grep -q '^UBEROS_DOCKER_SOCKET=/context/docker.sock$' "${SOCKET_ROOT}/.env" \
  || fail "DOCKER_HOST overrode DOCKER_CONTEXT"
pass "DOCKER_CONTEXT takes precedence over DOCKER_HOST"

# Explicit values survive re-runs; config overrides environment, which overrides
# existing settings. Remote rootless Docker works only with an explicit path.
PATH="${FAKE_BIN}:${PATH}" sh "${SOCKET_ROOT}/install.sh" -y \
  --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "socket re-run"
grep -q '^UBEROS_DOCKER_SOCKET=/context/docker.sock$' "${SOCKET_ROOT}/.env" \
  || fail "existing socket setting was overwritten"
PATH="${FAKE_BIN}:${PATH}" UBEROS_DOCKER_SOCKET=/remote/docker.sock \
  TEST_DOCKER_SECURITY='["name=rootless"]' DOCKER_HOST=ssh://example-host \
  sh "${SOCKET_ROOT}/install.sh" -y --workspace "${SOCKET_WS}" --no-migrate >/dev/null \
  || fail "explicit remote rootless socket"
grep -q '^UBEROS_DOCKER_SOCKET=/remote/docker.sock$' "${SOCKET_ROOT}/.env" \
  || fail "environment did not override existing socket"
printf 'UBEROS_DOCKER_SOCKET=/configured/docker.sock\n' > "${SANDBOX}/socket.conf"
PATH="${FAKE_BIN}:${PATH}" UBEROS_DOCKER_SOCKET=/ignored/docker.sock \
  sh "${SOCKET_ROOT}/install.sh" --config "${SANDBOX}/socket.conf" \
  --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "socket config precedence"
grep -q '^UBEROS_DOCKER_SOCKET=/configured/docker.sock$' "${SOCKET_ROOT}/.env" \
  || fail "environment overrode config socket"
pass "explicit socket overrides are preserved with config/environment precedence"

for quote in '"' "'"; do
  : > "${DOCKER_LOG}"
  printf 'UBEROS_DOCKER_SOCKET=%s/run/user/1234/docker.sock%s\n' "${quote}" "${quote}" \
    > "${SOCKET_ROOT}/.env"
  PATH="${FAKE_BIN}:${PATH}" sh "${SOCKET_ROOT}/install.sh" -y \
    --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "quoted socket path"
  grep -Fxq 'socket=/run/user/1234/docker.sock' "${DOCKER_LOG}" \
    || fail "quoted socket was not passed to Compose without quotes"
  grep -Fxq "UBEROS_DOCKER_SOCKET=${quote}/run/user/1234/docker.sock${quote}" "${SOCKET_ROOT}/.env" \
    || fail "quoted socket path was not preserved"
  printf 'UBEROS_DOCKER_SOCKET=%s%s\n' "${quote}" "${quote}" > "${SOCKET_ROOT}/.env"
  PATH="${FAKE_BIN}:${PATH}" TEST_DOCKER_SECURITY='["name=rootless"]' \
    TEST_DOCKER_ENDPOINT=unix:///run/user/1234/docker.sock \
    env -u DOCKER_HOST -u DOCKER_CONTEXT sh "${SOCKET_ROOT}/install.sh" -y \
    --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "quoted empty socket"
  grep -q '^UBEROS_DOCKER_SOCKET=/run/user/1234/docker.sock$' "${SOCKET_ROOT}/.env" \
    || fail "quoted empty socket did not trigger rootless detection"
done
pass "quoted socket paths and empty values are handled"

: > "${DOCKER_LOG}"
printf '%s\n' 'UBEROS_DOCKER_SOCKET="/run/user/a\"b/docker.sock" # socket' \
  > "${SOCKET_ROOT}/.env"
PATH="${FAKE_BIN}:${PATH}" sh "${SOCKET_ROOT}/install.sh" -y \
  --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "double-quoted escaped socket"
grep -Fxq 'socket=/run/user/a"b/docker.sock' "${DOCKER_LOG}" \
  || fail "double-quoted escape was not decoded"
: > "${DOCKER_LOG}"
printf '%s\n' "UBEROS_DOCKER_SOCKET='/run/user/o\\'brien/docker.sock' # socket" \
  > "${SOCKET_ROOT}/.env"
PATH="${FAKE_BIN}:${PATH}" sh "${SOCKET_ROOT}/install.sh" -y \
  --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "single-quoted escaped socket"
grep -Fxq "socket=/run/user/o'brien/docker.sock" "${DOCKER_LOG}" \
  || fail "single-quoted escape was not decoded"
pass "quoted socket escapes and inline comments are decoded"

: > "${DOCKER_LOG}"
printf '%s\n' "UBEROS_DOCKER_SOCKET='/run/\$(touch ${SANDBOX}/socket-injected)/docker.sock'" \
  > "${SOCKET_ROOT}/.env"
PATH="${FAKE_BIN}:${PATH}" sh "${SOCKET_ROOT}/install.sh" -y \
  --workspace "${SOCKET_WS}" --no-migrate >/dev/null || fail "literal socket metacharacters"
grep -Fxq "socket=/run/\$(touch ${SANDBOX}/socket-injected)/docker.sock" "${DOCKER_LOG}" \
  || fail "single-quoted socket metacharacters were not kept literal"
[ ! -e "${SANDBOX}/socket-injected" ] || fail "socket value was executed"
pass "single-quoted socket metacharacters remain literal and are never executed"

expect_failure 'must be an absolute socket path' \
  env UBEROS_DOCKER_SOCKET='"/literal/docker.sock"' \
  sh "${SOCKET_ROOT}/install.sh" -y --workspace "${SOCKET_WS}" --no-migrate --dry-run
printf 'UBEROS_DOCKER_SOCKET="/literal/docker.sock"\n' > "${SANDBOX}/socket.conf"
expect_failure 'must be an absolute socket path' \
  sh "${SOCKET_ROOT}/install.sh" --config "${SANDBOX}/socket.conf" \
  --workspace "${SOCKET_WS}" --no-migrate --dry-run
pass "environment and config socket overrides remain literal"

printf '%s\n' 'UBEROS_DOCKER_SOCKET="/run/${USER}/docker.sock"' > "${SOCKET_ROOT}/.env"
expect_failure 'invalid or unsupported quoting or interpolation' \
  sh "${SOCKET_ROOT}/install.sh" -y --workspace "${SOCKET_WS}" --no-migrate --dry-run
pass "unsupported socket interpolation fails explicitly"

rm -f "${SOCKET_ROOT}/.env"
expect_failure 'remote rootless Docker requires UBEROS_DOCKER_SOCKET' \
  env PATH="${FAKE_BIN}:${PATH}" TEST_DOCKER_SECURITY='["name=rootless"]' \
  DOCKER_HOST=ssh://example-host DOCKER_CONTEXT= \
  sh "${SOCKET_ROOT}/install.sh" -y --workspace "${SOCKET_WS}" --no-migrate
pass "remote rootless endpoints fail with actionable guidance"
expect_failure 'must be an absolute socket path' \
  env UBEROS_DOCKER_SOCKET=relative/docker.sock sh "${SOCKET_ROOT}/install.sh" -y \
  --workspace "${SOCKET_WS}" --no-migrate --dry-run
pass "relative socket overrides are rejected"

rm -f "${SOCKET_ROOT}/.env"
: > "${DOCKER_LOG}"
expect_failure 'cannot query Docker' env PATH="${FAKE_BIN}:${PATH}" TEST_DOCKER_INFO_FAIL=1 \
  sh "${SOCKET_ROOT}/install.sh" -y --workspace "${SOCKET_WS}" --no-migrate
grep -q 'build ' "${DOCKER_LOG}" && fail "Docker info failure reached build"
pass "daemon detection errors fail explicitly"

rm -f "${SOCKET_ROOT}/.env"
: > "${DOCKER_LOG}"
expect_failure 'control cannot access the active Docker daemon' \
  env PATH="${FAKE_BIN}:${PATH}" TEST_SOCKET_FAIL=1 \
  sh "${SOCKET_ROOT}/install.sh" -y --workspace "${SOCKET_WS}" --no-migrate
grep -q 'up -d ' "${DOCKER_LOG}" && fail "failed socket verification started the stack"
pass "failed in-container socket verification prevents stack startup"

rm -f "${SOCKET_ROOT}/.env"
: > "${DOCKER_LOG}"
PATH="${FAKE_BIN}:${PATH}" TEST_DOCKER_INFO_FAIL=1 sh "${SOCKET_ROOT}/install.sh" -y \
  --workspace "${SOCKET_WS}" --no-migrate --dry-run >/dev/null || fail "Docker-free dry run"
[ ! -s "${DOCKER_LOG}" ] || fail "dry run invoked Docker"
pass "dry runs remain Docker-free"

[ "$(sh "${RELEASE_ROOT}/install.sh" --version)" = '0.4.0-beta' ] \
  || fail "release installer did not report the bundled VERSION"
pass "release installer reports the bundled version"

PATH="${FAKE_BIN}:${PATH}" sh "${RELEASE_ROOT}/install.sh" -y \
  --workspace "${RELEASE_WS}" --gpu nvidia --no-migrate >/dev/null \
  || fail "source-free release install"
grep -q "compose -f ${RELEASE_ROOT}/compose.release.yaml -f ${RELEASE_ROOT}/compose.override.gpu.yaml pull" \
  "${DOCKER_LOG}" || fail "release mode did not pull with the NVIDIA overlay"
grep -q "compose -f ${RELEASE_ROOT}/compose.release.yaml -f ${RELEASE_ROOT}/compose.override.gpu.yaml up -d" \
  "${DOCKER_LOG}" || fail "release mode did not start with the NVIDIA overlay"
pass "source-free release mode pulls and starts pinned images with its GPU overlay"

: > "${DOCKER_LOG}"
PATH="${FAKE_BIN}:${PATH}" sh "${RELEASE_ROOT}/install.sh" -y \
  --workspace "${RELEASE_WS}" --learning-packages none --no-migrate >/dev/null \
  || fail "release learning-package deselection"
grep 'pull ' "${DOCKER_LOG}" | grep -q 'turtlesim' \
  && fail "deselected turtlesim was still pulled in release mode"
grep 'up -d ' "${DOCKER_LOG}" | grep -q 'turtlesim' \
  && fail "deselected turtlesim was still started in release mode"
grep -q 'compose .* rm -s -f turtlesim' "${DOCKER_LOG}" \
  || fail "release deselection did not remove an existing turtlesim service"
pass "release mode omits the deselected turtlesim image and service"

: > "${DOCKER_LOG}"
PATH="${FAKE_BIN}:${PATH}" sh "${RELEASE_ROOT}/install.sh" -y \
  --workspace "${RELEASE_WS}" --upgrade --no-migrate >/dev/null \
  || fail "release upgrade"
grep -q 'compose .* pull' "${DOCKER_LOG}" || fail "upgrade did not refresh images"
grep -q 'compose .* up -d' "${DOCKER_LOG}" || fail "upgrade did not recreate the stack"
grep -q 'down' "${DOCKER_LOG}" && fail "upgrade stopped the stack or removed volumes"
pass "--upgrade refreshes in place without removing volumes or workspace data"

printf '\n# tampered\n' >> "${RELEASE_ROOT}/compose.release.yaml"
: > "${DOCKER_LOG}"
expect_failure 'checksum verification failed' env PATH="${FAKE_BIN}:${PATH}" \
  sh "${RELEASE_ROOT}/install.sh" -y --workspace "${RELEASE_WS}" --no-migrate
[ ! -s "${DOCKER_LOG}" ] || fail "tampered bundle reached Docker before rejection"
pass "tampered release bundle is rejected before Docker runs"

# --- Release signature verification (issue #15) -----------------------------
printf '\n== release signature verification (issue #15) ==\n'
SIG_ROOT="${SANDBOX}/release-sig"
SIG_WS="${SANDBOX}/release-sig-ws"
mkdir -p "${SIG_ROOT}"
cp install.sh .env.template compose.override.gpu.yaml \
  compose.override.intel.yaml compose.override.wsl.yaml "${SIG_ROOT}/"
printf 'services: {}\n' > "${SIG_ROOT}/compose.release.yaml"
printf '0.4.0-beta\n' > "${SIG_ROOT}/VERSION"
(
  cd "${SIG_ROOT}"
  find . -type f ! -name checksums.txt -print0 \
    | sort -z \
    | xargs -0 sha256sum > checksums.txt
)
# Ship a signature file so the installer attempts verification.
printf 'stub-signature\n' > "${SIG_ROOT}/checksums.txt.cosign.bundle"

# A cosign that succeeds: the signed bundle installs and reaches Docker.
cat > "${FAKE_BIN}/cosign" <<EOF
#!/bin/sh
exit 0
EOF
chmod +x "${FAKE_BIN}/cosign"
: > "${DOCKER_LOG}"
PATH="${FAKE_BIN}:${PATH}" sh "${SIG_ROOT}/install.sh" -y \
  --workspace "${SIG_WS}" --no-migrate >/dev/null \
  || fail "signed release bundle failed to install with a valid signature"
grep -q 'compose .* pull' "${DOCKER_LOG}" \
  || fail "signed release bundle did not reach the pull step"
pass "signed release bundle with a valid signature installs"

# A cosign that fails: verification is fail-closed before Docker.
cat > "${FAKE_BIN}/cosign" <<EOF
#!/bin/sh
exit 1
EOF
chmod +x "${FAKE_BIN}/cosign"
: > "${DOCKER_LOG}"
expect_failure 'signature verification failed' env PATH="${FAKE_BIN}:${PATH}" \
  sh "${SIG_ROOT}/install.sh" -y --workspace "${SIG_WS}" --no-migrate
[ ! -s "${DOCKER_LOG}" ] || fail "bad-signature bundle reached Docker before rejection"
pass "release bundle with an invalid signature is rejected before Docker runs"

# Without cosign the signed bundle still installs on verified checksums alone.
rm -f "${FAKE_BIN}/cosign"
: > "${DOCKER_LOG}"
PATH="${FAKE_BIN}:${PATH}" sh "${SIG_ROOT}/install.sh" -y \
  --workspace "${SIG_WS}" --no-migrate >/dev/null \
  || fail "signed bundle failed to install when cosign is absent"
grep -q 'compose .* pull' "${DOCKER_LOG}" \
  || fail "cosign-absent install did not reach the pull step"
pass "signed bundle installs on checksums alone when cosign is absent"

# --- Learning-package selection (PR-14) -------------------------------------
printf '\n== learning-package selection (FR-H1, FR-H4, FR-H5) ==\n'
PACKAGE_ROOT="${SANDBOX}/packages"
PACKAGE_WS="${SANDBOX}/packages-ws"
mkdir -p "${PACKAGE_ROOT}/services"
cp install.sh .env.template "${PACKAGE_ROOT}/"
cp compose.override.gpu.yaml compose.override.intel.yaml compose.override.wsl.yaml \
  "${PACKAGE_ROOT}/"
printf 'services: {}\n' > "${PACKAGE_ROOT}/compose.yaml"

: > "${DOCKER_LOG}"
PATH="${FAKE_BIN}:${PATH}" sh "${PACKAGE_ROOT}/install.sh" -y \
  --workspace "${PACKAGE_WS}" --no-migrate >/dev/null \
  || fail "default learning-package install"
grep -q '^UBEROS_LEARNING_PACKAGES=turtlesim$' "${PACKAGE_ROOT}/.env" \
  || fail "default learning package was not persisted"
grep -q '^UBEROS_SIMULATORS=gazebo,turtlesim$' "${PACKAGE_ROOT}/.env" \
  || fail "default simulator install set does not include turtlesim"
grep -q 'build .*turtlesim' "${DOCKER_LOG}" \
  || fail "default local build omitted the selected turtlesim package"
pass "turtlesim is selected and built by default"

: > "${DOCKER_LOG}"
PATH="${FAKE_BIN}:${PATH}" sh "${PACKAGE_ROOT}/install.sh" -y \
  --workspace "${PACKAGE_WS}" --learning-packages none --no-migrate >/dev/null \
  || fail "learning-package deselection"
grep -q '^UBEROS_LEARNING_PACKAGES=none$' "${PACKAGE_ROOT}/.env" \
  || fail "learning-package deselection was not persisted"
grep -q '^UBEROS_SIMULATORS=gazebo$' "${PACKAGE_ROOT}/.env" \
  || fail "turtlesim remained in the simulator install set"
grep -q 'compose .* rm -s -f turtlesim' "${DOCKER_LOG}" \
  || fail "deselection did not remove an existing turtlesim service"
grep 'build ' "${DOCKER_LOG}" | grep -q 'turtlesim' \
  && fail "deselected turtlesim was still built"
grep 'up -d ' "${DOCKER_LOG}" | grep -q 'turtlesim' \
  && fail "deselected turtlesim was still started"
pass "deselecting turtlesim omits its image and service"

expect_failure 'invalid learning packages' sh "${PACKAGE_ROOT}/install.sh" -y \
  --workspace "${PACKAGE_WS}" --learning-packages gazebo --no-migrate --dry-run
pass "unknown learning package rejected"

# --- Release compose generator (PR-11) ---------------------------------------
printf '\n== release compose generation (FR-B4) ==\n'
sh scripts/gen-compose-release.sh v0.0.0-validation >/dev/null || fail "generator"
pass "generated compose.release.yaml"

grep -q '^    build:' compose.release.yaml && fail "build: sections remain"
pass "no build: sections in compose.release.yaml"

expected=8
found="$(grep -c 'ghcr.io/.*:0.0.0-validation' compose.release.yaml)"
[ "$found" -eq "$expected" ] || fail "expected $expected pinned service images, found $found"
pass "$found services pinned to the release version"
grep -q 'image: ghcr.io/jmservera/uberos/learning-turtlesim:0.0.0-validation' \
  compose.release.yaml || fail "turtlesim was not mapped to its learning-package image"
pass "turtlesim uses its independently published learning-package image"

docker compose -f compose.release.yaml config >/dev/null || fail "docker compose config"
pass "docker compose -f compose.release.yaml config"

printf '\n== unpinned-tag guard (FR-B9, negative tests) ==\n'
tmp="${SANDBOX}/guard.yaml"
sed 's|\(ghcr.io/[^:]*\):0.0.0-validation|\1:latest|' compose.release.yaml > "$tmp"
expect_failure 'unpinned image reference' sh scripts/gen-compose-release.sh --check "$tmp"
pass "guard rejects floating :latest tags"

sed 's|ghcr.io/\([^:]*\):0.0.0-validation|localhost:5000/\1|' compose.release.yaml > "$tmp"
expect_failure 'unpinned image reference' sh scripts/gen-compose-release.sh --check "$tmp"
pass "guard rejects a tagless registry:port reference"

# release.yml republishes :beta on every pre-release, so a bundle pinned to it
# would change under the user's feet. The immutable :<version>-beta tag must
# still be accepted.
sed 's|\(ghcr.io/[^:]*\):0.0.0-validation|\1:beta|' compose.release.yaml > "$tmp"
expect_failure 'unpinned image reference' sh scripts/gen-compose-release.sh --check "$tmp"
pass "guard rejects the moving :beta tag"

sed 's|\(ghcr.io/[^:]*\):0.0.0-validation|\1:0.4.0-beta|' compose.release.yaml > "$tmp"
sh scripts/gen-compose-release.sh --check "$tmp" >/dev/null \
  || fail "guard rejected an immutable pre-release version tag"
pass "guard accepts an immutable :0.4.0-beta version tag"

sh scripts/gen-compose-release.sh --check compose.release.yaml >/dev/null \
  || fail "guard rejected a fully pinned file"
pass "guard accepts the generated file"

printf '\n== bundle self-containment guard (FR-C1) ==\n'
# A release bundle ships no source tree, so a bind mount pointing at a path that
# is not in the bundle would be created by Docker as an empty directory and the
# service would start misconfigured. `docker compose config` cannot catch this.
# services/experiment is part of the bundle manifest (FR-C1), so only OTHER
# ./services/ mounts are source-tree-only.
unbundled_services="$(grep -E '^      - \./services/' compose.release.yaml \
  | grep -vE '^      - \./services/experiment(:|/)' || true)"
[ -z "${unbundled_services}" ] \
  || fail "compose.release.yaml still mounts a source-tree path: ${unbundled_services}"
pass "no unbundled source-tree bind mounts in compose.release.yaml"

sed 's|^\(      - \)\./simulation:.*|\1./services/proxy/nginx.conf:/etc/nginx/conf.d/default.conf:ro|' \
  compose.release.yaml > "$tmp"
expect_failure 'unbundled host-relative bind mount' sh scripts/gen-compose-release.sh --check "$tmp"
pass "guard rejects a bind mount that the bundle does not ship"

# Paths under a bundled directory stay legal: the bundle reproduces the layout.
sed 's|^\(      - \)\./simulation:.*|\1./simulation/worlds:/simulation/worlds:ro|' \
  compose.release.yaml > "$tmp"
sh scripts/gen-compose-release.sh --check "$tmp" >/dev/null \
  || fail "guard rejected a mount nested under a bundled path"
pass "guard accepts a mount nested under a bundled path"

printf '\nWave 3 + PR-13/PR-14 validation: all checks passed.\n'
