"""Create a standalone USB tree. Uses only the verified carrier files from a local ZIP."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
TARGETS = ('all', 'simplenav', 'carplay', 'reconnect', 'menu')
MODULES = ('installer', 'simplenav', 'carplay', 'launcher', 'reconnect', 'mute_guard', 'menu', 'menu_priority')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def assemble(archive, action, target='all'):
    if action not in ('install', 'restore', 'read') or target not in TARGETS:
        raise ValueError('Invalid action or target')
    files = {}
    with ZipFile(archive) as z:
        for row in (ROOT / 'carrier.sha256').read_text().splitlines():
            expected, name = row.split('  ', 1)
            if not name.startswith(('Data/', 'Meta/')) or '..' in name or '\\' in name:
                raise ValueError('Unsafe carrier path')
            data = z.read(name)
            if sha(data) != expected:
                raise ValueError('Carrier checksum mismatch: ' + name)
            files[name] = data
    if 'Meta/main.mnf' not in files or not any(n.startswith('Data/') for n in files):
        raise ValueError('Incomplete carrier')
    entry = (ROOT / 'src/fix_hw_partnumber.sh').read_bytes()
    for module in MODULES:
        data = (ROOT / 'src' / (module + '.py')).read_bytes()
        token = ('@%s@' % module.upper()).encode('ascii')
        if b'\r' in entry + data or entry.count(token) != 1:
            raise ValueError('Check template and LF line endings')
        files['MOI3-FIXES/' + module + '.py'] = data
        entry = entry.replace(token, sha(data).encode('ascii'))
    files['fix_hw_partnumber.sh'] = entry
    selection = action if target == 'all' else action + ' ' + target
    files['MOI3-FIXES/action.txt'] = (selection + '\n').encode('ascii')
    return files


def build(archive, dest, action, target='all'):
    files = assemble(archive, action, target)
    manifest = ''.join('%s  %s\n' % (sha(files[n]), n) for n in sorted(files)).encode('ascii')
    dest = Path(dest)
    sums = dest.with_name(dest.name + '.sha256')
    if dest.exists() or dest.is_symlink() or sums.exists() or sums.is_symlink():
        raise FileExistsError('Use a new output path: ' + str(dest))
    dest.mkdir(parents=True)
    for name, data in files.items():
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(data)
        if path.read_bytes() != data:
            raise IOError('Readback failed: ' + name)
    with sums.open('xb') as f:
        f.write(manifest)
    return sums


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('action', choices=['read', 'install', 'restore'])
    parser.add_argument('--target', choices=TARGETS, default='all')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    folder = args.action if args.target == 'all' else args.action + '-' + args.target
    print(build(args.archive, args.out or ROOT / 'build' / folder, args.action, args.target))
