#!/usr/bin/env python3
"""SignalTap setup files for chip_pico. One set of probes, sampled with the chip clock (one sample = one chip clock = 25 ns), and a
trigger chosen by the caller. Probes: the 8 protocol pins (pad), the chip's 8 drive enables (uio_oe), the 4 management SPI wires,
uo_out[7:1] (IRQ and debug view / remapped outputs) and the HOLD and TRIG_IN inputs ui_hi[1:0].

    python make_stp.py                          # writes chip_pico.stp (trigger: rising edge of pad[0]), the file the build uses
    quartus_stp chip_pico --enable --signaltap --stp_file=chip_pico.stp   &&   quartus_sh --flow compile chip_pico
host/stap.py calls write_stp() to make files with other triggers; a basic trigger can be changed without a new build.
"""
import os

DEPTH = 16384
BUSES = {"pad": 8, "uio_oe": 8}
SINGLE = ["mgmt_cs_n", "mgmt_sclk", "mgmt_mosi", "mgmt_miso"] + [f"uo_out[{i}]" for i in range(1, 8)] + ["ui_hi[0]", "ui_hi[1]"]
NETS = [f"{b}[{i}]" for b, w in BUSES.items() for i in range(w)] + SINGLE
CLOCK = "clk40"
HERE = os.path.dirname(os.path.abspath(__file__))


def write_stp(path, trig_net="pad[0]", edge="rising edge", clock=CLOCK, sof="chip_pico.sof"):
    assert trig_net in NETS and edge in ("rising edge", "falling edge", "either edge", "high", "low")
    condition = f"'{trig_net}' == {edge}"

    def node(tag, name):
        i = NETS.index(name)
        level = f' level-0="{edge}"' if name == trig_net else ""
        return (f'<{tag} data_index="{i}" duplicate_name_allowed="false" is_data_input="true" is_node_valid="true" is_selected="false" '
                f'is_storage_input="true" is_trigger_input="true"{level} name="{name}" storage_index="{i}" tap_mode="classic" '
                f'trigger_index="{i}" type="unknown"/>')

    def view(tag, node_tag, bus_tag):
        out = [f"<{tag}>"]
        for b, w in BUSES.items():
            out.append(f'<{bus_tag} is_selected="false" level-0="alt_or" name="{b}[{w - 1}..0]" order="msb_to_lsb" radix="hex" state="expand" type="register">')
            out += [node(node_tag, f"{b}[{i}]") for i in range(w - 1, -1, -1)]
            out.append(f"</{bus_tag}>")
        out += [node(node_tag, n) for n in SINGLE]
        return "\n".join(out + [f"</{tag}>"])

    wires = "\n".join(f'<wire name="{n}" tap_mode="classic"/>' for n in NETS)
    vecs = "\n".join(f"<{v}>\n{wires}\n</{v}>" for v in ("trigger_input_vec", "data_input_vec", "storage_qualifier_input_vec"))
    ones = "1" * len(NETS)
    level = '<storage_qualifier_level type="basic"><power_up></power_up><op_node/></storage_qualifier_level>'
    text = f"""<session jtag_chain="USB-Blaster [USB-0]" jtag_device="@1: 10CL025(Y|Z)/EP3C25/EP4CE22 (0x020F30DD)" sof_file="{sof}">
<display_tree gui_logging_enabled="0">
<display_branch instance="auto_signaltap_0" signal_set="USE_GLOBAL_TEMP" trigger="USE_GLOBAL_TEMP"/>
</display_tree>
<global_info>
<single attribute="active instance" value="0"/>
<single attribute="lock mode" value="0"/>
</global_info>
<instance enabled="true" entity_name="sld_signaltap" is_auto_node="yes" name="auto_signaltap_0" source_file="sld_signaltap.vhd">
<node_ip_info instance_id="0" mfg_id="110" node_id="0" version="6"/>
<position_info><single attribute="active tab" value="1"/></position_info>
<signal_set global_temp="1" name="chip_set">
<clock name="{clock}" polarity="posedge" tap_mode="classic"/>
<config pipeline_level="0" ram_type="AUTO" reserved_data_nodes="0" reserved_storage_qualifier_nodes="0" reserved_trigger_nodes="0" sample_depth="{DEPTH}" trigger_in_enable="no" trigger_out_enable="no"/>
<top_entity/>
<signal_vec>
{vecs}
</signal_vec>
<presentation>
{view("unified_setup_data_view", "node", "node")}
{view("data_view", "net", "bus")}
{view("setup_view", "net", "bus")}
<trigger_in_editor/>
<trigger_out_editor/>
</presentation>
<trigger attribute_mem_mode="false" gap_record="true" global_temp="1" name="t" position="pre" power_up_trigger_mode="false" record_data_gap="true" segment_size="{DEPTH}" storage_mode="off" storage_qualifier_disabled="no" storage_qualifier_port_is_pin="true" storage_qualifier_port_name="auto_stp_external_storage_qualifier" storage_qualifier_port_tap_mode="classic" trigger_type="circular">
<power_up_trigger position="pre" storage_qualifier_disabled="no"/>
<events use_custom_flow_control="no">
<level enabled="yes" name="condition1" type="basic">{condition}
<power_up enabled="yes"></power_up>
<op_node/>
</level>
</events>
<storage_qualifier_events>
<transitional>{ones}<pwr_up_transitional>{ones}</pwr_up_transitional></transitional>
{level}
{level}
{level}
</storage_qualifier_events>
</trigger>
</signal_set>
</instance>
<mnemonics/>
<static_plugin_mnemonics/>
</session>
"""
    with open(path, "w", newline="\n") as f:
        f.write(text)


if __name__ == "__main__":
    write_stp(os.path.join(HERE, "chip_pico.stp"))
    print(f"wrote chip_pico.stp: {len(NETS)} probes, {DEPTH} samples at 25 ns = {DEPTH * 25 / 1000:.1f} us")
