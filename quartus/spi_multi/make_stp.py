#!/usr/bin/env python3
"""Writes spi_multi.stp (SignalTap setup): sample clock clk_50M, 8K samples, trigger on the falling edge of spi_cs_n.
Overwrites any changes made to spi_multi.stp in the GUI.
    python make_stp.py
    quartus_stp spi_multi --enable --signaltap --stp_file=spi_multi.stp
    quartus_sh --flow compile spi_multi
"""
import os

DEPTH = 8192
SINGLE = ["spi_cs_n", "spi_sck", "spi_mosi", "spi_miso", "frame_bad"]
BUSES = {"rx_byte": 8, "tx_byte": 8, "byte_idx": 6, "last_len": 6}
NETS = SINGLE + [f"{b}[{i}]" for b, w in BUSES.items() for i in range(w)]


def node(tag, name):
    i = NETS.index(name)
    edge = ' level-0="falling edge"' if name == "spi_cs_n" else ""
    return (f'<{tag} data_index="{i}" duplicate_name_allowed="false" is_data_input="true" is_node_valid="true" is_selected="false" '
            f'is_storage_input="true" is_trigger_input="true"{edge} name="{name}" storage_index="{i}" tap_mode="classic" '
            f'trigger_index="{i}" type="unknown"/>')


def view(tag, node_tag, bus_tag):
    out = [f"<{tag}>"] + [node(node_tag, n) for n in SINGLE]
    for b, w in BUSES.items():
        out.append(f'<{bus_tag} is_selected="false" level-0="alt_or" name="{b}[{w - 1}..0]" order="msb_to_lsb" radix="hex" state="collapse" type="register">')
        out += [node(node_tag, f"{b}[{i}]") for i in range(w - 1, -1, -1)]
        out.append(f"</{bus_tag}>")
    return "\n".join(out + [f"</{tag}>"])


wires = "\n".join(f'<wire name="{n}" tap_mode="classic"/>' for n in NETS)
vecs = "\n".join(f"<{v}>\n{wires}\n</{v}>" for v in ("trigger_input_vec", "data_input_vec", "storage_qualifier_input_vec"))
ones = "1" * len(NETS)
level = '<storage_qualifier_level type="basic"><power_up></power_up><op_node/></storage_qualifier_level>'

stp = f"""<session jtag_chain="USB-Blaster [USB-0]" jtag_device="@1: 10CL025(Y|Z)/EP3C25/EP4CE22 (0x020F30DD)" sof_file="spi_multi.sof">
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
<signal_set global_temp="1" name="spi_set">
<clock name="clk_50M" polarity="posedge" tap_mode="classic"/>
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
<trigger attribute_mem_mode="false" gap_record="true" global_temp="1" name="cs_fall" position="pre" power_up_trigger_mode="false" record_data_gap="true" segment_size="{DEPTH}" storage_mode="off" storage_qualifier_disabled="no" storage_qualifier_port_is_pin="true" storage_qualifier_port_name="auto_stp_external_storage_qualifier" storage_qualifier_port_tap_mode="classic" trigger_type="circular">
<power_up_trigger position="pre" storage_qualifier_disabled="no"/>
<events use_custom_flow_control="no">
<level enabled="yes" name="condition1" type="basic">'spi_cs_n' == falling edge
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
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "spi_multi.stp"), "w", newline="\n") as f:
    f.write(stp)
print("wrote spi_multi.stp with", len(NETS), "nodes")
