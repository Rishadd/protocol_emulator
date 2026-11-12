import os
FONT = "DejaVu Sans, Verdana, Arial, sans-serif"
COL = {  # fill, stroke
    "op":   ("#fde8d0", "#c46a12"),
    "seq":  ("#fff3c4", "#b08a00"),
    "addr": ("#dbe8fb", "#2a5db0"),
    "data": ("#dff3e3", "#2f8a4a"),
    "rsv":  ("#eef1f4", "#7b8794"),
    "code": ("#fbdcdc", "#b03a3a"),
    "crc":  ("#ece0f7", "#7a4fb0"),
}
X0, W, H = 130, 68, 58
req = [(0, 1, "op", "op", "80/81/82"), (1, 1, "seq", "seq", "this cmd"), (2, 2, "addr", "address", "low, high"),
       (4, 4, "data", "payload", "low byte first"), (8, 2, "rsv", "reserved", "00 00"), (10, 2, "crc", "CRC-16", "high, low")]
rep = [(0, 1, "op", "STATUS", "4.3"), (1, 1, "seq", "last seq", "accepted"), (2, 1, "seq", "res. seq", "of result"), (3, 1, "code", "result", "code"),
       (4, 2, "addr", "address", "of result"), (6, 4, "data", "result data", "low byte first"), (10, 2, "crc", "CRC-16", "high, low")]

def text(x, y, s, size=11, weight="normal", fill="#1c2733", anchor="middle"):
    return f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{fill}">{s}</text>'

out = []
out.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 330" width="960" height="330"><title>Management frame v2: byte layout</title>')
out.append('<rect x="0.75" y="0.75" width="958.5" height="328.5" rx="12" fill="#ffffff" stroke="#c9d1d9" stroke-width="1.5"/>')
out.append(text(20, 28, "Frame v2: 12 bytes in each direction", 14, "bold", anchor="start"))
# byte numbers
out.append(text(X0 - 12, 62, "byte", 11, "bold", "#5c6670", "end"))
for i in range(12):
    cx = X0 + i * W + W / 2
    out.append(f'<rect x="{X0 + i * W}" y="46" width="{W}" height="22" fill="#f3f5f7" stroke="#c9d1d9" stroke-width="1"/>')
    out.append(text(cx, 62, str(i), 11, "bold", "#2b3a4a"))

def row(y, label, sub, fields):
    out.append(text(20, y + 24, label, 13, "bold", anchor="start"))
    out.append(text(20, y + 40, sub, 10, "normal", "#5c6670", "start"))
    for b, n, kind, name, detail in fields:
        fill, stroke = COL[kind]
        x, w = X0 + b * W, n * W
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{H}" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')
        out.append(text(x + w / 2, y + 25, name, 12, "bold"))
        out.append(text(x + w / 2, y + 42, detail, 10, "normal", "#3a4756"))

row(86, "Request", "host to chip (MOSI)", req)
row(176, "Reply", "chip to host (MISO)", rep)
# brackets for what the CRC covers
for y, ycb in ((86 + H + 4, 86 + H + 16), (176 + H + 4, 176 + H + 16)):
    xa, xb = X0 + 2, X0 + 10 * W - 2
    out.append(f'<path d="M{xa},{y} L{xa},{ycb} L{xb},{ycb} L{xb},{y}" fill="none" stroke="#7a4fb0" stroke-width="1.2"/>')
    out.append(text((xa + xb) / 2, ycb + 14, "the CRC-16 covers bytes 0 to 9", 10, "normal", "#7a4fb0"))
out.append(text(20, 300, "Fields of more than one byte are little endian (low byte first); the CRC is sent high byte first.", 11, "normal", "#5c6670", "start"))
out.append("</svg>")
open(r"C:\Data\protocol_emulator\docs\images\fig_frame_v2_bytes.svg", "w", encoding="utf-8", newline="\n").write("\n".join(out))
print("ok")
