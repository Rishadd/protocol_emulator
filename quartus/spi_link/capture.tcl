# One SignalTap acquisition from the command line (close or idle the SignalTap GUI first):
#   quartus_stp -t capture.tcl            -> capture.csv
open_session -name spi_link.stp
if {[catch {
    run -instance auto_signaltap_0 -signal_set spi_set -trigger cs_fall -data_log log_cli -timeout 20
    export_data_log -instance auto_signaltap_0 -signal_set spi_set -trigger cs_fall -data_log log_cli -filename capture.csv -format csv
} err]} { puts "CAPTURE FAILED: $err" }
close_session
