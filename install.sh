#!/bin/sh
# UbeROS installer (Themes D/E/F/G).
#
# Bootstraps a UbeROS deployment from either a source checkout (local mode:
# build the images from source) or a released bundle (release mode: pinned
# images).
#
# Implemented here:
#   * shared plumbing: argument parsing, mode auto-detection, `--version`/`--help`
#     (FR-D2, FR-D3, FR-G4)
#   * `.env` generation from `.env.template`, never clobbering an existing `.env`
#     (FR-E5)
#   * guided wizard with defaults, plus `--non-interactive` and `--config <file>`
#     for silent installs, and validation of every answer (FR-E1..FR-E4)
#   * external workspace provisioning, optional `--workspace-repo` seeding, and
#     copy-then-verify migration of a repo-local `./workspace` (FR-F2..FR-F4)
#
# POSIX sh only (no bashisms) so the installer runs on the widest range of hosts.
set -eu

# Installer version (FR-G4). The release pipeline stamps the real version into
# the bundle's VERSION file; a source checkout reports `dev`.
INSTALLER_VERSION="dev"

# Resolve the repository/bundle root from this script's location so the
# installer works regardless of the caller's working directory.
SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)"
ROOT_DIR="${SCRIPT_DIR}"

if [ -f "${ROOT_DIR}/VERSION" ]; then
  INSTALLER_VERSION="$(sed -n '1p' "${ROOT_DIR}/VERSION" | tr -d '\r')"
fi

ENV_TEMPLATE="${ROOT_DIR}/.env.template"
ENV_FILE="${ROOT_DIR}/.env"

# Repo-local workspace kept by pre-FR-F1 installs; the migration offer copies
# out of here (FR-F4).
LEGACY_WORKSPACE="${ROOT_DIR}/workspace"

MODE=""              # empty => auto-detect
INTERACTIVE="auto"   # auto | never  (never == --non-interactive)
CONFIG_FILE=""
MIGRATE=""           # empty => ask; yes | no when forced from the CLI/config
DRY_RUN=""           # non-empty => configure and provision, but never call Docker
UPGRADE=""           # non-empty => refresh release images and recreate in place

# Answers supplied on the command line or through --config. Empty means "not
# supplied yet"; the wizard or the defaults fill them in.
#
# An exported UBEROS_WORKSPACE is deliberately kept out of OPT_WORKSPACE: if it
# were seeded here, --config could never override it, because load_config only
# writes into an empty OPT_*. Answer precedence is therefore
#   command line > --config > environment > existing .env > built-in default.
OPT_WORKSPACE=""
OPT_PORT=""
OPT_GPU=""
OPT_WORKSPACE_REPO=""
OPT_LEARNING_PACKAGES=""
OPT_DOCKER_SOCKET=""

ENV_WORKSPACE="${UBEROS_WORKSPACE:-}"
ENV_LEARNING_PACKAGES="${UBEROS_LEARNING_PACKAGES:-}"

DEFAULT_PORT="8080"
DEFAULT_GPU="none"
DEFAULT_LEARNING_PACKAGES="turtlesim"

log() { printf '%s\n' "$*"; }
err() { printf 'error: %s\n' "$*" >&2; }
die() { err "$*"; exit 1; }

