"""Convert SAL altitude to GGA metres on both the GNSS and DR paths."""
import struct

STOCK = 'ee8113e636e4465aabb482606ae2470d6746de6e73c1ca3e65d065a8e3cdfc0d'
FIXED = '9ea68324bebb7fd4e98b95e9a94fb6aa07b1539c0cabcee0ca7ab48c41cff7ab'


def changes():
    old = struct.pack('<d', 100.0)
    new = struct.pack('<d', 1000.0)
    return [(pos + 5, old[5:7], new[5:7]) for pos in (0x271520, 0x271760)]
