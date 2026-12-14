#!/usr/bin/env bash
# Run OpenLane in the ~/openlane2 nix-shell, blocking suspend while it runs.
#   scripts/ol_run.sh <tag> <config>                                  fresh run
#   scripts/ol_run.sh <tag> <config> <Step.Id> <last good step dir>   resume a killed run
# e.g. scripts/ol_run.sh dense_base openlane/config_dense_base.json KLayout.DRC 63-magic-drc
cd ~/openlane2
if [ -n "$3" ]; then
  ARGS="--run-tag $1 --from $3 --with-initial-state openlane/runs/$1/$4/state_out.json $2"
else
  ARGS="--run-tag $1 $2"
fi
exec systemd-inhibit --what=sleep:idle --why="openlane $1" \
  nix-shell --run "cd ~/Documents/sparse_sa && openlane $ARGS"
