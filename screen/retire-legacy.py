"""Retire only the current user's PowerSpec Klipper virtual display."""
import os
from pathlib import Path
import pwd
import re
import signal
import subprocess
import time

USER = pwd.getpwuid(os.getuid()).pw_name
OLD = '/run/powerspec-screen/'
LAUNCHERS = ('/tools/powerspec-screen.sh', '/tools/powerspec-wayland.py')


def legacy(command):
    return any(marker in command for marker in LAUNCHERS) or (
        'wayvnc' in command and OLD in command)


def query(scope, *args):
    result = subprocess.run(['systemctl', *scope, *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ''


def retire(scope):
    # Include loaded and installed units, including separate user services.
    units = {'KlipperScreen.service'}
    for action in ('list-unit-files', 'list-units'):
        lines = query(scope, action, '--type=service', '--all', '--no-legend',
                      '--no-pager', '--plain').splitlines()
        for line in lines:
            fields = line.split()
            if fields and re.search('klipperscreen|powerspec|wayvnc|cage|virtual.screen', fields[0], re.I):
                units.add(fields[0])
    for unit in sorted(units):
        if not unit.endswith('.service') or unit.startswith(('-', 'powerspec-screen@')):
            continue
        if not scope and query(scope, 'show', unit, '-p', 'User', '--value') != USER:
            continue
        command = query(scope, 'show', unit, '-p', 'ExecStart', '--value')
        if not legacy(command):
            continue
        print('Retiring old PowerSpec display:', *scope, unit, flush=True)
        prefix = [] if scope else ['sudo']
        subprocess.run([*prefix, 'systemctl', *scope, 'disable', '--now', unit], check=True)
        if query(scope, 'is-active', unit) in ('active','activating','reloading'):
            raise SystemExit('Old display still running: ' + unit)


def leftover(proc):
    try:
        if proc.stat().st_uid != os.getuid():
            return False
        args = (proc/'cmdline').read_bytes().decode(errors='replace').strip('\0').split('\0')
        exe = Path(args[0]).name
        if exe not in ('cage','wayvnc','python','python3','bash','sh'):
            return False
        env = (proc/'environ').read_bytes().split(b'\0')
        if any(v.startswith(b'XDG_RUNTIME_DIR=/run/powerspec-laser-') for v in env):
            return False
        return (any(a.endswith(LAUNCHERS) for a in args) or
                (exe == 'wayvnc' and any(a.startswith(OLD) for a in args)) or
                (b'XDG_RUNTIME_DIR=/run/powerspec-screen' in env and
                 (exe in ('cage','wayvnc') or any(a.endswith('/KlipperScreen/screen.py') for a in args))))
    except OSError:
        return False


def main():
    retire([])
    retire(['--user'])
    # A separately launched legacy session may survive stopping the unit.
    for proc in Path('/proc').glob('[0-9]*'):
        if leftover(proc):
            try:
                fd = os.pidfd_open(int(proc.name))
                try:
                    if leftover(proc):
                        print('Stopping legacy display process', proc.name, flush=True)
                        signal.pidfd_send_signal(fd, signal.SIGTERM)
                finally:
                    os.close(fd)
            except ProcessLookupError:
                pass
    for _ in range(30):
        pending = [p.name for p in Path('/proc').glob('[0-9]*') if leftover(p)]
        if not pending:
            print('Legacy display check complete')
            return
        time.sleep(.1)
    raise SystemExit('Old display processes still running: ' + ', '.join(pending))


if __name__ == '__main__':
    main()