usage() {
  cat <<'EOF'
UbeROS installer

Usage: ./install.sh [options]

Options:
  --mode <local|release>    Installation mode. Defaults to auto-detect:
                              local   = build images from a source checkout
                              release = use pinned images from a release bundle
  --non-interactive, -y     Never prompt. Use defaults, --config values, and
                            CLI flags only. Fails instead of asking.
  --config <file>           Read answers from a KEY=VALUE file (see below).
                            Implies --non-interactive.
  --workspace <path>        Absolute host path for the ROS workspace.
                            Default: $HOME/uberos-workspace
  --workspace-repo <git>    Clone this repository into <workspace>/src when the
                            workspace is empty.
  --port <1-65535>          Host port published by the proxy. Default: 8080
  --gpu <none|nvidia|intel|wsl>
                            GPU overlay to apply. Default: none
                            (`gpu` is accepted as an alias for `nvidia`)
  --learning-packages <turtlesim|none>
                            Optional learning packages. Default: turtlesim
  --migrate | --no-migrate  Copy (or skip copying) an existing ./workspace/src
                            into the external workspace without prompting. The
                            copy is skipped when the target workspace already
                            has content, so nothing there is ever overwritten.
  --dry-run                 Resolve and validate the configuration, write .env,
                            and provision the workspace, but do not build or
                            start anything.
  --upgrade                 Refresh pinned release images and recreate services
                            in place. Preserves the workspace and named volumes.
  --version                 Print the installer version and exit.
  -h, --help                Show this help and exit.

Config file keys (all optional):
  UBEROS_WORKSPACE, UBEROS_WORKSPACE_REPO, UBEROS_PORT, UBEROS_GPU,
  UBEROS_LEARNING_PACKAGES, UBEROS_MIGRATE, UBEROS_DOCKER_SOCKET

Answer precedence (highest first):
  command line, --config file, environment (UBEROS_*), existing .env, defaults.
Answers fixed on the command line or in --config are never prompted for.

Local mode builds every service image from source and starts the stack. Once it
is up, open the UbeROS UI through the proxy (default http://localhost:8080).
Release mode verifies the bundle, pulls its pinned images, and starts the same
stack without a source checkout. Re-running it, with or without --upgrade, is
safe and preserves workspace and named-volume data.
EOF
}

# --- Small helpers -----------------------------------------------------------

# Detect whether this tree is a source checkout (build from source) or a
# released bundle (pinned images). A bundle ships compose.release.yaml and no
# build contexts; a source checkout ships services/. The source checkout is
# tested first because a developer may have generated compose.release.yaml
# locally via scripts/gen-compose-release.sh, and that must not flip the tree
# into release mode.
detect_mode() {
  if [ -d "${ROOT_DIR}/services" ] && [ -f "${ROOT_DIR}/compose.yaml" ]; then
    printf 'local'
  elif [ -f "${ROOT_DIR}/compose.release.yaml" ]; then
    printf 'release'
  else
    printf 'unknown'
  fi
}

# Ensure a docker compose CLI is available (v2 plugin or legacy binary).
compose() {
  if docker compose version >/dev/null 2>&1; then
    docker compose "$@"
  elif command -v docker-compose >/dev/null 2>&1; then
    docker-compose "$@"
  else
    die "docker compose is required but was not found on PATH"
  fi
}

# Decode a persisted socket value without executing the .env file.
socket_env_value() {
  printf '%s\n' "$1" | awk '
    {
      value = $0
      quote = substr(value, 1, 1)
      if (quote != "\"" && quote != "\047") {
        if (index(value, "$")) exit 1
        printf "%s", value
        exit
      }
      result = ""
      closed = 0
      for (i = 2; i <= length(value); i++) {
        c = substr(value, i, 1)
        if (c == quote) {
          closed = 1
          if (substr(value, i + 1) !~ /^[[:space:]]*(#.*)?$/) exit 1
          break
        }
        if (c == "\\") {
          if (++i > length(value)) exit 1
          nextchar = substr(value, i, 1)
          if (nextchar == quote || (quote == "\"" && nextchar == "\\")) c = nextchar
          else if (quote == "\"" && nextchar == "t") c = "\t"
          else if (quote == "\"" && (nextchar == "n" || nextchar == "r")) exit 1
          else c = "\\" nextchar
        }
        if (quote == "\"" && index(c, "$")) exit 1
        result = result c
      }
      if (!closed) exit 1
      printf "%s", result
    }
  '
}

# Bind sources live on the daemon host. Desktop's client socket is not the
# socket inside its VM; only native rootless Docker shares its Unix endpoint.
configure_docker_socket() {
  _socket="${OPT_DOCKER_SOCKET:-${UBEROS_DOCKER_SOCKET:-}}"
  _socket_from_file=""
  if [ -z "${_socket}" ]; then
    _socket="$(socket_env_value "$(env_value UBEROS_DOCKER_SOCKET)")" \
      || die "UBEROS_DOCKER_SOCKET in .env has invalid or unsupported quoting or interpolation; use a literal single-line path"
    [ -z "${_socket}" ] || _socket_from_file=1
  fi
  if [ -z "${_socket}" ] && [ -z "${DRY_RUN}" ]; then
    _security="$(docker info --format '{{json .SecurityOptions}}')" \
      || die "cannot query Docker; check the active context and daemon"
    case "${_security}" in
      *'"name=rootless"'*)
        if [ -n "${DOCKER_CONTEXT:-}" ]; then
          _endpoint="$(docker context inspect "${DOCKER_CONTEXT}" --format '{{.Endpoints.docker.Host}}')" \
            || die "cannot inspect Docker context ${DOCKER_CONTEXT}"
        elif [ -n "${DOCKER_HOST:-}" ]; then
          _endpoint="${DOCKER_HOST}"
        else
          _endpoint="$(docker context inspect --format '{{.Endpoints.docker.Host}}')" \
            || die "cannot inspect the active Docker context"
        fi
        case "${_endpoint}" in
          unix:///*) _socket="${_endpoint#unix://}" ;;
          *) die "remote rootless Docker requires UBEROS_DOCKER_SOCKET set to an absolute socket path on the daemon host" ;;
        esac
        ;;
      *) _socket="/var/run/docker.sock" ;;
    esac
  fi
  if [ -n "${_socket}" ]; then
    case "${_socket}" in
      /*) ;;
      *) die "UBEROS_DOCKER_SOCKET must be an absolute socket path on the daemon host" ;;
    esac
    if [ -z "${_socket_from_file}" ]; then
      set_env_value UBEROS_DOCKER_SOCKET "${_socket}"
    fi
    # Ensure Compose uses the same selection even when the variable was exported.
    UBEROS_DOCKER_SOCKET="${_socket}"
    export UBEROS_DOCKER_SOCKET
    log "Control Docker socket (daemon host): ${_socket}"
  fi
}

# Run with the control image's actual user and mount before starting the stack.
verify_docker_socket() {
  _daemon_id="$(docker info --format '{{.ID}}')" \
    || die "cannot query the active Docker daemon"
  [ -n "${_daemon_id}" ] || die "Docker returned an empty daemon ID"
  log "Verifying control access to the active Docker daemon..."
  compose "$@" run --rm --no-deps -T control node -e '
    const http = require("node:http");
    const req = http.get({ socketPath: "/var/run/docker.sock", path: "/info" }, res => {
      let body = "";
      res.setEncoding("utf8");
      res.on("data", chunk => { body += chunk; });
      res.on("error", fail);
      res.on("end", () => {
        try {
          if (res.statusCode !== 200) throw new Error(`Docker returned HTTP ${res.statusCode}`);
          if (JSON.parse(body).ID !== process.argv[1]) throw new Error("mounted socket reaches a different Docker daemon");
          console.log("Control Docker socket verified.");
        } catch (err) { fail(err); }
      });
    });
    function fail(err) {
      console.error(`Control Docker socket: ${err.message}`);
      process.exitCode = 1;
    }
    req.on("error", fail);
    req.setTimeout(5000, () => req.destroy(new Error("Docker socket request timed out")));
  ' "${_daemon_id}" \
    || die "control cannot access the active Docker daemon; set UBEROS_DOCKER_SOCKET to its daemon-host Unix socket path and retry (do not chmod 666)"
}

# Verify every file recorded by the release pipeline before Docker can consume
# the bundle. GNU coreutils and BSD/macOS expose different SHA-256 commands;
# both accept the generated "hash  path" checksum format.
verify_release_bundle() {
  _checksums="${ROOT_DIR}/checksums.txt"
  [ -f "${_checksums}" ] \
    || die "release bundle is missing checksums.txt; download the complete bundle again"

  log "Verifying release bundle checksums..."
  if command -v sha256sum >/dev/null 2>&1; then
    ( cd "${ROOT_DIR}" && sha256sum --check checksums.txt ) \
      || die "checksum verification failed; the release bundle is incomplete or was modified"
  elif command -v shasum >/dev/null 2>&1; then
    ( cd "${ROOT_DIR}" && shasum -a 256 --check checksums.txt ) \
      || die "checksum verification failed; the release bundle is incomplete or was modified"
  else
    die "checksum verification requires sha256sum or shasum on PATH"
  fi
  log "Release bundle checksums verified."

  verify_release_signature
}

# Verify the bundle's authenticity signature when possible (issue #15). The
# release pipeline ships a keyless cosign signature of checksums.txt inside the
# bundle; because checksums.txt already vouches for every bundled file,
# verifying it authenticates the whole payload. Gated: a host without cosign, or
# a bundle without a signature, still installs on checksums alone. When cosign
# and the signature are both present, a bad signature is fatal.
verify_release_signature() {
  _sig="${ROOT_DIR}/checksums.txt.cosign.bundle"
  if [ ! -f "${_sig}" ]; then
    log "No bundle signature present; skipping signature check (checksums verified)."
    return 0
  fi
  if ! command -v cosign >/dev/null 2>&1; then
    log "cosign not found; skipping signature check (checksums verified)."
    log "Install cosign to cryptographically verify bundle authenticity."
    return 0
  fi
  _identity="${UBEROS_SIGN_IDENTITY_REGEXP:-https://github.com/jmservera/UbeROS/.github/workflows/release.yml@.*}"
  _issuer="${UBEROS_SIGN_OIDC_ISSUER:-https://token.actions.githubusercontent.com}"
  log "Verifying release bundle signature with cosign..."
  cosign verify-blob \
    --new-bundle-format \
    --bundle "${_sig}" \
    --certificate-identity-regexp "${_identity}" \
    --certificate-oidc-issuer "${_issuer}" \
    "${ROOT_DIR}/checksums.txt" >/dev/null 2>&1 \
    || die "release bundle signature verification failed; the bundle is not authentic or was modified"
  log "Release bundle signature verified."
}

# True when the installer may prompt: not forced off and stdin is a terminal.
can_prompt() {
  [ "${INTERACTIVE}" != "never" ] && [ -t 0 ]
}

# Prompt for a value, echoing the prompt on stderr so `$(ask ...)` captures only
# the answer. An empty answer keeps the default.
ask() {
  _prompt="$1"
  _default="$2"
  printf '%s [%s]: ' "${_prompt}" "${_default}" >&2
  # A closed stdin must abort: the wizard re-asks until an answer validates, so
  # treating EOF as "take the default" spins forever whenever that default is
  # itself invalid (an unset HOME leaves the workspace default empty).
  if ! IFS= read -r _answer; then
    printf '\n' >&2
    die "input stream closed while waiting for an answer; re-run with --non-interactive or --config <file>"
  fi
  [ -n "${_answer}" ] || _answer="${_default}"
  printf '%s' "${_answer}"
}

# Yes/no prompt. $2 is the default when the user just presses Enter.
confirm() {
  # `ask` runs in a subshell, so its abort surfaces here as a non-zero status.
  _reply="$(ask "$1 (y/n)" "$2")" || exit 1
  case "${_reply}" in
    y|Y|yes|YES) return 0 ;;
    *) return 1 ;;
  esac
}

# Read a key from .env. `head -n1` keeps the result single-valued even if a
# hand-edited file ends up with duplicate keys, so callers never get a
# multi-line value that breaks path handling.
env_value() {
  [ -f "${ENV_FILE}" ] || return 0
  grep -E "^$1=" "${ENV_FILE}" 2>/dev/null | head -n1 | cut -d= -f2-
}

# Set a key in .env, replacing the first occurrence or appending when absent.
# Uses awk rather than sed so values containing `|`, `&`, or `/` (all legal in
# paths and URLs) cannot corrupt the substitution.
set_env_value() {
  _key="$1"
  _value="$2"
  awk -v k="${_key}" -v v="${_value}" '
    BEGIN { done = 0 }
    { sub(/\r$/, "") }
    done == 0 && index($0, k "=") == 1 { print k "=" v; done = 1; next }
    { print }
    END { if (done == 0) print k "=" v }
  ' "${ENV_FILE}" > "${ENV_FILE}.tmp" && mv "${ENV_FILE}.tmp" "${ENV_FILE}"
}

# --- Validation (FR-E4) ------------------------------------------------------

validate_port() {
  case "$1" in
    ''|*[!0-9]*)
      err "invalid port '$1': expected a number between 1 and 65535"
      return 1
      ;;
  esac
  if [ "$1" -lt 1 ] || [ "$1" -gt 65535 ]; then
    err "invalid port '$1': out of range (1-65535)"
    return 1
  fi
  return 0
}

validate_workspace() {
  _ws="$1"
  if [ -z "${_ws}" ]; then
    err "workspace path is empty; pass --workspace <absolute-path> (HOME is unset, so no default could be derived)"
    return 1
  fi
  case "${_ws}" in
    /*) ;;
    *)
      err "workspace '${_ws}' must be an absolute path so compose bind mounts resolve the same way from any directory"
      return 1
      ;;
  esac
  # Keeping the workspace outside the checkout is the whole point of FR-F1:
  # colcon build/install/log output must never dirty the repository.
  case "${_ws}" in
    "${ROOT_DIR}"|"${ROOT_DIR}"/*)
      err "workspace '${_ws}' is inside the source checkout (${ROOT_DIR}); choose a path outside it so builds never dirty the repo"
      return 1
      ;;
  esac
  # An existing workspace only has to be writable itself. Demanding a writable
  # parent would reject perfectly good setups such as a user-owned
  # /opt/uberos-workspace sitting under a root-owned /opt, where nothing needs
  # to be created in the parent at all. -L catches a dangling symlink, which -e
  # reports as missing and mkdir -p would later fail on with a cryptic error.
  if [ -e "${_ws}" ] || [ -L "${_ws}" ]; then
    if [ ! -d "${_ws}" ]; then
      err "workspace '${_ws}' exists but is not a directory"
      return 1
    fi
    if [ ! -w "${_ws}" ]; then
      err "workspace '${_ws}' is not writable by the current user"
      return 1
    fi
    return 0
  fi
  # The workspace still has to be created, so the parent must exist and be
  # writable. Requiring the parent to exist also turns a mistyped path into an
  # error instead of letting mkdir -p silently build a whole new tree.
  _parent="$(dirname "${_ws}")"
  if [ ! -d "${_parent}" ]; then
    err "workspace parent directory '${_parent}' does not exist; create it first or choose another path"
    return 1
  fi
  if [ ! -w "${_parent}" ]; then
    err "workspace parent directory '${_parent}' is not writable by the current user"
    return 1
  fi
  return 0
}

# The PRD's CLI contract names the NVIDIA overlay `nvidia` (§9) while the
# overlay file it selects is compose.override.gpu.yaml, so map answer -> file.
gpu_overlay_suffix() {
  case "$1" in
    nvidia|gpu) printf 'gpu' ;;
    *) printf '%s' "$1" ;;
  esac
}

validate_gpu() {
  case "$1" in
    none) return 0 ;;
    nvidia|gpu|intel|wsl)
      _overlay="${ROOT_DIR}/compose.override.$(gpu_overlay_suffix "$1").yaml"
      if [ ! -f "${_overlay}" ]; then
        err "GPU overlay '$1' selected but ${_overlay} is missing"
        return 1
      fi
      return 0
      ;;
    *)
      err "invalid GPU overlay '$1': expected none, nvidia, intel, or wsl"
      return 1
      ;;
  esac
}

validate_learning_packages() {
  case "$1" in
    turtlesim|none) return 0 ;;
    *)
      err "invalid learning packages '$1': expected turtlesim or none"
      return 1
      ;;
  esac
}

# --- Config file (FR-E2) -----------------------------------------------------

# Parse a KEY=VALUE answers file. Parsed line by line against an allowlist
# rather than sourced, so a config file can never execute arbitrary commands.
# A key is only applied when the matching OPT_* is still empty, which is what
# makes the command line win over the file. The environment is applied later,
# as a wizard default, so --config still overrides an exported UBEROS_*.
load_config() {
  _file="$1"
  [ -f "${_file}" ] || die "config file not found: ${_file}"
  _lineno=0
  while IFS= read -r _line || [ -n "${_line}" ]; do
    _lineno=$((_lineno + 1))
    _line="$(printf '%s' "${_line}" | tr -d '\r')"
    case "${_line}" in
      ''|\#*) continue ;;
    esac
    _key="${_line%%=*}"
    _val="${_line#*=}"
    case "${_key}" in
      UBEROS_WORKSPACE)      [ -n "${OPT_WORKSPACE}" ]      || OPT_WORKSPACE="${_val}" ;;
      UBEROS_WORKSPACE_REPO) [ -n "${OPT_WORKSPACE_REPO}" ] || OPT_WORKSPACE_REPO="${_val}" ;;
      UBEROS_PORT)           [ -n "${OPT_PORT}" ]           || OPT_PORT="${_val}" ;;
      UBEROS_GPU)            [ -n "${OPT_GPU}" ]            || OPT_GPU="${_val}" ;;
      UBEROS_LEARNING_PACKAGES)
        [ -n "${OPT_LEARNING_PACKAGES}" ] || OPT_LEARNING_PACKAGES="${_val}"
        ;;
      UBEROS_DOCKER_SOCKET) OPT_DOCKER_SOCKET="${_val}" ;;
      UBEROS_MIGRATE)        [ -n "${MIGRATE}" ]            || MIGRATE="${_val}" ;;
      *) die "unknown key '${_key}' in ${_file} line ${_lineno}" ;;
    esac
  done < "${_file}"
}

# --- Wizard (FR-E1) ----------------------------------------------------------

# Collect and validate every answer. Prompts when a terminal is available and
# --non-interactive was not requested; otherwise defaults and CLI/config values
# are used as-is. Answers already fixed on the command line or in --config are
# validated but never re-asked.
run_wizard() {
  # Defaults for the answers nobody supplied: an exported UBEROS_WORKSPACE
  # first, then the existing .env so re-running the installer never silently
  # resets a port or workspace the user changed by hand, then the built-in
  # default.
  _default_ws="${ENV_WORKSPACE:-$(env_value UBEROS_WORKSPACE)}"
  [ -n "${_default_ws}" ] || _default_ws="${HOME:+${HOME}/uberos-workspace}"
  _default_port="$(env_value UBEROS_PORT)"
  [ -n "${_default_port}" ] || _default_port="${DEFAULT_PORT}"
  _default_gpu="$(env_value UBEROS_GPU)"
  [ -n "${_default_gpu}" ] || _default_gpu="${DEFAULT_GPU}"
  _default_learning="${ENV_LEARNING_PACKAGES:-$(env_value UBEROS_LEARNING_PACKAGES)}"
  [ -n "${_default_learning}" ] || _default_learning="${DEFAULT_LEARNING_PACKAGES}"

  if can_prompt; then
    # Skip the banner entirely when the command line or --config already
    # answered everything; there would be nothing left to ask.
    if [ -z "${OPT_WORKSPACE}" ] || [ -z "${OPT_PORT}" ] \
      || [ -z "${OPT_GPU}" ] || [ -z "${OPT_LEARNING_PACKAGES}" ]; then
      log ""
      log "UbeROS setup - press Enter to accept the value in brackets."
      log ""
      while [ -z "${OPT_WORKSPACE}" ]; do
        OPT_WORKSPACE="$(ask "ROS workspace directory (outside this checkout)" "${_default_ws}")" || exit 1
        validate_workspace "${OPT_WORKSPACE}" || OPT_WORKSPACE=""
      done
      while [ -z "${OPT_PORT}" ]; do
        OPT_PORT="$(ask "Host port for the UbeROS UI" "${_default_port}")" || exit 1
        validate_port "${OPT_PORT}" || OPT_PORT=""
      done
      while [ -z "${OPT_GPU}" ]; do
        OPT_GPU="$(ask "GPU overlay (none, nvidia, intel, wsl)" "${_default_gpu}")" || exit 1
        validate_gpu "${OPT_GPU}" || OPT_GPU=""
      done
      while [ -z "${OPT_LEARNING_PACKAGES}" ]; do
        OPT_LEARNING_PACKAGES="$(ask "Learning packages (turtlesim or none)" "${_default_learning}")" || exit 1
        validate_learning_packages "${OPT_LEARNING_PACKAGES}" \
          || OPT_LEARNING_PACKAGES=""
      done
      log ""
    fi
  else
    OPT_WORKSPACE="${OPT_WORKSPACE:-${_default_ws}}"
    OPT_PORT="${OPT_PORT:-${_default_port}}"
    OPT_GPU="${OPT_GPU:-${_default_gpu}}"
    OPT_LEARNING_PACKAGES="${OPT_LEARNING_PACKAGES:-${_default_learning}}"
  fi

  # The prompt loops above only exit on a valid answer, but values that came
  # from the command line or --config skipped them entirely, so validate the
  # final set once here regardless of how it was assembled.
  validate_workspace "${OPT_WORKSPACE}" || exit 1
  validate_port "${OPT_PORT}" || exit 1
  validate_gpu "${OPT_GPU}" || exit 1
  validate_learning_packages "${OPT_LEARNING_PACKAGES}" || exit 1

  if ! can_prompt; then
    log "Non-interactive setup: workspace=${OPT_WORKSPACE} port=${OPT_PORT} gpu=${OPT_GPU} learning=${OPT_LEARNING_PACKAGES}"
  fi
}

# --- .env generation (FR-E5) -------------------------------------------------

# Create .env from the template on first run; never clobber an existing .env so
# user edits survive re-runs. Answers are written on both paths so a re-run can
# still relocate the workspace or change the port when asked to.
write_env() {
  if [ -f "${ENV_FILE}" ]; then
    log "Keeping existing .env (values you changed are preserved)."
  else
    [ -f "${ENV_TEMPLATE}" ] || die "missing ${ENV_TEMPLATE}; cannot generate .env"
    cp "${ENV_TEMPLATE}" "${ENV_FILE}"
    log "Generated .env from .env.template."
  fi
  set_env_value UBEROS_WORKSPACE "${OPT_WORKSPACE}"
  set_env_value UBEROS_PORT "${OPT_PORT}"
  # Persisted so a re-run defaults to the overlay already in use instead of
  # silently dropping back to software rendering (FR-D6).
  set_env_value UBEROS_GPU "${OPT_GPU}"
  set_env_value UBEROS_LEARNING_PACKAGES "${OPT_LEARNING_PACKAGES}"
  if [ "${OPT_LEARNING_PACKAGES}" = "turtlesim" ]; then
    set_env_value UBEROS_SIMULATORS "gazebo,turtlesim"
  else
    set_env_value UBEROS_SIMULATORS "gazebo"
  fi
  configure_docker_socket
}

# --- Workspace provisioning (FR-F2, FR-F3, FR-F4) ----------------------------

# Seed <workspace>/src from a git repository. Only ever runs against an empty
# src so an existing workspace is never overwritten.
seed_workspace_repo() {
  _src="$1/src"
  command -v git >/dev/null 2>&1 || die "--workspace-repo requires git on PATH"
  if [ -n "$(ls -A "${_src}" 2>/dev/null || true)" ]; then
    log "Workspace ${_src} is not empty; skipping clone of ${OPT_WORKSPACE_REPO}."
    return 0
  fi
  log "Cloning ${OPT_WORKSPACE_REPO} into ${_src}..."
  git clone --depth 1 "${OPT_WORKSPACE_REPO}" "${_src}" \
    || die "failed to clone ${OPT_WORKSPACE_REPO}"
}

# Undo a partial migration copy. Only ever called after the emptiness guard in
# migrate_legacy_workspace proved the target held nothing of its own, so every
# file removed here was written by this run. Without it a half-finished copy
# would be left behind, and the emptiness guard would then refuse to retry the
# migration on the next run.
rollback_migration() {
  # Belt and braces around an rm -rf: every caller passes "<workspace>/src", so
  # anything else means the caller changed and the cleanup can no longer be
  # assumed safe.
  case "$1" in
    */src) ;;
    *)
      err "refusing to clean up unexpected migration target '$1'; remove any partial copy yourself"
      return 0
      ;;
  esac
  log "Removing the partial copy in $1 so the migration can be retried..."
  rm -rf "$1" \
    || err "could not clean up the partial copy in $1; remove it before retrying"
  mkdir -p "$1" \
    || err "could not recreate $1; re-run the installer to provision it"
}

