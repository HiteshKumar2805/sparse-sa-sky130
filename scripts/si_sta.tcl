# Crosstalk (SI) bound for a final OpenLane netlist with OpenSTA.
# OpenSTA has no crosstalk-delay engine; this brackets it with the Miller factor of the coupling
# capacitors in the extracted SPEF (read_spef -coupling_reduction_factor):
#   setup: factor CC_LATE  (2 = every aggressor switches the opposite way) at the slow corner
#   hold : factor CC_EARLY (0 = every aggressor switches the same way)     at the fast corner
# env: LIB NL TOP SDC SPEF CC MODE(max|min) DERATE(percent)
read_liberty $::env(LIB)
read_verilog $::env(NL)
link_design $::env(TOP)
read_sdc $::env(SDC)
set d [expr {$::env(DERATE) / 100.0}]
set_timing_derate -early [expr {1 - $d}]
set_timing_derate -late  [expr {1 + $d}]
read_spef -coupling_reduction_factor $::env(CC) $::env(SPEF)
set ws [sta::worst_slack -$::env(MODE)]
set tns [sta::total_negative_slack -$::env(MODE)]
puts [format "SI_STA mode=%s cc=%s ws=%.4f tns=%.4f" $::env(MODE) $::env(CC) $ws $tns]
exit
