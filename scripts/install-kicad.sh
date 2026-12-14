#!/usr/bin/env bash
#
# Install KiCad MAJOR from the official KiCad PPA, and prove that it is the
# KiCad that ended up on PATH.
#
# Ubuntu 26.04 runners (`ubuntu-latest` since late 2026) enable the amd64v3
# architecture variant, so apt reads only the binary-amd64v3 package indexes.
# The KiCad PPAs build KiCad for plain amd64 only: their amd64v3 index carries
# just the Architecture: all docs and libraries. apt therefore never sees the
# PPA's kicad and silently installs Ubuntu's own, older KiCad instead (9.0.8 on
# 26.04), which cannot open KiCad 10 files ("Failed to load schematic").
#
# The fix limits the PPA source to the machine's dpkg architecture -- Ubuntu's
# workaround for PPAs without variant builds -- and then checks the installed
# major version, so a wrong KiCad fails here instead of later.
#
# With the default arguments, nothing is installed when kicad-cli of that
# major version is already on PATH: a job running in KiCad's own container
# (image kicad/kicad:MAJOR.0) skips the PPA and apt entirely.
# Network steps are retried, so one dropped connection doesn't fail the job.
#
# Usage: install-kicad.sh MAJOR [APT_INSTALL_ARGS...]
#        (default install arguments: --no-install-recommends kicad)
# APT_SOURCES_DIR overrides /etc/apt/sources.list.d (tests).
set -euo pipefail

major="${1:?usage: install-kicad.sh MAJOR [APT_INSTALL_ARGS...]}"
shift
# MAJOR comes from the action's kicad-version input: digits only, so it can't
# inject anything into the PPA name or the apt commands.
if ! [[ "$major" =~ ^[0-9]{1,2}$ ]]; then
  echo "::error::kicad-version must be a KiCad major version such as 9 or 10, got '${major}'." >&2
  exit 2
fi
default_args=0
if [ "$#" -eq 0 ]; then
  default_args=1
  set -- --no-install-recommends kicad
fi

if [ "$default_args" -eq 1 ] && command -v kicad-cli >/dev/null 2>&1; then
  present="$(kicad-cli version 2>/dev/null || true)"
  if [ "${present%%.*}" = "${major}" ]; then
    echo "install-kicad: KiCad ${present} already installed; nothing to do"
    exit 0
  fi
fi

retry() {
  local attempt
  for attempt in 1 2 3; do
    "$@" && return 0
    echo "install-kicad: attempt ${attempt} failed: $*" >&2
    sleep $((attempt * ${INSTALL_KICAD_RETRY_DELAY:-5}))
  done
  return 1
}

ppa="kicad/kicad-${major}.0-releases"
sources_dir="${APT_SOURCES_DIR:-/etc/apt/sources.list.d}"

retry sudo add-apt-repository --yes "ppa:${ppa}"

# Pin the PPA's deb822 source to the dpkg architecture (amd64, arm64, ...).
# A no-op on releases without architecture variants; legacy .list files
# (Ubuntu 22.04 and older) predate variants and are left alone.
arch="$(dpkg --print-architecture)"
for file in "${sources_dir}"/*.sources; do
  [ -e "$file" ] || continue
  grep -qF "/${ppa}/" "$file" || continue
  grep -q '^Architectures:' "$file" && continue
  sudo sed -i "/^Types:/a Architectures: ${arch}" "$file"
  echo "install-kicad: limited ${file##*/} to ${arch}"
done

retry sudo apt-get -o Acquire::Retries=3 update
retry sudo apt-get -o Acquire::Retries=3 install --yes "$@"

installed="$(kicad-cli version)"
if [ "${installed%%.*}" != "${major}" ]; then
  echo "::error::kicad-bot asked for KiCad ${major}, but kicad-cli reports ${installed}." >&2
  exit 1
fi
echo "install-kicad: KiCad ${installed}"