# Copy-then-verify migration of a repo-local ./workspace/src (FR-F4). The source
# is never deleted automatically; the user is told how to remove it once happy.
migrate_legacy_workspace() {
  _target="$1/src"
  [ -d "${LEGACY_WORKSPACE}/src" ] || return 0
  [ -n "$(ls -A "${LEGACY_WORKSPACE}/src" 2>/dev/null || true)" ] || return 0
  # Nothing to migrate when the checkout IS the configured workspace.
  [ "${LEGACY_WORKSPACE}/src" != "${_target}" ] || return 0
  # Never merge into a workspace that already holds packages: the copy is a tar
  # extraction, so same-path files would be replaced with no way to tell the
  # user what was lost. This is the same rule seed_workspace_repo applies to
  # cloning, and it keeps --migrate safe by construction rather than relying on
  # the user reading the prompt.
  if [ -n "$(ls -A "${_target}" 2>/dev/null || true)" ]; then
    log "Workspace ${_target} already has content; skipping migration of ${LEGACY_WORKSPACE}/src."
    log "Nothing was changed; copy anything you still need across yourself."
    return 0
  fi

  case "${MIGRATE}" in
    no|NO|n|N|false)
      log "Skipping migration of ${LEGACY_WORKSPACE}/src (--no-migrate)."
      return 0
      ;;
    yes|YES|y|Y|true) ;;
    '')
      if can_prompt; then
        if ! confirm "Copy existing packages from ${LEGACY_WORKSPACE}/src to ${_target}?" "y"; then
          log "Skipping migration."
          return 0
        fi
      else
        log "Found ${LEGACY_WORKSPACE}/src but running non-interactively; skipping migration (pass --migrate to copy)."
        return 0
      fi
      ;;
    *) die "invalid migrate value '${MIGRATE}': expected yes or no" ;;
  esac

  log "Copying ${LEGACY_WORKSPACE}/src -> ${_target}..."
  # A POSIX pipeline reports only the exit status of its last command, so a
  # failure while creating the archive would be masked by a successful (but
  # short) extraction. Record the producer's status in a marker file and check
  # both ends before declaring the copy done.
  _tar_status="$(mktemp "${TMPDIR:-/tmp}/uberos-migrate-status.XXXXXX")"
  {
    ( cd "${LEGACY_WORKSPACE}/src" && tar cf - . ) || printf 'failed\n' > "${_tar_status}"
  } | ( cd "${_target}" && tar xf - ) || {
    rm -f "${_tar_status}"
    rollback_migration "${_target}"
    die "migration copy failed; ${LEGACY_WORKSPACE}/src was left untouched"
  }
  if [ -s "${_tar_status}" ]; then
    rm -f "${_tar_status}"
    rollback_migration "${_target}"
    die "migration copy failed while reading ${LEGACY_WORKSPACE}/src; it was left untouched"
  fi
  rm -f "${_tar_status}"

  # Verify every source file landed in the target before declaring success.
  # The report lives in a temp file so a failed migration never leaves a stray
  # artifact inside the checkout.
  _report="$(mktemp "${TMPDIR:-/tmp}/uberos-migrate.XXXXXX")"
  ( cd "${LEGACY_WORKSPACE}/src" && find . -type f -print ) \
    | while IFS= read -r _rel; do
        [ -f "${_target}/${_rel}" ] || printf '%s\n' "${_rel}"
      done > "${_report}"
  if [ -s "${_report}" ]; then
    err "migration verification failed: $(wc -l < "${_report}" | tr -d ' ') file(s) missing in ${_target}"
    err "missing files:"
    sed 's/^/  /' "${_report}" >&2
    rm -f "${_report}"
    rollback_migration "${_target}"
    die "${LEGACY_WORKSPACE}/src was left untouched"
  fi
  rm -f "${_report}"
  log "Migration verified. The original is still at ${LEGACY_WORKSPACE}/src;"
  log "remove it yourself once you are happy with the new workspace."
}

