#!/bin/sh
# Run in the folder of the Wine source. C++ libraries: Alpha uses the function names of the 32-bit machines other than i386,
# so "alpha" goes behind "arm" in every list of machines.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
exec sed -i -E '/-arch=/{s/-arch=([^ ]*)/-arch=,\1,/; s/(-arch=[^ ]*),arm,/\1,arm,alpha,/; s/-arch=,([^ ]*),/-arch=\1/}' \
  dlls/adsldpc/adsldpc.spec \
  dlls/concrt140/concrt140.spec \
  dlls/dxtrans/dxtrans.spec \
  dlls/msmpeg2vdec/msmpeg2vdec.spec \
  dlls/msvcirt/msvcirt.spec \
  dlls/msvcp100/msvcp100.spec \
  dlls/msvcp110/msvcp110.spec \
  dlls/msvcp120/msvcp120.spec \
  dlls/msvcp120_app/msvcp120_app.spec \
  dlls/msvcp140/msvcp140.spec \
  dlls/msvcp60/msvcp60.spec \
  dlls/msvcp80/msvcp80.spec \
  dlls/msvcp90/msvcp90.spec \
  dlls/msvcp_win/msvcp_win.spec \
  dlls/vccorlib140/vccorlib140.spec \
  dlls/vssapi/vssapi.spec
