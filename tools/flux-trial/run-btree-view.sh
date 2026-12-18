#!/usr/bin/env bash
# Second Flux feasibility trial: the B-tree slice view (owner decision "a small
# Flux trial on the B-tree slice view (2026-12-18)", docs/premise-proofs.md).
# Not a certificate basis. Builds under the ignored target/flux/; the
# annotations are applied to a copy of HEAD, never to src/.
# Flux itself is installed by tools/flux-trial/run.sh (pinned commit 94a2273).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
WORK=$ROOT/target/flux
COPY=$WORK/btree-view-copy
if [ -e "$COPY" ]; then echo "remove $COPY first" >&2; exit 1; fi
mkdir -p "$COPY"
git -C "$ROOT" archive HEAD | tar -x -C "$COPY"
(cd "$COPY" && patch -p1 -s < "$ROOT/tools/flux-trial/btree-view.patch")
LIB=$HOME/.flux/sysroot/lib
cd "$COPY"
# Expected: refinement errors in find, assemble and summarize (see the docs);
# none in floor_slot, leaf_slot and leaf_rank.
RUSTFLAGS="--extern flux_core=$LIB/libflux_core.rmeta -L $LIB" \
  FLUXFLAGS="-Finclude=src/collections/btree_map/view/bplus/fixed.rs" \
  CARGO_TARGET_DIR="$WORK/build2" cargo flux check || true
