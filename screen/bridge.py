"""Relay Cage pixels and pointer events through a private wayvnc socket."""

import os
import math
import sys
import socket
import struct

from PIL import Image

# Adapted from DigitalArtifex/powerspec-ultra-klipper tools/powerspec-wayland.py
import time
import json
import statistics
from pathlib import Path
from PIL import ImageDraw
WIDTH, HEIGHT = 480, 320
PALETTE = bytes.fromhex(
    '10141b 252b34 374351 53616d 798895 aab4bc d7dee3 ffffff '
    '075480 288ac1 66cbef 43bd93 84ce50 f5be52 eb654f a482d2')



class WaylandDesktop:
    """RFB 3.8, raw true-colour encoding, local Unix socket only."""
    def __init__(self, sock):
        self.sock = sock
        self.xy = (0, 0)
        self.down = False
        if self.read(12) != b'RFB 003.008\n':
            raise RuntimeError('Expected RFB 3.8 from wayvnc')
        sock.sendall(b'RFB 003.008\n')
        if 1 not in self.read(self.read(1)[0]):
            raise RuntimeError('Private wayvnc socket did not offer local no-auth mode')
        sock.sendall(b'\x01')
        if self.read(4) != bytes(4):
            raise RuntimeError('wayvnc handshake failed')
        sock.sendall(b'\x01')  # shared ClientInit
        width, height = struct.unpack('!HH', self.read(4))
        if (width, height) != (WIDTH, HEIGHT):
            raise RuntimeError('Cage output is %dx%d; expected 480x320' % (width, height))
        self.read(16)  # server pixel format
        self.read(struct.unpack('!I', self.read(4))[0])  # desktop name
        fmt = struct.pack('!BBBBHHHBBB3x', 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
        sock.sendall(bytes(4) + fmt)
        sock.sendall(struct.pack('!BxHi', 2, 1, 0))  # SetEncodings: Raw
        self.image = Image.new('RGB', (width, height))

    def read(self, size):
        data = bytearray()
        while len(data) < size:
            part = self.sock.recv(size-len(data))
            if not part:
                raise ConnectionError('wayvnc disconnected')
            data.extend(part)
        return bytes(data)

    def capture(self):
        # Request a full response even on a static desktop. The panel receives
        # only changes; waiting for incremental damage here would block taps.
        self.sock.sendall(struct.pack('!BBHHHH', 3, 0, 0, 0, WIDTH, HEIGHT))
        while True:
            kind = self.read(1)[0]
            if kind == 2:  # Bell
                continue
            if kind == 3:  # ServerCutText
                self.read(3)
                self.read(struct.unpack('!I', self.read(4))[0])
                continue
            if kind != 0:
                raise RuntimeError('Unexpected wayvnc message %d' % kind)
            count = struct.unpack('!xH', self.read(3))[0]
            for _ in range(count):
                x, y, w, h, encoding = struct.unpack('!HHHHi', self.read(12))
                if encoding or not w or not h or x+w > WIDTH or y+h > HEIGHT:
                    raise RuntimeError('Invalid raw framebuffer rectangle')
                pixels = Image.frombytes('RGB', (w, h), self.read(w*h*4), 'raw', 'BGRX')
                self.image.paste(pixels, (x, y))
            return self.image

    def move(self, x, y, press):
        self.down = self.down or press
        self.xy = x, y
        self.sock.sendall(struct.pack('!BBHH', 5, int(self.down), x, y))

    def release(self):
        if self.down:
            self.sock.sendall(struct.pack('!BBHH', 5, 0, *self.xy))
            self.down = False



TARGETS = ((40, 40), (439, 40), (40, 279), (439, 279))


def fit(points):
    (x0, y0), (x1, y1), (x2, y2) = points
    dx1, dy1 = x1 - x0, y1 - y0
    dx2, dy2 = x2 - x0, y2 - y0
    det = dx1 * dy2 - dx2 * dy1
    if abs(det) < 10000:
        raise ValueError("Calibration taps cover too little area")
    a, b = 399 * dy2 / det, -399 * dx2 / det
    d, e = -239 * dy1 / det, 239 * dx1 / det
    return (a, b, 40 - a*x0 - b*y0, d, e, 40 - d*x0 - e*y0)


def project(matrix, point):
    a, b, c, d, e, f = matrix
    x, y = point
    return round(a*x + b*y + c), round(d*x + e*y + f)



class Rejected(Exception):
    pass


PRESSURE_MIN = 100


def request(args):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(3)
        conn.connect('/run/powerspec/control.sock')
        conn.sendall(json.dumps(args).encode()+b'\n')
        with conn.makefile('rb') as stream:
            result = json.loads(stream.readline(4096))
    return result


def exchange(payload):
    result = request(['panel', payload])
    if not result.get('ok'):
        if result.get('error') == 'panel busy':
            return None
        if result.get('error') == 'error:3':
            raise Rejected('GRBL rejected $LCD=' + ('T' if payload == 'T' else
                           f'<{len(payload)} characters, tile {payload[1:4]}>'))
        if result.get('error') == 'invalid command or arguments':
            raise Rejected('Installed controller lacks panel support. Reinstall the Pi controller service.')
        raise ConnectionError(result.get('error'))
    return result['panel']


def probe():
    # Read-only capability check. Avoid restarting the compositor during USB startup.
    last = None
    while True:
        try:
            if exchange('T') is not None:
                print('PowerSpec panel ready: $LCD=T returned touch data', flush=True)
                return
            reason = 'panel busy'
        except Rejected as exc:
            raise Rejected(f'{exc}. Check the running firmware for Src/panel.c support.') from exc
        except (OSError, ValueError) as exc:
            reason = str(exc)
        if reason != last:
            print('Waiting for powerspec.service:', reason, file=sys.stderr)
            last = reason
        time.sleep(1)


single_tiles = False


def send_tiles(payload):
    global single_tiles
    if not single_tiles:
        try:
            return exchange(payload)
        except Rejected:
            if len(payload) == (5 if payload[0] == '0' else 68):
                raise
            print('Panel rejected batch. Retrying individual tiles.', file=sys.stderr)
            single_tiles = True
    offset = 0
    while offset < len(payload):
        end = offset + (5 if payload[offset] == '0' else 68)
        if exchange(payload[offset:end]) is None:
            return None
        offset = end
    return True


def packets(image, old):
    buf, updates = '', {}
    for index in range(2400):
        x, y = index%60*8, index//60*8
        pixels = image.crop((x,y,x+8,y+8)).tobytes('raw','P;4')
        if old.get(index)==pixels:
            continue
        data = pixels.hex().upper()
        chunk = ('0%03X'%index + data[0] if data==data[0]*64 else '1%03X'%index + data)
        if len(buf)+len(chunk)>222:
            yield buf, updates
            buf, updates = '', {}
        buf += chunk
        updates[index] = pixels
    if buf:
        yield buf, updates


def draw(image, old, palette):
    for packet, updates in packets(image.quantize(palette=palette,dither=Image.Dither.NONE),old):
        if send_tiles(packet) is None:
            time.sleep(.02)
            return False
        old.update(updates)
    return True


def read_touch():
    reply = exchange('T')
    if reply is None:
        return False
    x,y,z = reply
    return (x,y) if z>=PRESSURE_MIN else None


def stable_point(samples):
    # Reject a lone spike without letting a drag across the target qualify.
    if len(samples) < 3:
        return None
    cx, cy = (statistics.median(axis) for axis in zip(*samples))
    close = [(x,y) for x,y in samples if abs(x-cx)<=80 and abs(y-cy)<=80]
    if len(close)<3 or len(close)*3 < len(samples)*2:
        return None
    xs,ys = zip(*close)
    if max(xs)-min(xs)>125 or max(ys)-min(ys)>125:
        return None
    return statistics.median(xs), statistics.median(ys)


def capture_point(feedback):
    samples = []
    armed = False
    released = 0
    locked = None
    while True:
        time.sleep(.025)
        reply = exchange('T')
        if reply is None:
            continue
        x, y, z = reply
        if z < PRESSURE_MIN:
            released += 1
            if released < 2:
                continue
            if locked is not None:
                return locked
            if not armed:
                armed = True
                feedback('Press the cross')
            elif samples:
                feedback('Moved - try again' if len(samples)>=3 else 'Hold a little longer')
            samples.clear()
            continue
        released = 0
        if not armed or locked is not None:
            continue
        if not samples:
            print(f'Touch down X={x} Y={y} Z1={z}', flush=True)
        samples.append((x,y))
        samples = samples[-7:]
        locked = stable_point(samples)
        if locked is not None:
            # Once the target turns amber, ignore movement during lift-off.
            feedback('Release now')
        elif len(samples) == 3:
            feedback('Hold steady')


def fit_four(points):
    # Least squares affine fit. Center the raw coordinates before solving
    # the two normal equations so every corner has equal weight.
    mx, my = (sum(axis)/4 for axis in zip(*points))
    rows = [(x-mx, y-my, u-239.5, v-159.5)
            for (x,y),(u,v) in zip(points, TARGETS)]
    xx = sum(x*x for x,y,u,v in rows)
    xy = sum(x*y for x,y,u,v in rows)
    yy = sum(y*y for x,y,u,v in rows)
    det = xx*yy - xy*xy
    if det < 1e8:
        raise ValueError("Points too close")

    def axis(index, center):
        sx = sum(r[0]*r[index] for r in rows)
        sy = sum(r[1]*r[index] for r in rows)
        a, b = (sx*yy-sy*xy)/det, (sy*xx-sx*xy)/det
        return a, b, center-a*mx-b*my

    matrix = axis(2,239.5) + axis(3,159.5)
    for raw, target in zip(points, TARGETS):
        dx,dy = (abs(a-b) for a,b in zip(project(matrix,raw), target))
        if max(dx,dy)>16:
            raise ValueError(f'Corner mismatch ({dx}, {dy}) px')
    return matrix


def calibrate(old, palette):
    points = [None]*4
    index = 0
    retries = 0
    while True:
        x,y = TARGETS[index]
        img = Image.new('RGB',(WIDTH,HEIGHT),'#10141b')
        pen = ImageDraw.Draw(img)

        def feedback(message):
            print(f'Calibration {index+1}/4: {message}', flush=True)
            colour = '#f5be52' if message == 'Release now' else '#43bd93'
            pen.rectangle((105,135,375,185),fill='#10141b')
            pen.text((140,150),f'{index+1}/4  {message}',fill='white')
            pen.line((x-14,y,x+14,y),fill=colour,width=3)
            pen.line((x,y-14,x,y+14),fill=colour,width=3)
            while not draw(img,old,palette):
                pass

        feedback('Retry this cross' if retries else 'Lift finger to begin')
        if retries:
            time.sleep(.6)
        points[index] = capture_point(feedback)
        if None in points:
            index += 1
            continue
        try:
            return fit_four(points)
        except ValueError as exc:
            # Four points alone cannot identify which one was mistapped.
            # Repeat the last target first, then revisit one at a time.
            if retries:
                index = (index - 1) % 4
            retries += 1
            print(f'{exc}. Retrying target {index+1}/4', flush=True)


def load_or_calibrate(config, old, palette):
    if config.exists():
        try:
            matrix = json.loads(config.read_text())
            if (isinstance(matrix, list) and len(matrix)==6 and
                    all(type(n) in (int,float) and math.isfinite(n) for n in matrix)
                    and abs(matrix[0]*matrix[4]-matrix[1]*matrix[3]) > 1e-10):
                print(f'Loaded touch calibration from {config}', flush=True)
                return matrix
            raise ValueError('Invalid touch matrix')
        except (ValueError, OSError, OverflowError) as exc:
            print(f'Cannot load {config}: {exc}', file=sys.stderr)
    matrix = calibrate(old,palette)
    try:
        config.parent.mkdir(parents=True, exist_ok=True)
        tmp = config.with_suffix('.tmp')
        tmp.write_text(json.dumps(matrix))
        tmp.replace(config)
        print(f'Saved touch calibration to {config}', flush=True)
    except OSError as exc:
        print(f'Using session-only touch calibration. Cannot save {config}: {exc}', file=sys.stderr)
    old.clear()
    return matrix


def main():
    global PRESSURE_MIN
    PRESSURE_MIN = request(['status']).get('machine', {}).get('touchPressureMin', 100)
    old = {}
    palette = Image.new('P',(1,1))
    palette.putpalette(PALETTE)
    config = Path.home()/'.config/powerspec-laser/touch.json'
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
        sock.settimeout(5)
        sock.connect(os.environ['POWERSPEC_RFB'])
        desktop = WaylandDesktop(sock)
        matrix = load_or_calibrate(config,old,palette)
        print('Touch calibration ready. Starting desktop capture.', flush=True)
        queue = []
        samples = []
        while True:
            start = time.monotonic()
            if not queue:
                frame = desktop.capture().quantize(palette=palette,dither=Image.Dither.NONE)
                queue = list(packets(frame,old))
                queue.reverse()
            until = time.monotonic()+.025
            while queue and time.monotonic()<until:
                payload, updates = queue[-1]
                if send_tiles(payload) is None:
                    break
                old.update(updates)
                queue.pop()
            raw = read_touch()
            if raw is None:
                samples.clear()
                desktop.release()
            elif raw:
                samples.append(raw)
                samples = samples[-3:]
                if len(samples)>=2:
                    x,y = project(matrix,tuple(statistics.median(v) for v in zip(*samples)))
                    if 0<=x<WIDTH and 0<=y<HEIGHT:
                        desktop.move(x,y,True)
            time.sleep(max(0,.04-(time.monotonic()-start)))


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['--probe']:
            probe()
        else:
            main()
    except Rejected as error:
        print('PowerSpec display unavailable:', error, file=sys.stderr)
        sys.exit(78)