# Create the workspace `src` directory before compose bind-mounts it; otherwise
# Docker creates it as root and the container user cannot write.
provision_workspace() {
  _ws="$1"
  if [ ! -d "${_ws}/src" ]; then
    mkdir -p "${_ws}/src" || die "could not create workspace at ${_ws}/src"
    log "Created ROS workspace at ${_ws}"
  else
    log "Using existing ROS workspace at ${_ws}"
  fi
  if [ -n "${OPT_WORKSPACE_REPO}" ]; then
    seed_workspace_repo "${_ws}"
  fi
  migrate_legacy_workspace "${_ws}"
}

# --- Install flows -----------------------------------------------------------

# Compose knows the authoritative service catalog. Filter optional package
# services from that structured output rather than duplicating the full list in
# the installer, so adding a core service cannot silently omit it from installs.
selected_compose_services() {
  compose "$@" config --services | while IFS= read -r _service; do
    if [ "${_service}" = "turtlesim" ] \
      && [ "${OPT_LEARNING_PACKAGES}" = "none" ]; then
      continue
    fi
    printf '%s\n' "${_service}"
  done
}

remove_unselected_packages() {
  [ "${OPT_LEARNING_PACKAGES}" = "none" ] || return 0
  compose "$@" rm -s -f turtlesim
}

