#!/bin/sh
set -eu

usage() {
  printf 'Usage: sh scripts/validate-release-tag.sh vMAJOR.MINOR.PATCH[-PRERELEASE]\n'
}

if [ "$#" -ne 1 ]; then
  usage >&2
  printf 'error: expected exactly one release tag\n' >&2
  exit 2
fi

tag=$1
case "$tag" in
  *[!A-Za-z0-9.+-]*)
    printf 'error: invalid release tag: %s\n' "$tag" >&2
    usage >&2
    exit 1
    ;;
esac

core='(0|[1-9][0-9]*)'
identifier='(0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)'
release_tag_re="^v${core}\.${core}\.${core}(-${identifier}(\.${identifier})*)?$"
if ! printf '%s\n' "$tag" | LC_ALL=C grep -Eq "$release_tag_re"; then
  printf 'error: invalid release tag: %s\n' "$tag" >&2
  usage >&2
  exit 1
fi

version=${tag#v}
if [ "${#version}" -gt 128 ]; then
  printf 'error: release version exceeds the OCI image tag limit of 128 characters (excluding the leading v)\n' >&2
  exit 1
fi

printf 'Valid release tag: %s\n' "$tag"
