#!/bin/bash
# outside the box: video.sh FILE.avi: make a Cinepak video of three colours with ffmpeg, ten pictures of each
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
c() { echo "color=$1:s=64x48:r=10:d=1,format=rgb24"; }
exec ffmpeg -y -v error -f lavfi -i "$(c red)[a];$(c lime)[b];$(c blue)[c];[a][b][c]concat=n=3" -c:v cinepak -tag:v cvid "$1" </dev/null