install_local() {
  [ -f "${ROOT_DIR}/compose.yaml" ] || die "local mode requires compose.yaml at ${ROOT_DIR}"
  run_wizard
  write_env
  provision_workspace "${OPT_WORKSPACE}"

  set -- -f "${ROOT_DIR}/compose.yaml"
  if [ "${OPT_GPU}" != "none" ]; then
    _overlay="compose.override.$(gpu_overlay_suffix "${OPT_GPU}").yaml"
    set -- "$@" -f "${ROOT_DIR}/${_overlay}"
    log "Applying GPU overlay: ${_overlay}"
  fi

  if [ -n "${DRY_RUN}" ]; then
    log "Dry run: configuration and workspace are ready; skipping build and start."
    return 0
  fi

  _services="$(selected_compose_services "$@")"
  [ -n "${_services}" ] || die "compose returned no installable services"
  ( cd "${ROOT_DIR}" && remove_unselected_packages "$@" )
  log "Building UbeROS images from source..."
  # Intentional splitting: Compose emits one validated service id per line.
  # shellcheck disable=SC2086
  ( cd "${ROOT_DIR}" && compose "$@" build ${_services} )
  ( cd "${ROOT_DIR}" && verify_docker_socket "$@" )
  log "Starting the UbeROS stack..."
  # shellcheck disable=SC2086
  ( cd "${ROOT_DIR}" && compose "$@" up -d ${_services} )
  log "UbeROS is starting. Open the UI at http://localhost:${OPT_PORT}"
}

