#!/usr/bin/env python3
"""PowerSpec Ultra F407 USB updater. Run from the laser checkout on the Pi."""
import argparse
import contextlib
import fcntl
import os
from pathlib import Path
import re
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time
import tty

USB = Path('/sys/bus/usb/devices')
DFU = '0483:df11'
GRBL = '0483:5740'
CONFIG = Path('/etc/default/powerspec')


def branded_device(serial_number):
    require(re.fullmatch('[a-fA-F0-9]{12}', serial_number), 'Unexpected USB serial number')
    return Path('/dev/serial/by-id') / ('usb-PowerSpec_Ultra_Laser_GRBL_' + serial_number + '-if00')


def resolve_device(name):
    if Path(name).exists():
        return name
    old = re.fullmatch(r'/dev/serial/by-id/usb-STMicroelectronics_STM32_Virtual_ComPort_([A-Fa-f0-9]{12})-if00', name)
    if old and branded_device(old[1]).exists():
        return str(branded_device(old[1]))
    return name

NAMES = {'standard': 'PowerSpec Ultra v0.1', 'fan2': 'PowerSpec Ultra v0.6.1 FAN2 bench'}
ADMIN = [] if os.geteuid() == 0 else ['sudo']


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def run(*args, capture=False, **kw):
    return subprocess.run(args, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None, **kw).stdout


def usb_id(node):
    try:
        return ':'.join((node / x).read_text().strip() for x in ('idVendor', 'idProduct'))
    except OSError:
        return ''


def port(device):
    name = Path(device).resolve(strict=True).name
    require(re.fullmatch('ttyACM[0-9]+', name), 'Expected a USB ACM serial port')
    return next((p.name for p in (Path('/sys/class/tty') / name).resolve().parents
                 if usb_id(p)), None)


