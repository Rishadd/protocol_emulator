# SignalTap acquisitions from the command line while host/pico_spi_multi.py runs (SignalTap GUI closed or idle):
#   quartus_stp -t capture.tcl [count] [pause_ms]   -> capture_1.csv, capture_2.csv, ...
set count [expr {[llength $quartus(args)] ? [lindex $quartus(args) 0] : 1}]
set pause [expr {[llength $quartus(args)] > 1 ? [lindex $quartus(args) 1] : 0}]
open_session -name spi_multi.stp
for {set i 1} {$i <= $count} {incr i} {
    if {[catch {
        run -instance auto_signaltap_0 -signal_set spi_set -trigger cs_fall -data_log log_cli -timeout 30
        export_data_log -instance auto_signaltap_0 -signal_set spi_set -trigger cs_fall -data_log log_cli -filename capture_$i.csv -format csv
    } err]} { puts "CAPTURE $i FAILED: $err"; break }
    after $pause
}
close_session
