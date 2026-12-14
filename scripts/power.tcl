# power report with real switching activity. env: LIB ODB SDC SPEF VCD
read_db $::env(ODB)
read_liberty $::env(LIB)
read_sdc $::env(SDC)
if {[info exists ::env(SPEF)] && $::env(SPEF) ne ""} { read_spef $::env(SPEF) }
read_vcd -scope tb_power/dut $::env(VCD)
report_power
