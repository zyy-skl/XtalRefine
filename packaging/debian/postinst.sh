#!/bin/sh
# A failed or unavailable driver must never prevent package configuration.
[ "${1:-}" = configure ] || exit 0
printf '%s\n' 'Installed XtalRefine Portable 3.1 (@VERSION@) for Linux @ARCH@, application @APP@.'
if [ -n "${DPKG_ROOT:-}" ]; then
    echo 'Staged installation. Run xtalrefine-hardware on the target system.'
    exit 0
fi
cd / || exit 0
/usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C \
    /usr/bin/timeout -k 1s 6s /usr/bin/xtalrefine-hardware ||
    echo 'Hardware check unavailable. CPU FP64 is included.'
echo 'As your normal user, run xtalrefine --device-info and xtalrefine --doctor.'
exit 0
