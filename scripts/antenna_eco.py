#!/usr/bin/env python3
"""Post-detailed-route antenna repair as an OpenLane step (run in the OpenLane nix-shell).

usage: python3 scripts/antenna_eco.py <routing step dir> <output step dir>

The step is OpenLane's own OpenROAD.DetailedRouting with its script replaced by
scripts/antenna_eco.tcl (check antennas on the real routes -> insert diodes ->
incremental detailed routing, repeated until clean or ANTENNA_ECO_ITERS). It is loaded from the routing step's saved config.json and
state_out.json, so it sees exactly the environment OpenLane used. The repaired views and
state_out.json are written to <output step dir>; scripts/antenna_eco.sh then resumes the flow.
"""
import glob, json, os, sys

from openlane.common import Toolbox
from openlane.steps import OpenROAD

ECO_TCL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "antenna_eco.tcl")


def _union(*lists):
    seen, out = set(), []
    for lst in lists:
        for v in lst:
            if v.name not in seen:
                seen.add(v.name); out.append(v)
    return out


class PostRouteAntennaRepair(OpenROAD.DetailedRouting):
    id = "Custom.PostRouteAntennaRepair"
    name = "Post-route antenna repair"
    # diode insertion (repair_antennas) and incremental detailed routing
    config_vars = _union(OpenROAD.DetailedRouting.config_vars, OpenROAD.GlobalRouting.config_vars,
                         OpenROAD.RepairAntennas.config_vars, OpenROAD.DetailedPlacement.config_vars)

    def get_script_path(self):
        return ECO_TCL


def main():
    drt, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    os.makedirs(out, exist_ok=True)
    # the step-filtered configs of the routing, antenna-repair and placement steps of this run
    run = os.path.dirname(drt)
    cfg = {}
    for pat in ("*-openroad-detailedplacement", "*-openroad-globalrouting", "*-openroad-repairantennas",
                os.path.basename(drt)):
        for d in sorted(glob.glob(os.path.join(run, pat))):
            cfg.update(json.load(open(os.path.join(d, "config.json"))))
    cfg["meta"]["step"] = PostRouteAntennaRepair.id
    cfg["DRT_THREADS"] = int(os.environ.get("ECO_THREADS", "6"))   # leave half the CPU free
    merged = os.path.join(out, "config_in.json")
    json.dump(cfg, open(merged, "w"), indent=2)
    step = PostRouteAntennaRepair.load(config=merged,
                                       state_in=os.path.join(drt, "state_out.json"),
                                       pdk_root=os.environ.get("PDK_ROOT", os.path.expanduser("~/.volare")))
    state = step.start(toolbox=Toolbox(os.path.join(out, "toolbox_tmp")), step_dir=out)
    with open(os.path.join(out, "state_out.json"), "w") as f:
        f.write(state.dumps())
    print("ECO state:", os.path.join(out, "state_out.json"))


if __name__ == "__main__":
    main()
