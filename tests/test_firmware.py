"""Firmware ölçüm scriptinin QEMU gerektirmeyen parçaları."""

from scripts import measure_firmware as mf

MAP = """Discarded input sections

 .text.unused   0x00000000      0x999 build/x/obj/sign.c.o

Linker script and memory map

 .text.sign     0x00000100       0x20 build/x/obj/sign.c.o
 .text.very_long_function_name
                0x00000120       0x10 build/x/obj/poly.c.o
 .rodata.table  0x00000130        0x8 build/x/obj/poly.c.o
 .text.main     0x00000140      0x500 /tmp/ccAbc.o
 .text.memcpy   0x00000640       0x40 build/libc.o
 .data.state    0x20000000        0x4 build/x/obj/sign.c.o
 .bss.buffer    0x20000004       0x64 build/x/obj/sign.c.o
"""


def test_map_counts_only_the_algorithm():
    # flash: 0x20 + 0x10 + 0x8 + .data 0x4 = 60; RAM: 0x4 + 0x64 = 104
    assert mf.read_map(MAP) == (60, 104)


def test_receiver_ram_by_hand():
    # 10 x 32 + 666 = 986 byte mesaj, 11 parça -> 2 byte bit dizisi; paket 13 + 98
    r = mf.receiver_ram(3000, 0, 666, 897, 10, 32)
    assert (r["fragments"], r["reassembly_bytes"], r["packet_bytes"]) == (11, 988, 111)
    assert r["total_bytes"] == 3000 + 988 + 111
    assert r["total_with_public_key_bytes"] == r["total_bytes"] + 897
