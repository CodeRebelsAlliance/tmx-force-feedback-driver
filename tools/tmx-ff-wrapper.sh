#!/bin/sh
# Launch a game with the TMX constant-force direction shim.
#
# Use as a Steam launch option:
#   /path/to/tmx-ff-wrapper.sh %command%
#
# The shim only adjusts FF_CONSTANT directions; all other effects pass through.
# Set TMX_FF_SHIM_LOG to choose the log file (default: /tmp/tmx-ff-shim.log).

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "${TMX_FF_SHIM:-0}" = "1" ] && [ ! -e /tmp/tmx-ff-shim-disabled ]; then
    export LD_PRELOAD="$DIR/libtmxffshim.so${LD_PRELOAD:+:$LD_PRELOAD}"
    export TMX_FF_SHIM_LOG="${TMX_FF_SHIM_LOG:-/tmp/tmx-ff-shim.log}"
fi

exec "$@"
