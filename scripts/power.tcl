# power report with real switching activity. env: LIB ODB SDC SPEF VCD [IRDIR]
read_db $::env(ODB)
read_liberty $::env(LIB)
read_sdc $::env(SDC)
if {[info exists ::env(SPEF)] && $::env(SPEF) ne ""} { read_spef $::env(SPEF) }
set scope tb_power/dut
if {[info exists ::env(SCOPE)] && $::env(SCOPE) ne ""} { set scope $::env(SCOPE) }
read_vcd -scope $scope $::env(VCD)
report_power

# static IR drop and electromigration currents of the power grid, with each instance's power
# taken from the activity above (OpenLane's own IR-drop step is vectorless)
if {[info exists ::env(IRDIR)] && $::env(IRDIR) ne ""} {
    set_pdnsim_net_voltage -net VPWR -voltage 1.8
    set_pdnsim_net_voltage -net VGND -voltage 0
    foreach net {VPWR VGND} {
        analyze_power_grid -net $net -voltage_file $::env(IRDIR)/ir_$net.csv \
            -enable_em -em_outfile $::env(IRDIR)/em_$net.csv
    }
}
