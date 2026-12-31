#!/bin/bash
# Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause; see ../../../LICENSE.
#
# build.sh          makes the .spv files from the .glsl files; it needs glslc (package "shaderc")
# build.sh --check  makes them in a temporary folder and compares; other versions of glslc may give other bytes
#
# The .spv files are in the repository, so that building the program does not need glslc.
set -euo pipefail
cd "$(dirname "$0")"
out=.
if [[ ${1-} == --check ]]; then
    out=$(mktemp -d)
    trap 'rm -rf "$out"' EXIT
fi
for stage in vert frag; do
    glslc -O --target-env=vulkan1.0 -fshader-stage=$stage -o "$out/layer.$stage.spv" "layer.$stage.glsl"
    [[ $out == . ]] || cmp "layer.$stage.spv" "$out/layer.$stage.spv"
done
