"""Decode VIC-II registers and the CIA2 bank into a readable state."""

MODES = {
    (0, 0, 0): "standard text", (0, 0, 1): "multicolour text",
    (0, 1, 0): "hires bitmap", (0, 1, 1): "multicolour bitmap",
    (1, 0, 0): "extended colour text",
}


def decode(regs, cia2_port_a, cia2_ddr_a=0x03):
    d011, d016, d018 = regs[0x11], regs[0x16], regs[0x18]
    ecm, bmm, mcm = d011 >> 6 & 1, d011 >> 5 & 1, d016 >> 4 & 1
    # Bank bits configured as input read high through the pull-ups.
    pins = (cia2_port_a | ~cia2_ddr_a) & 3
    bank = (3 - pins) * 0x4000
    sprites = []
    for i in range(8):
        sprites.append({
            "index": i,
            "enabled": bool(regs[0x15] >> i & 1),
            "x": regs[2 * i] | (regs[0x10] >> i & 1) << 8,
            "y": regs[2 * i + 1],
            "multicolour": bool(regs[0x1C] >> i & 1),
            "expand_x": bool(regs[0x1D] >> i & 1),
            "expand_y": bool(regs[0x17] >> i & 1),
            "behind_background": bool(regs[0x1B] >> i & 1),
            "colour": regs[0x27 + i] & 15,
        })
    return {
        "mode": MODES.get((ecm, bmm, mcm), "invalid"),
        "display_enabled": bool(d011 & 0x10),
        "rows": 25 if d011 & 8 else 24,
        "columns": 40 if d016 & 8 else 38,
        "scroll": [d016 & 7, d011 & 7],
        # Reading $D011/$D012 gives the current line, not the IRQ compare line.
        "current_raster": regs[0x12] | (d011 & 0x80) << 1,
        "irq_mask": regs[0x1A] & 15,
        "irq_flags": regs[0x19] & 0x8F,
        "bank": bank,
        "screen": bank + (d018 >> 4) * 0x400,
        "charset": bank + (d018 >> 1 & 7) * 0x800,
        "bitmap": bank + (d018 >> 3 & 1) * 0x2000,
        "border": regs[0x20] & 15,
        "background": [r & 15 for r in regs[0x21:0x25]],
        "sprites": sprites,
    }


def sprite_pointers(ram, screen):
    return [ram[(screen + 0x3F8 + i) & 0xFFFF] for i in range(8)]