install_release() {
  [ -f "${ROOT_DIR}/compose.release.yaml" ] \
    || die "release mode requires compose.release.yaml at ${ROOT_DIR}"
  verify_release_bundle
  run_wizard
  write_env
  provision_workspace "${OPT_WORKSPACE}"

  set -- -f "${ROOT_DIR}/compose.release.yaml"
  if [ "${OPT_GPU}" != "none" ]; then
    _overlay="compose.override.$(gpu_overlay_suffix "${OPT_GPU}").yaml"
    set -- "$@" -f "${ROOT_DIR}/${_overlay}"
    log "Applying GPU overlay: ${_overlay}"
  fi

  if [ -n "${DRY_RUN}" ]; then
    log "Dry run: release bundle and configuration are ready; skipping pull and start."
    return 0
  fi

  if [ -n "${UPGRADE}" ]; then
    log "Refreshing UbeROS ${INSTALLER_VERSION} images in place..."
  else
    log "Pulling UbeROS ${INSTALLER_VERSION} images..."
  fi
  _services="$(selected_compose_services "$@")"
  [ -n "${_services}" ] || die "compose returned no installable services"
  ( cd "${ROOT_DIR}" && remove_unselected_packages "$@" )
  # Intentional splitting: Compose emits one validated service id per line.
  # shellcheck disable=SC2086
  ( cd "${ROOT_DIR}" && compose "$@" pull ${_services} )
  ( cd "${ROOT_DIR}" && verify_docker_socket "$@" )
  log "Starting the UbeROS stack..."
  # shellcheck disable=SC2086
  ( cd "${ROOT_DIR}" && compose "$@" up -d ${_services} )
  log "UbeROS ${INSTALLER_VERSION} is starting. Open the UI at http://localhost:${OPT_PORT}"
}

