#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)"
ROOT_DIR="$(CDPATH='' cd -- "${SCRIPT_DIR}/.." && pwd -P)"

usage() {
  printf 'Usage: sh scripts/release.sh vMAJOR.MINOR.PATCH[-PRERELEASE]\n'
}

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

if [ "$#" -ne 1 ]; then
  usage >&2
  printf 'error: expected exactly one full v-prefixed release tag\n' >&2
  exit 2
fi

tag=$1
sh "${SCRIPT_DIR}/validate-release-tag.sh" "$tag"

if ! git -C "$ROOT_DIR" rev-parse --show-toplevel >/dev/null 2>&1; then
  die "release helper must be run from a Git working tree"
fi

if ! git -C "$ROOT_DIR" remote get-url origin >/dev/null 2>&1; then
  die "no origin remote is configured; add the release remote before preparing a tag"
fi

if ! status="$(git -C "$ROOT_DIR" status --porcelain)"; then
  die "could not inspect the Git working tree"
fi
if [ -n "$status" ]; then
  die "working tree must be clean before creating a release tag"
fi

if git -C "$ROOT_DIR" show-ref --verify --quiet "refs/tags/${tag}"; then
  die "tag already exists: ${tag}; release tags are immutable"
else
  result=$?
  [ "$result" -eq 1 ] || die "could not check whether tag exists: ${tag}"
fi

git -C "$ROOT_DIR" tag --annotate --message "Release ${tag}" "$tag"
commit="$(git -C "$ROOT_DIR" rev-parse --short HEAD)"

printf 'Created annotated tag %s at %s.\n' "$tag" "$commit"
printf 'To start release publication, run:\n  git push origin refs/tags/%s\n' "$tag"
