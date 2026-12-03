#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the Bucket Builder packing reel.
#   demo/pack/make.sh pack                 # every layout the reel shows (CLI, ~2 min)
#   demo/pack/make.sh capture [seg ...]    # play the segments in Blender, save frames
#   demo/pack/make.sh edit                 # cards, captions, cross-fades -> out/pack.mp4
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
CACHE=$ROOT/cache/pack
REV=${REV:-origin/main}          # a pushed snapshot, so a reel never films work in progress
CC_REV=${CC_REV:-v0.24.0}        # Crosscut, for the section through a dense band
SHA=$(git -C "$ROOT/.." rev-parse --short "$REV")
ADDON=$CACHE/addon/$SHA
mkdir -p "$CACHE"
# The mixed bucket is packed without the box stage (1.8.0's Job._try_boxes): on these 147 parts it hands back
# a layout with pairs 0.08 mm apart (gap 3 mm) and no even layers (2026-12-02, an issue on GitHub).
# The chips and wedges keep the default.
NOBOX=${NOBOX:-0}
if [[ ! -d $ADDON/bucket_builder ]]; then
  mkdir -p "$ADDON"
  git -C "$ROOT/.." archive "$REV" bucket_builder | tar -x -C "$ADDON"
fi
ln -sfn "$SHA" "$CACHE/addon/current"
CROSSCUT=$CACHE/crosscut/$CC_REV
if [[ ! -d $CROSSCUT/crosscut && -d $HOME/dev/blender-crosscut ]]; then
  mkdir -p "$CROSSCUT"
  git -C "$HOME/dev/blender-crosscut" archive "$CC_REV" crosscut | tar -x -C "$CROSSCUT"
fi
case ${1:-} in
  pack)
    # every layout the reel shows; each log holds its height, density and time
    python3 -c "import sys; sys.path.insert(0, '$ROOT/lib'); import parts; parts.write_bucket('$CACHE/unpacked.3mf', with_demo=False, scale=0.6)"
    python3 "$HERE/inputs.py" "$CACHE"
    [[ -e $CACHE/chips/data.npz ]] || python3 "$ROOT/chips/data.py" "$CACHE/chips"   # slow (stack spacings)
    # (a hair over 3 and 5 mm: the live check warns about a pair at exactly the clearance)
    run() {   # output name, input, then options
      local out=$1 in=$2; shift 2
      (cd "$ADDON/bucket_builder" && python3 -m pack pack "$CACHE/$in.3mf" --volume 380 284 380 \
         --gap 3.01 --wall-gap 5.01 --names --referee --out "$CACHE/$out.3mf" "$@") > "$CACHE/$out.log" &
    }
    BB_BOXES=$NOBOX run d0 unpacked --mode free --max-density 0 --time 60                  # no density limit
    BB_BOXES=$NOBOX run keep unpacked --mode free --max-density 10 --keep-low --time 40    # same limit, parts kept low
    run wedges wedges_in --mode free --max-density 0 --time 45
    run chips/good chips/chips_in --mode free --max-density 0 --time 20    # the chips, nested
    # the poor packer, simulated: chips tumbled at random, kept as they lie (turns about Z only)
    run chips/bad chips/chips_tumbled --mode z --z-step 90 --max-density 0 --time 30
    wait; tail -n 9 "$CACHE"/{d0,keep,wedges,chips/good,chips/bad}.log ;;
  capture)
    shift
    BUCKET_BUILDER=${BUCKET_BUILDER:-$ADDON/bucket_builder}
    CC=()
    [[ -d $CROSSCUT/crosscut ]] && CC=(--addon crosscut="$CROSSCUT/crosscut")
    # Full screen: a normal window can't reach 1920x1080 on a 1920x1080 desktop
    BB_BOXES=$NOBOX flock /tmp/bb-blender-gui.lock "$ROOT/lib/blender.sh" --addon bucket_builder="$BUCKET_BUILDER" "${CC[@]}" \
      --window-fullscreen --python "$HERE/shots.py" -- "$@" ;;
  edit)
    python3 "$HERE/edit.py" "${@:2}" ;;
  *)
    sed -n 3,7p "$0"; exit 1 ;;
esac
