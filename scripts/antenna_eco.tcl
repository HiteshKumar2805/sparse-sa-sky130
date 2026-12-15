# Post-detailed-route antenna ECO (same loop as OpenROAD-flow-scripts' detail_route.tcl).
# OpenLane repairs antennas on the global route only; the detailed routes can still violate.
# On the routed design: check antennas on the real wires, insert diodes at the violating pins
# (repair_antennas legalizes them and updates the routing guides), then detailed-route again
# incrementally (only the changed nets are re-routed; all other wiring stays as it is).
# Repeats up to ANTENNA_ECO_ITERS times. scripts/antenna_eco.sh then resumes OpenLane after
# detailed routing, so extraction, STA, DRC, LVS and GDS are OpenLane's own signoff.
# Sourced with OpenLane's environment of the detailed-routing step (scripts/antenna_eco.py).
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
read_current_odb

set_thread_count $::env(DRT_THREADS)
set min_layer $::env(RT_MIN_LAYER)
if { [info exists ::env(DRT_MIN_LAYER)] } { set min_layer $::env(DRT_MIN_LAYER) }
set max_layer $::env(RT_MAX_LAYER)
if { [info exists ::env(DRT_MAX_LAYER)] } { set max_layer $::env(DRT_MAX_LAYER) }
set iters 5
if { [info exists ::env(ANTENNA_ECO_ITERS)] } { set iters $::env(ANTENNA_ECO_ITERS) }
set diode [lindex [split $::env(DIODE_CELL) "/"] 0]

set i 0
set n [check_antennas]
puts "ANTENNA_ECO iter 0: $n net violations"
while { $n > 0 && $i < $iters } {
    incr i
    repair_antennas $diode -iterations 1
    detailed_route\
        -bottom_routing_layer $min_layer\
        -top_routing_layer $max_layer\
        -output_drc $::env(STEP_DIR)/$::env(DESIGN_NAME).drc\
        -droute_end_iter $::env(DRT_OPT_ITERS)\
        -or_seed 42\
        -verbose 1
    set n [check_antennas]
    puts "ANTENNA_ECO iter $i: $n net violations"
}
write_views
