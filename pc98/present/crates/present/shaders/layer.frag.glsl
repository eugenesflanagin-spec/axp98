// Neetan, Copyright (c) 2026 neetan developer team, BSD-3-Clause. Changes are Copyright (C) 2026 by Eugene Flanagin.
//
// Made after shaders/modules/filter.slang of Neetan. The filter for sharp points is the "Pixel Art AA" technique of
// t3ssel8r (https://www.youtube.com/watch?v=d6tp43wZqps), the same as in SDL's own renderer: one sample with the
// linear filter, and colours are mixed only along the seam between two points. At a whole multiple nothing is mixed.
#version 450

layout(location = 0) in vec2 place;
layout(location = 0) out vec4 colour;

layout(set = 2, binding = 0) uniform sampler2D picture;

layout(set = 3, binding = 0) uniform Layer {
    vec2 size;      // width and height of the picture in points
    uint smoothly;  // 1: mix the colours of neighbours everywhere
};

void main() {
    vec2 at = place;
    if (smoothly == 0u) {
        vec2 box = clamp(fwidth(place) * size, vec2(1e-5), vec2(1.0));
        vec2 point = place * size - 0.5 * box;
        at = (floor(point) + 0.5 + smoothstep(vec2(1.0) - box, vec2(1.0), fract(point))) / size;
    }
    colour = textureLod(picture, at, 0.0);
}
