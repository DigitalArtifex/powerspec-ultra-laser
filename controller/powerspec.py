#!/usr/bin/python3
"""Local PowerSpec motion service and command-line client."""
import argparse
import configparser
import powerspec_machine as machine
import asyncio
import contextlib
import fcntl
import json
import logging
import math
import os
import sys
import termios
import struct
import time
import tty

SOCKET = "/run/powerspec/control.sock"
BOARD = "[BOARD:PowerSpec Ultra v0.1]"
FAN_BOARD = "[BOARD:PowerSpec Ultra v0.6.1 FAN2 bench]"


def identify_board(lines):
    boards = [line for line in lines if line.startswith("[BOARD:")]
    if boards not in ([BOARD], [FAN_BOARD]):
        raise ValueError("unexpected board identity")
    hardware = capabilities(lines)
    hardware["fanBench"] = boards == [FAN_BOARD]
    return hardware
REALTIME = {"hold": b"\x82", "resume": b"\x81", "cancel": b"\x85", "reset": b"\x18"}


def capabilities(lines):
    fields = {}
    for line in lines:
        key, _, value = line[1:-1].partition(":")
        if line.startswith("[") and line.endswith("]"):
            fields[key] = value.split(",")[0]
    return {"signals": fields.get("SIGNALS", ""),
            "variable": "V" in fields.get("OPT", "")}


def laser_settings(lines):
    values = {}
    for line in lines:
        key, _, value = line.partition("=")
        if key in ("$30", "$31", "$32"):
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("invalid controller power settings")
            values[key] = number
    return values


def parse_status(line):
    state, *fields = line[1:-1].split("|")
    report = {"state": state, "pins": ""}
    for field in fields:
        name, _, value = field.partition(":")
        if name in ("MPos", "WPos", "WCO"):
            report[name] = [float(n) for n in value.split(",")]
        elif name == "Pn":
            report["pins"] = value
        elif name == "A":
            report["accessories"] = value
        elif name in ("F", "FS"):
            report["feed"] = float(value.split(",")[0])
    return report


def jog(axis, distance, feed):
    if axis not in ("X", "Y", "Z"):
        raise ValueError("select X, Y or Z")
    distance, feed = float(distance), float(feed)
    if not 0.001 <= abs(distance) <= 10 or not 1 <= feed <= (120 if axis == "Z" else 600):
        raise ValueError("jog 0.001–10 mm at 1–600 mm/min (Z maximum 120)")
    return f"$J=G91 G21 {axis}{distance:.3f} F{feed:.3f}"


