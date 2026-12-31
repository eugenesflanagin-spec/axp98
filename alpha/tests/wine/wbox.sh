#!/bin/bash
# wbox.sh COMMAND...: run a command in a closed box: no network, no home folder, no graphics card, other host and user name.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# AXP98_WORK       folder with src (Wine source), build-wine (its build) and run (created here); only this one can be written
# AXP98_TOOLCHAIN  folder of the Alpha compiler, with bin/clang; needed for building only
# AXP98_ORIG       folder with programs of the user for the tests; may be left out
# AXP98_CAP        command that is put in front, for example one that limits the memory; may be left out
#
# In the box these are /work, /inst and /orig, and this repository is /axp98, where nothing can be changed. Variables for
# the command go behind "env", because the box starts with an empty environment: wbox.sh env WM=1 wsession.sh ...
set -e
[ $# -gt 0 ] && [ -d "$AXP98_WORK" ] || { sed -n '2,12s/^# \?//p' "$0" >&2; exit 2; }
work=$(realpath "$AXP98_WORK"); repo=$(realpath "$(dirname "$0")/../../..")
[ "$work" != "$repo" ] || { echo "AXP98_WORK must be another folder than the repository" >&2; exit 2; }
mkdir -p "$work/run/home"
printf 'axp98:x:%s:%s:axp98:/work/run/home:/bin/bash\n' "$(id -u)" "$(id -g)" >"$work/run/passwd"
printf 'axp98:x:%s:\n' "$(id -g)" >"$work/run/group"
opt=() own=()
# these are links or folders, depending on the distribution
for d in lib lib64 bin sbin; do
  if [ -L /$d ]; then opt+=(--symlink "$(readlink /$d)" /$d); elif [ -d /$d ]; then opt+=(--ro-bind /$d /$d); fi
done
[ -n "$AXP98_TOOLCHAIN" ] && opt+=(--ro-bind "$(realpath "$AXP98_TOOLCHAIN")" /inst)
[ -n "$AXP98_ORIG" ] && opt+=(--ro-bind "$(realpath "$AXP98_ORIG")" /orig)
# a repository inside the working folder must not be open to changes there either
[[ $repo == "$work"/* ]] && own=(--ro-bind "$repo" "/work/${repo#"$work"/}")
exec $AXP98_CAP bwrap --unshare-all --die-with-parent --hostname axp98-test \
  --ro-bind /usr /usr --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache --ro-bind-try /etc/fonts /etc/fonts \
  --ro-bind-try /etc/alternatives /etc/alternatives \
  --ro-bind "$work/run/passwd" /etc/passwd --ro-bind "$work/run/group" /etc/group \
  --proc /proc --dev /dev --tmpfs /tmp --tmpfs /home --tmpfs /var \
  --clearenv --setenv PATH /axp98/alpha/tests/wine:/inst/bin:/usr/bin --setenv HOME /work/run/home --setenv USER axp98 \
  --setenv LC_ALL C.UTF-8 --setenv TERM dumb \
  "${opt[@]}" --bind "$work" /work "${own[@]}" --ro-bind "$repo" /axp98 --chdir /work "$@"
