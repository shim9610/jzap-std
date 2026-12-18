#!/usr/bin/env bash
# Feasibility trial of Flux on Capacity and the Vec growth path (owner decision
# "a feasibility trial of Flux (2026-12-18)", docs/premise-proofs.md).
# Not a certificate basis. Everything is built under the ignored target/flux/;
# no file under src/ is changed: the annotations are applied to a copy of HEAD.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
FLUX_COMMIT=94a22733fc198adc88b5f84855c2846dea4874d6
WORK=$ROOT/target/flux
mkdir -p "$WORK"
if [ ! -d "$WORK/flux" ]; then
  git clone https://github.com/flux-rs/flux.git "$WORK/flux"
fi
git -C "$WORK/flux" checkout --quiet "$FLUX_COMMIT"
# Installs the commit's toolchain (rust-toolchain.toml: nightly-2026-11-23), the Flux
# sysroot in ~/.flux/sysroot and its bundled fixpoint and z3 (4.15.3).
(cd "$WORK/flux" && cargo xtask install --bundle-solvers)
COPY=$WORK/copy
if [ -e "$COPY" ]; then echo "remove $COPY first" >&2; exit 1; fi
mkdir -p "$COPY"
git -C "$ROOT" archive HEAD | tar -x -C "$COPY"
(cd "$COPY" && patch -p1 -s < "$ROOT/tools/flux-trial/annotations.patch")
LIB=$HOME/.flux/sysroot/lib
INCLUDE="-Finclude=src/capacity.rs -Finclude=src/vec/geometry.rs -Finclude=src/layout.rs -Finclude=src/layout/numeric.rs"
INCLUDE="$INCLUDE -Finclude=src/arithmetic/checked.rs"
for f in required_len growth_capacity grow_to resize_storage reserve_length wrapping_mul; do
  INCLUDE="$INCLUDE -Finclude=def:$f"
done
# Vec::layout, try_reserve, try_reserve_exact and grow by source location (their names are not unique).
for l in 263 264 267 268 276 277 284 285; do INCLUDE="$INCLUDE -Finclude=span:src/vec.rs:$l:5"; done
cd "$COPY"
RUSTFLAGS="--extern flux_core=$LIB/libflux_core.rmeta -L $LIB" FLUXFLAGS="$INCLUDE -Fsummary=on" \
  CARGO_TARGET_DIR="$WORK/build" cargo flux check
