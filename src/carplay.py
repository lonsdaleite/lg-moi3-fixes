"""Convert SAL altitude to GGA metres on both the GNSS and DR paths."""
import struct


def changes(gnss, dr):
    old = struct.pack('<d', 100.0)
    new = struct.pack('<d', 1000.0)
    return tuple((pos + 5, old[5:7], new[5:7]) for pos in (gnss, dr))


# Factory SHA-256, corrected SHA-256, ordered changes. MU labels are for reference.
VARIANTS = (
    # MU1989
    ('ee8113e636e4465aabb482606ae2470d6746de6e73c1ca3e65d065a8e3cdfc0d',
     '9ea68324bebb7fd4e98b95e9a94fb6aa07b1539c0cabcee0ca7ab48c41cff7ab',
     changes(0x271520, 0x271760)),
    # MU1988
    ('415911e408de71d388e7fac65d7cb409cff991de574c2bbf8d9be89aaa2e4181',
     '46ebdf23d913c43fce91ae8599963b1c3eb709be391a4c47d857862b20252bf3',
     changes(0x271520, 0x271760)),
    # MU1969
    ('a72282b3c7bd9330b9496871aacb51667ecb1d4a2cf086fc46fb838cefdb4b72',
     '82f6b0b8ca45ae8a0ddc8ee7c9301775cec28e347075cea11c926e8638824839',
     changes(0x271388, 0x2715C8)),
    # MU1940
    ('796a7f7e4461010c2ff347838686af11c78132d24707d92515d321e1c9e5e37c',
     'ab4dd4190f548005b2382ca47eab6a9d9bd345b0fcf31b86bed96c1adc70db8d',
     changes(0x271288, 0x2714C8)),
)