# --- Argument parsing (POSIX) ------------------------------------------------
while [ "$#" -gt 0 ]; do
  case "$1" in
    --mode)
      [ "$#" -ge 2 ] || die "--mode requires an argument (local|release)"
      MODE="$2"; shift 2 ;;
    --mode=*)
      MODE="${1#--mode=}"; shift ;;
    --workspace)
      [ "$#" -ge 2 ] || die "--workspace requires a path"
      OPT_WORKSPACE="$2"; shift 2 ;;
    --workspace=*)
      OPT_WORKSPACE="${1#--workspace=}"; shift ;;
    --workspace-repo)
      [ "$#" -ge 2 ] || die "--workspace-repo requires a git URL"
      OPT_WORKSPACE_REPO="$2"; shift 2 ;;
    --workspace-repo=*)
      OPT_WORKSPACE_REPO="${1#--workspace-repo=}"; shift ;;
    --port)
      [ "$#" -ge 2 ] || die "--port requires a number"
      OPT_PORT="$2"; shift 2 ;;
    --port=*)
      OPT_PORT="${1#--port=}"; shift ;;
    --gpu)
      [ "$#" -ge 2 ] || die "--gpu requires an argument (none|nvidia|intel|wsl)"
      OPT_GPU="$2"; shift 2 ;;
    --gpu=*)
      OPT_GPU="${1#--gpu=}"; shift ;;
    --learning-packages)
      [ "$#" -ge 2 ] || die "--learning-packages requires turtlesim or none"
      OPT_LEARNING_PACKAGES="$2"; shift 2 ;;
    --learning-packages=*)
      OPT_LEARNING_PACKAGES="${1#--learning-packages=}"; shift ;;
    --config)
      [ "$#" -ge 2 ] || die "--config requires a file path"
      CONFIG_FILE="$2"; INTERACTIVE="never"; shift 2 ;;
    --config=*)
      CONFIG_FILE="${1#--config=}"; INTERACTIVE="never"; shift ;;
    --non-interactive|-y)
      INTERACTIVE="never"; shift ;;
    --migrate)
      MIGRATE="yes"; shift ;;
    --no-migrate)
      MIGRATE="no"; shift ;;
    --dry-run)
      DRY_RUN="yes"; shift ;;
    --upgrade)
      UPGRADE="yes"; shift ;;
    --version)
      printf '%s\n' "${INSTALLER_VERSION}"; exit 0 ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      err "unknown option: $1"
      usage >&2
      exit 2 ;;
  esac
done

if [ -n "${CONFIG_FILE}" ]; then
  load_config "${CONFIG_FILE}"
fi

# Validate anything supplied up front so mistakes surface before any prompting
# or Docker work happens.
if [ -n "${OPT_PORT}" ]; then
  validate_port "${OPT_PORT}" || exit 1
fi
if [ -n "${OPT_GPU}" ]; then
  validate_gpu "${OPT_GPU}" || exit 1
fi
if [ -n "${OPT_LEARNING_PACKAGES}" ]; then
  validate_learning_packages "${OPT_LEARNING_PACKAGES}" || exit 1
fi

if [ -z "${MODE}" ]; then
  MODE="$(detect_mode)"
  [ "${MODE}" = "unknown" ] && die "could not auto-detect install mode; pass --mode local|release"
  log "Auto-detected install mode: ${MODE}"
fi

case "${MODE}" in
  local) install_local ;;
  release) install_release ;;
  *) die "invalid mode: ${MODE} (expected local or release)" ;;
esac
