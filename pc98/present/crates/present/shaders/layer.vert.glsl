// Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause; see ../../../LICENSE.
//
// One triangle that covers the viewport. The viewport is the place of the layer in the window.
#version 450

layout(location = 0) out vec2 place;

void main() {
    place = vec2((gl_VertexIndex << 1) & 2, gl_VertexIndex & 2);
    gl_Position = vec4(place.x * 2.0 - 1.0, 1.0 - place.y * 2.0, 0.0, 1.0);
}
