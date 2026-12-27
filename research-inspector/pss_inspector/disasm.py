"""6502 disassembler for documented opcodes; everything else becomes .byte."""

SIZES = {"imp": 1, "acc": 1, "imm": 2, "zp": 2, "zpx": 2, "zpy": 2, "izx": 2,
         "izy": 2, "rel": 2, "abs": 3, "abx": 3, "aby": 3, "ind": 3}
FORMAT = {"imp": "", "acc": "A", "imm": "#$%02X", "zp": "$%02X", "zpx": "$%02X,X",
          "zpy": "$%02X,Y", "izx": "($%02X,X)", "izy": "($%02X),Y", "rel": "$%04X",
          "abs": "$%04X", "abx": "$%04X,X", "aby": "$%04X,Y", "ind": "($%04X)"}

OPCODES = {}


def _fill():
    for base, name in zip(range(0, 256, 32), "ORA AND EOR ADC STA LDA CMP SBC".split()):
        for off, mode in ((1, "izx"), (5, "zp"), (9, "imm"), (13, "abs"),
                          (17, "izy"), (21, "zpx"), (25, "aby"), (29, "abx")):
            OPCODES[base + off] = (name, mode)
    del OPCODES[0x89]
    for base, name in ((0, "ASL"), (32, "ROL"), (64, "LSR"), (96, "ROR"), (192, "DEC"), (224, "INC")):
        for off, mode in ((6, "zp"), (14, "abs"), (22, "zpx"), (30, "abx")):
            OPCODES[base + off] = (name, mode)
        if base < 128:
            OPCODES[base + 10] = (name, "acc")
    single = """00 BRK imp,08 PHP imp,18 CLC imp,28 PLP imp,38 SEC imp,40 RTI imp,48 PHA imp,
    58 CLI imp,60 RTS imp,68 PLA imp,78 SEI imp,88 DEY imp,8A TXA imp,98 TYA imp,9A TXS imp,
    A8 TAY imp,AA TAX imp,B8 CLV imp,BA TSX imp,C8 INY imp,CA DEX imp,D8 CLD imp,E8 INX imp,
    EA NOP imp,F8 SED imp,10 BPL rel,30 BMI rel,50 BVC rel,70 BVS rel,90 BCC rel,B0 BCS rel,
    D0 BNE rel,F0 BEQ rel,20 JSR abs,4C JMP abs,6C JMP ind,24 BIT zp,2C BIT abs,
    84 STY zp,8C STY abs,94 STY zpx,86 STX zp,8E STX abs,96 STX zpy,
    A0 LDY imm,A4 LDY zp,AC LDY abs,B4 LDY zpx,BC LDY abx,
    A2 LDX imm,A6 LDX zp,AE LDX abs,B6 LDX zpy,BE LDX aby,
    C0 CPY imm,C4 CPY zp,CC CPY abs,E0 CPX imm,E4 CPX zp,EC CPX abs"""
    for entry in single.replace("\n", "").split(","):
        code, name, mode = entry.split()
        OPCODES[int(code, 16)] = (name, mode)


_fill()


def decode(memory, address):
    """Decode one instruction; ``memory`` is indexable by absolute address."""
    opcode = memory[address & 0xFFFF]
    name, mode = OPCODES.get(opcode, (".byte", None))
    if mode is None:
        return {"address": address, "size": 1, "mnemonic": name, "mode": None,
                "operand": opcode, "text": ".byte $%02X" % opcode}
    size = SIZES[mode]
    operand = None
    if size == 2:
        operand = memory[(address + 1) & 0xFFFF]
        if mode == "rel":
            operand = (address + 2 + operand - (256 if operand > 127 else 0)) & 0xFFFF
    elif size == 3:
        operand = memory[(address + 1) & 0xFFFF] | memory[(address + 2) & 0xFFFF] << 8
    shown = FORMAT[mode] % operand if operand is not None else FORMAT[mode]
    return {"address": address, "size": size, "mnemonic": name, "mode": mode,
            "operand": operand, "text": (name + " " + shown).strip()}


def disassemble(memory, start, end):
    address = start
    while address <= end:
        ins = decode(memory, address)
        yield ins
        address += ins["size"]


def listing(memory, start, end):
    for ins in disassemble(memory, start, end):
        raw = " ".join("%02X" % memory[(ins["address"] + i) & 0xFFFF] for i in range(ins["size"]))
        yield "%04X  %-8s  %s" % (ins["address"], raw, ins["text"])