class Controller:
    def __init__(self, profile=None):
        self.profile = profile
        self.homing_rates = False
        self.fd = None
        self.panel_free = asyncio.Event()
        self.panel_free.set()
        self.pending = None
        self.problem = "waiting for USB"
        self.startup = []
        self.last_event = None
        self.report = {}
        self.verified = False
        self.updated = 0
        self.hardware = {}
        self.settings = {}
        self.accessories = None

    def disconnect(self, reason):
        if self.fd is not None:
            asyncio.get_running_loop().remove_reader(self.fd)
            os.close(self.fd)
            self.fd = None
        if self.pending and not self.pending.done():
            self.pending.set_exception(ConnectionError(reason))
        self.verified = False
        self.report = {}
        self.updated = 0
        self.hardware = {}
        self.settings = {}
        self.accessories = None
        if self.problem != reason:
            logging.warning("%s", reason)
        self.problem = reason

    def send(self, data):
        try:
            if os.write(self.fd, data) != len(data):
                raise ConnectionError("short USB write")
        except OSError as exc:
            self.disconnect(str(exc))
            raise

    def receive(self):
        try:
            chunk = os.read(self.fd, 4096)
            if not chunk:
                raise ConnectionError("USB disconnected")
            self.buffer += chunk
            if len(self.buffer) > 8192:
                raise ValueError("oversized serial response")
            while b"\n" in self.buffer:
                raw, self.buffer = self.buffer.split(b"\n", 1)
                line = raw.strip().decode("ascii", "replace")
                if line and not self.verified:
                    self.startup.append(line[:160])
                    self.startup = self.startup[-6:]
                    if "power on self-test (POS) failed" in line:
                        raise ConnectionError(line)
                if line.startswith("<") and line.endswith(">"):
                    self.report = parse_status(line)
                    if "accessories" in self.report:
                        self.accessories = self.report["accessories"]
                    self.updated = time.monotonic()
                elif line.startswith(("Grbl ", "GrblHAL ")):
                    if self.verified:
                        raise ConnectionError("controller restarted")
                elif line.startswith("ALARM:"):
                    self.last_event = line
                    self.report = {"state": "Alarm"}
                    if self.pending and not self.pending.done():
                        self.pending.set_exception(ValueError(line))
                elif line.startswith("[MSG:"):
                    self.last_event = line
                elif self.pending and not self.pending.done():
                    if line == "ok":
                        self.pending.set_result(self.lines)
                    elif line.startswith("error:"):
                        self.pending.set_exception(ValueError(line))
                    elif line:
                        self.lines.append(line)
        except (OSError, ValueError, termios.error) as exc:
            self.disconnect(str(exc))

    async def command(self, line, timeout=4):
        if self.pending:
            raise ValueError("another command is pending")
        self.lines = []
        self.send((line + "\n").encode("ascii"))
        self.pending = asyncio.get_running_loop().create_future()
        try:
            return await asyncio.wait_for(self.pending, timeout)
        except asyncio.TimeoutError:
            if line == "$I+":
                detail = " | ".join(self.startup) or (repr(self.buffer[:80]) if self.buffer else "no USB data")
                self.disconnect("$I+ timed out waiting for ok: " + detail)
            else:
                self.disconnect("command timed out, outcome unknown")
            raise ConnectionError(self.problem) from None
        finally:
            self.pending = None

    async def require_idle(self):
        previous = self.updated
        self.send(bytes([0x87]))
        for _ in range(100):
            await asyncio.sleep(0.01)
            if self.fd is None:
                raise ConnectionError(self.problem)
            if self.updated > previous:
                if (self.report.get("state") != "Idle" or
                        set(self.report.get("pins", "")) & set("DE") or
                        set(self.accessories or "") & set("SC")):
                    raise ValueError("machine.cfg changes require Idle with spindle off")
                return
        raise ConnectionError("No fresh status for machine.cfg")

    async def monitor(self, device):
        while True:
            try:
                self.fd = os.open(device, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                tty.setraw(self.fd)
                attrs = termios.tcgetattr(self.fd)
                attrs[4] = attrs[5] = termios.B115200
                termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
                # usb_serial.c gates replies on DTR and stream.c queues a banner at 200 ms.
                self.startup = []
                if os.path.realpath(device).startswith("/dev/ttyACM"):
                    fcntl.ioctl(self.fd, termios.TIOCMBIS, struct.pack("I", termios.TIOCM_DTR))
                self.buffer = b""
                asyncio.get_running_loop().add_reader(self.fd, self.receive)
                await asyncio.sleep(0.4)
                if self.fd is None:
                    raise ConnectionError(self.problem)
                identity = await self.command("$I+")
                if self.fd is None:
                    raise ConnectionError(self.problem)
                self.hardware = identify_board(identity)
                if self.profile:
                    try:
                        self.homing_rates = await machine.synchronize(
                            self.profile, self.command, self.require_idle)
                    except (ValueError, OSError) as exc:
                        self.disconnect(f"machine.cfg: {exc}. Check settings and restart powerspec.service")
                        return  # Never loop over failed persistent writes.
                    if self.fd is None:
                        return
                self.verified = True
                self.problem = None
                self.last_event = None
                logging.info("PowerSpec Ultra connected on %s", device)
                started = time.monotonic()
                while self.fd is not None:
                    if time.monotonic() - max(started, self.updated) > 2:
                        raise ConnectionError("status timeout")
                    self.send(b"\x87" if not self.report else b"\x80")
                    await asyncio.sleep(0.25)
            except (OSError, ValueError, termios.error) as exc:
                self.disconnect(str(exc))
            await asyncio.sleep(1)

    def motion_fault(self):
        if not self.verified or time.monotonic() - self.updated > 1:
            return "No fresh controller report"
        pins = self.report.get("pins", "")
        state = self.report.get("state", "")
        if "E" in pins or state.startswith("EStop"):
            return "Emergency stop reported"
        if "D" in pins or state.startswith("Door"):
            return "Door open"
        if self.accessories and set(self.accessories).intersection("SC"):
            return "Unexpected spindle state"
        return None

    async def request(self, args):
        if not isinstance(args, list) or not args or not all(isinstance(a, str) for a in args):
            raise ValueError("expected an array of command strings")
        # Hold, cancel and reset must bypass display traffic. Other requests
        # wait for at most one in-flight panel exchange before checking state.
        if args[0] not in ("panel", "hold", "cancel", "reset"):
            await self.panel_free.wait()
        action, *params = args
        if action == "status" and params:
            raise ValueError("Use powerspec status without a device. The service uses /etc/default/powerspec.")
        if action == "status" and not params:
            return dict(self.report, controllerVersion="1.2", connected=self.verified, problem=self.problem,
                        startup=self.startup if not self.verified else [],
                        event=self.last_event, pending=self.pending is not None,
                        hardware=self.hardware, settings=self.settings,
                        machine=self.profile or {}, axisHomingRates=self.verified and self.homing_rates,
                        accessories=self.accessories, motionFault=self.motion_fault())
        if not self.verified:
            raise ValueError(self.problem or "waiting for board identity")
        if action in ("jog", "home", "resume"):
            fault = self.motion_fault()
            if fault:
                raise ValueError(fault)
        if action in REALTIME and not params:
            if action == "resume" and (self.report.get("state") != "Hold:0" or
                                       time.monotonic() - self.updated > 1):
                raise ValueError("resume requires completed hold")
            self.send(REALTIME[action])
            if action == "reset":
                self.disconnect("reset requested")
            return {"sent": action}
        if action == "panel" and len(params) == 1:
            data = params[0]
            if data != "T" and not (1 <= len(data) <= 222 and all(c in "0123456789ABCDEF" for c in data)):
                raise ValueError("invalid panel packet")
            if self.pending or not self.panel_free.is_set():
                raise ValueError("panel busy")
            self.panel_free.clear()
            try:
                reply = await self.command("$LCD=" + data, 2)
                if data == "T":
                    for line in reply:
                        if line.startswith("[TOUCH:") and line.endswith("]"):
                            point = [int(v) for v in line[7:-1].split(",")]
                            if len(point) == 3 and all(0 <= v <= 4095 for v in point):
                                return {"panel": point}
                    raise ValueError("missing panel response")
                return {"panel": True}
            finally:
                self.panel_free.set()
        if action == "settings" and not params:
            if self.pending:
                raise ValueError("another command is pending")
            self.settings = {}
            lines = await self.command("$$")
            if self.verified:
                self.settings = laser_settings(lines)
            return {"settings": lines}
        if time.monotonic() - self.updated > 1:
            raise ValueError("waiting for fresh status")
        state = self.report.get("state")
        if action == "home" and params in ([], ["X"], ["Y"], ["Z"]):
            if state not in ("Idle", "Alarm"):
                raise ValueError("home requires Idle or Alarm")
            reply = await self.command("$H" + "".join(params), 600)
            self.report = {}
            return {"reply": reply}
        if action == "jog" and len(params) == 3:
            if state != "Idle":
                raise ValueError("jog requires Idle")
            await self.command(jog(*params))
            self.report = {}
            return {"accepted": True}
        raise ValueError("invalid command or arguments")


async def serve(device, path):
    logging.info("PowerSpec controller 1.2 on %s", device)
    profile = machine.load(os.environ["POWERSPEC_CONFIG"]) if "POWERSPEC_CONFIG" in os.environ else None
    controller = Controller(profile)

    async def handle(reader, writer):
        try:
            try:
                data = await asyncio.wait_for(reader.readline(), 3)
                result = await controller.request(json.loads(data))
                response = {"ok": True, **result}
            except (ValueError, OSError, asyncio.TimeoutError, RecursionError) as exc:
                response = {"ok": False, "error": str(exc) or "request timeout"}
            writer.write(json.dumps(response).encode() + b"\n")
            with contextlib.suppress(OSError):
                await writer.drain()
        finally:
            writer.close()

    lock = os.open(path + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    server = await asyncio.start_unix_server(handle, path, limit=1024)
    os.chmod(path, 0o660)
    async with server:
        await controller.monitor(device)


async def client(path, args):
    reader, writer = await asyncio.open_unix_connection(path)
    writer.write(json.dumps(args).encode() + b"\n")
    await writer.drain()
    response = json.loads(await reader.readline())
    writer.close()
    print(json.dumps(response, indent=2))
    return 0 if response["ok"] else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(usage="%(prog)s [--socket PATH] check-config [FILE]|status|settings|jog AXIS MM FEED|home [AXIS]|hold|resume|cancel|reset|serve DEVICE")
    parser.add_argument("--socket", default=SOCKET)
    parser.add_argument("args", nargs="+")
    options = parser.parse_args()
    try:
        if options.args[0] == "check-config" and len(options.args) <= 2:
            print(json.dumps(machine.load(options.args[1] if len(options.args) == 2 else machine.default_path()), indent=2))
        elif options.args[0] == "serve" and len(options.args) == 2:
            asyncio.run(serve(options.args[1], options.socket))
        else:
            sys.exit(asyncio.run(client(options.socket, options.args)))
    except (OSError, ValueError, configparser.Error) as error:
        sys.exit(str(error))
