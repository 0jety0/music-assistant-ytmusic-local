#!/usr/bin/env bash
# Check the provider in Music Assistant's official image, mounted the way the home server runs it.
#
# Usage: scripts/check-official-image.sh [image]   (default: ghcr.io/music-assistant/server:latest)
#        An image ID (sha256:...) is checked as it is, without pull: the home server's auto-update
#        checks the image it just pulled before installing it.
#
# Fails when:
# - the image no longer keeps its providers in providers_dir (new Python version): change the path
#   here, in README.md, README.fr.md and in the server's docker-compose.yml;
# - Music Assistant now ships a provider named ytmusic_local, which the mount would hide;
# - the provider uses something Music Assistant removed, or pins a library the image does not hold
#   at that version (scripts/check_ma_api.py).
set -euo pipefail

image="${1:-ghcr.io/music-assistant/server:latest}"
# Same path as the volume in the READMEs and in the server's docker-compose.yml.
providers_dir=/app/venv/lib/python3.14/site-packages/music_assistant/providers
root="$(cd "$(dirname "$0")/.." && pwd)"

if [[ "$image" != sha256:* ]]; then
  docker pull --quiet "$image"
fi

docker run --rm --entrypoint sh "$image" -c "
  if [ ! -d $providers_dir ]; then
    echo 'Music Assistant providers are no longer in $providers_dir:' /app/venv/lib/*/site-packages/music_assistant/providers
    exit 1
  fi
  if [ -e $providers_dir/ytmusic_local ]; then
    echo 'Music Assistant now ships its own ytmusic_local provider: the mount would hide it.'
    exit 1
  fi
"

docker run --rm --entrypoint /app/venv/bin/python \
  --volume "$root/ytmusic_local:$providers_dir/ytmusic_local:ro" \
  --volume "$root/scripts:/scripts:ro" \
  "$image" /scripts/check_ma_api.py
