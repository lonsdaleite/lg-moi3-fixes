"""Empty-route guard and optional crash counter for the matching simplenav binary."""
import struct

PATH = b'/data/simplenav-fix.count\0'


def movz(r, v, sh=0): return 0xD2800000 | (sh // 16) << 21 | v << 5 | r
def movk(r, v, sh): return 0xF2800000 | (sh // 16) << 21 | v << 5 | r
def mov(d, s): return 0xAA0003E0 | s << 16 | d
SVC = 0xD4000001
MOV_X1_SP = 0x910003E1


def cave(start, resume):
    # x0-x17 are free here: the next instructions of the function are "mov x0, x24" and a call.
    code = [
        0xD10083FF,                                        # sub sp, sp, #32
        movz(0, 0), MOV_X1_SP, movz(8, 113), SVC,          # clock_gettime(CLOCK_REALTIME, sp)
        0x92800C60,                                        # mov x0, #-100 (AT_FDCWD)
        None,                                              # adr x1, PATH
        movz(2, 0x8C01), movk(2, 0x8, 16),                 # WRONLY|APPEND|NONBLOCK|NOFOLLOW|CLOEXEC
        movz(8, 56), SVC,                                  # openat; the mode is only read when creating
        None,                                              # tbnz w0, #31, out
        mov(9, 0),                                         # fd
        movz(1, 0), movz(2, 2), movz(8, 62), SVC,          # lseek(fd, 0, SEEK_END)
        0xD350FC00,                                        # lsr x0, x0, #16
        None,                                              # cbnz x0, close
        mov(0, 9), MOV_X1_SP, movz(2, 8), movz(8, 64), SVC,  # write(fd, sp, 8)
        mov(0, 9), movz(8, 57), SVC,                       # close: close(fd)
        0x910083FF,                                        # out: add sp, sp, #32
        None,                                              # b resume
    ]
    n = len(code)
    at = lambda k: start + 4 * k
    path, out, close = at(n), n - 2, n - 5
    d = path - at(6)
    code[6] = 0x10000000 | (d & 3) << 29 | (d >> 2) << 5 | 1
    code[11] = 0x37F80000 | (out - 11) << 5
    code[18] = 0xB5000000 | (close - 18) << 5
    assert code.count(None) == 1
    code[n - 1] = 0x14000000 | ((resume - at(n - 1)) >> 2) & 0x3FFFFFF
    blob = struct.pack('<%dI' % n, *code) + PATH
    blob += b'\0' * (-len(blob) % 8)
    return blob


def changes(site, original, start, resume):
    """Write the counter before the branch. Restore in reverse order."""
    blob = cave(start, resume)
    # Stay within the last mapped 4 KiB page of the executable segment.
    if (start & 0xfff) + len(blob) > 4096:
        raise ValueError('Counter crosses page boundary')
    jump = 0xB4000000 | (((start - (site + 4)) >> 2) & 0x7FFFF) << 5
    return ((start, b'\0' * len(blob), blob),
            (site, struct.pack('<2I', *original), struct.pack('<2I', 0xF94196A0, jump)))


# In each layout x21 is the context, +0x328 is the element count, and
# resume begins the existing read-lock cleanup. Only the log call is replaced.
LAYOUT_1988_1989 = changes(0x202F4, (0x9122C320, 0x97FFCBBE), 0x3DF70, 0x20314)
LAYOUT_1940_1969 = changes(0x2075C, (0x91312320, 0x97FFCAC4), 0x3EF70, 0x20778)
VARIANTS = (
    # MU1989
    ('b30a3180126b618a23ee2069d681b5f1b957ca1d95824ef7ec63d39c7f89795a',
     '8804a66fb365e6a8fbc8672cc3b99905f6d5edfb6260d3f98b2085746d385ff8',
     LAYOUT_1988_1989),
    # MU1988
    ('f75f8f1926d88e5945e25556a3af661367e31bbb07d6c2611b8ccb773b5cb1cd',
     '834fba2efd5e8e93e68414447518d1291ec4cc848fb404453f4b230ab5414425',
     LAYOUT_1988_1989),
    # MU1969
    ('85d6aa341e11cca449d7d2582d228f8a25ce476627117d7b0ea388533b85150e',
     '427210556313f30b61a27b63e39990fa94131cfe173879822278371a88231615',
     LAYOUT_1940_1969),
    # MU1940
    ('925fe647edd907f6efda22a3920f46857e2cdfc114386ec9afc76b6074742db6',
     '1965ee420c69ea0d251950b274de76183c38faf170af6f01af170ff229d065c7',
     LAYOUT_1940_1969),
)