def wait_for(fn, message, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(.2)
    raise RuntimeError(message)


@contextlib.contextmanager
def serial(device, klipper=False):
    with open(device, 'r+b', buffering=0) as stream:
        fd = stream.fileno()
        deadline = time.monotonic() + 4
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RuntimeError(f'Serial lock busy on {device}. Check sudo fuser -v {device}') from None
                time.sleep(.1)
        tty.setraw(fd)
        attrs = termios.tcgetattr(fd)
        attrs[4] = attrs[5] = termios.B1200 if klipper else termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        if not klipper:
            fcntl.ioctl(fd, termios.TIOCMBIS, struct.pack("I", termios.TIOCM_DTR))
            time.sleep(.4)
        termios.tcflush(fd, termios.TCIFLUSH)
        yield fd


def query(fd, command, pattern):
    require(os.write(fd, command) == len(command), 'Short serial write')
    data = b''
    end = time.monotonic() + 4
    while time.monotonic() < end and len(data) < 65536:
        if not select.select([fd], [], [], .2)[0]:
            continue
        chunk = os.read(fd, 4096)
        require(chunk, 'Board disconnected')
        data += chunk
        if re.search(pattern, data):
            return data.decode('ascii', 'replace')
    raise RuntimeError(f'No valid grblHAL reply to {command!r}. Received {data[-400:]!r}')


def identify(fd):
    info = query(fd, b'$I+\n', rb'(?m)^ok\r?\n')
    boards = re.findall(r'\[BOARD:([^\]]+)\]', info)
    require(len(boards) == 1 and boards[0] in NAMES.values(), 'Unknown board ' + str(boards))
    return next(k for k, v in NAMES.items() if v == boards[0])


def idle(fd):
    reply = query(fd, b'\x87', rb'<[^>]+>')
    report = re.search('<([^>]+)>', reply)[1]
    require(report.split('|')[0] in ('Idle', 'Alarm') and
            not re.search(r'\|A:[^|]*[SC]', report), 'Board busy or output active: ' + report)


def build(folder, variant):
    run('make', '-j4', 'OUT=' + str(folder), 'FAN2_BENCH=' + str(int(variant == 'fan2')))
    files = list(folder.glob('*.bin'))
    require(len(files) == 1, 'Expected one fresh binary')
    image = files[0].read_bytes()
    require(0x8000 < len(image) <= 0x100000, 'Unexpected image length')
    sp, reset = struct.unpack_from('<II', image)
    require(sp == 0x20020000 and reset & 1 and 0x08008000 <= reset < 0x08000000 + len(image)
            and not any(image[0x4000:0x8000]) and NAMES[variant].encode() in image
            and b'Ultra Laser GRBL\0' in image and b'PowerSpec\0' in image,
            'Image does not match PowerSpec flash layout or requested board')
    return image


def program(folder, path, image, converting):
    def dfu(*args):
        require(usb_id(USB / path) == DFU, 'DFU device disappeared')
        run(*ADMIN, 'dfu-util', '-p', path, '-d', DFU, '-a', '0', *args, timeout=180)

    def read(address, size, name):
        dest = folder / name
        dfu('-s', f'{address:#x}:{size}', '-U', str(dest))
        if not os.access(dest, os.R_OK):
            run(*ADMIN, 'chown', str(os.getuid()), str(dest))
        data = dest.read_bytes()
        require(len(data) == size, 'Incomplete readback')
        return data

    if converting:
        original = read(0x08000000, 1048576, 'original')
        backup = Path.home() / time.strftime('powerspec-before-laser-%Y%m%d-%H%M%S.bin')
        with backup.open('xb') as f:
            f.write(original)
            f.flush()
            os.fsync(f.fileno())
        require(backup.read_bytes() == original, 'Backup verification failed')
        print('Original firmware saved to', backup, flush=True)
    # Sector 1 holds grblHAL settings. Only initialize it on first conversion.
    offset = 0x4000 if converting else 0x8000
    body = folder / 'application.bin'
    body.write_bytes(image[offset:])
    address = 0x08000000 + offset
    dfu('-s', hex(address), '-D', str(body))
    require(read(address, len(image)-offset, 'verify') == image[offset:],
            'Application verification failed. Board left in DFU.')
    vectors = folder / 'vectors.bin'
    vectors.write_bytes(image[:0x4000])
    dfu('-s', '0x08000000:leave', '-D', str(vectors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('device', nargs='?', help='USB serial path, defaults to /etc/default/powerspec')
    parser.add_argument('--variant', choices=NAMES, help='default: retain installed laser variant')
    parser.add_argument('--no-pull', action='store_true', help='build local checkout')
    parser.add_argument('--build-only', action='store_true', help='skip USB and services')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--from-klipper', action='store_true', help='replace direct-flash Klipper, requires explicit device')
    mode.add_argument('--dfu', metavar='BUS-PORT', help='already in DFU, e.g. 1-1.2, requires --variant')
    args = parser.parse_args()
    require(not args.from_klipper or args.device, 'Specify the Klipper USB device')
    require(not args.dfu or (not args.device and args.variant and re.fullmatch(r'\d+-\d+(?:\.\d+)*', args.dfu)),
            'Use --dfu BUS-PORT --variant standard|fan2')
    if not Path('powerspec.h').is_file():
        os.chdir(Path(__file__).resolve().parent.parent)
    require(Path('powerspec.h').is_file() and Path('STM32F407VGTX_FLASH.ld').is_file(),
            'Run from the PowerSpec Laser repository root')
    with tempfile.TemporaryDirectory(prefix='powerspec-') as tmp:
        folder = Path(tmp)
        if not args.no_pull:
            run('git', 'pull', '--ff-only')
        if args.build_only:
            image = build(folder, args.variant or 'standard')
            print('Build validated:', len(image), 'bytes')
            return
        for tool in ['dfu-util', 'systemctl', *ADMIN]:
            require(shutil.which(tool), 'Missing ' + tool)
        if ADMIN:
            run('sudo', '-v')
        device = args.device
        if not device and not args.dfu:
            config = CONFIG
            if config.exists():
                device = re.search(r'(?m)^DEVICE=(\S+)$', config.read_text())
                device = device[1] if device else None
            if not device:
                candidates = [p for p in Path('/dev').glob('ttyACM*') if usb_id(USB / port(p)) == GRBL]
                require(len(candidates) == 1, 'Specify the PowerSpec USB serial path')
                device = str(candidates[0])
        if device:
            device = resolve_device(device)
        path = args.dfu or port(device)
        require(path, 'Cannot locate physical USB port')
        expected = DFU if args.dfu else '1d50:614e' if args.from_klipper else GRBL
        require(usb_id(USB / path) == expected, 'Wrong USB identity for selected mode')
        previous = None
        if not args.dfu and not args.from_klipper:
            previous = (USB / path / 'serial').read_text().strip()
            branded_device(previous)
        service = 'klipper.service' if args.from_klipper else 'powerspec.service'
        # A restarting Cage session can activate powerspec.service via Wants=.
        # Stop both in one transaction so systemd orders the shutdown.
        listing = run('systemctl', 'list-units', '--no-legend', '--plain', '--no-pager',
                      '--state=active,activating,reloading', service, 'powerspec-screen@*.service',
                      capture=True)
        names = [line.split()[0] for line in listing.splitlines() if line.strip()]
        screens = [n for n in names if n.startswith('powerspec-screen@') and n.endswith('.service')]
        units = ([service] if service in names else []) + screens
        entered = False
        converted = False
        try:
            if units:
                print('Pausing', *units, flush=True)
                run(*ADMIN, 'systemctl', 'stop', *units)
            entered = bool(args.dfu)
            variant = args.variant
            normal = not args.dfu and not args.from_klipper
            # Keep the same open file description and flock through make.
            with (serial(device) if normal else contextlib.nullcontext()) as fd:
                if normal:
                    idle(fd)
                    current = identify(fd)
                    variant = variant or current
                variant = variant or 'standard'
                print('Building', NAMES[variant], flush=True)
                image = build(folder, variant)
                if not args.dfu:
                    require(port(device) == path and usb_id(USB / path) == expected, 'USB device changed')
                if normal:
                    require(identify(fd) == current, 'Board changed')
                    idle(fd)
                    require(os.write(fd, b'$DFU\n') == 5, 'Incomplete DFU request')
                    entered = True
                elif args.from_klipper:
                    with serial(device, True) as klipper_fd:
                        dtr = struct.pack('I', termios.TIOCM_DTR)
                        fcntl.ioctl(klipper_fd, termios.TIOCMBIS, dtr)
                        time.sleep(.1)
                        entered = True
                        fcntl.ioctl(klipper_fd, termios.TIOCMBIC, dtr)
            print('Waiting for DFU on USB', path, flush=True)
            wait_for(lambda: usb_id(USB / path) == DFU, 'DFU timeout. Nothing flashed.')
            time.sleep(.6)
            program(folder, path, image, args.from_klipper)

            def reconnected():
                if usb_id(USB / path) == GRBL:
                    for p in Path('/dev').glob('ttyACM*'):
                        if port(p) == path:
                            return str(p)
            new = wait_for(reconnected, 'No USB serial port after flash')
            time.sleep(1)
            with serial(new) as fd:
                require(identify(fd) == variant, 'Post-flash identity mismatch')
            number = (USB / path / 'serial').read_text().strip()
            require(previous is None or previous == number, 'MCU serial changed')
            stable = branded_device(number)
            wait_for(lambda: stable.exists() and stable.resolve() == Path(new),
                     'Missing USB link: ' + str(stable))
            new = str(stable)
            if not args.from_klipper and CONFIG.exists():
                old = CONFIG.read_text().strip()
                legacy = '/dev/serial/by-id/usb-STMicroelectronics_STM32_Virtual_ComPort_' + number + '-if00'
                if old in ('DEVICE=' + legacy, 'DEVICE=' + str(device), 'DEVICE=' + str(stable.resolve())):
                    if old != 'DEVICE=' + new:
                        updated = folder / 'powerspec.conf'
                        updated.write_text('DEVICE=' + new + '\n')
                        run(*ADMIN, 'install', '-m644', str(updated), str(CONFIG))
                        print('Updated service USB path:', new)
            converted = args.from_klipper
            entered = False
            print('Verified', NAMES[variant], 'on', new)
            if args.from_klipper:
                print('Klipper left stopped. Install the laser service: sudo ./controller/install.sh', new)
        finally:
            if entered:
                if units:
                    print('Left stopped pending recovery:', *units)
            else:
                restore = screens if converted else units
                if restore:
                    print('Restoring', *restore, flush=True)
                    run(*ADMIN, 'systemctl', 'start', *restore)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit('Update failed: ' + str(exc))
