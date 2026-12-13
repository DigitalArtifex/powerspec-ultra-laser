"""Exercise the service through Linux pseudo-terminals and its public socket."""
import json
import os
from pathlib import Path
import pty
import select
import socket
import subprocess
import tempfile
import time
import unittest


class SerialTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name + "/control.sock"
        self.device = Path(folder.name) / "usb"
        self.attach()
        self.process = subprocess.Popen([Path(__file__).with_name("powerspec.py").resolve(),
                                         "--socket", self.path, "serve", self.device])
        self.addCleanup(self.stop)

    def stop(self):
        self.process.terminate()
        self.process.wait(timeout=3)
        os.close(self.master)
        os.close(self.slave)

    def attach(self):
        self.master, self.slave = pty.openpty()
        self.device.symlink_to(os.ttyname(self.slave))

    def send(self, *args):
        client = socket.socket(socket.AF_UNIX)
        self.addCleanup(client.close)
        client.settimeout(4)
        client.connect(self.path)
        client.sendall(json.dumps(args).encode() + b"\n")
        return client

    def request(self, *args):
        return json.loads(self.send(*args).recv(4096))

    def expect(self, data):
        for byte in data:
            self.assertTrue(select.select([self.master], [], [], 4)[0], data)
            actual = os.read(self.master, 1)
            while actual == b"\x80":
                actual = os.read(self.master, 1)
            self.assertEqual(actual, bytes([byte]))

    def identify(self):
        self.expect(b"$I+\n")
        os.write(self.master, b"[BOARD:PowerSpec Ultra v0.1]\r\nok\r\n")
        self.expect(b"\x87")
        os.write(self.master, b"<Idle|MPos:1,2,3|FS:0,0|Pn:X>\r\n")
        for _ in range(50):
            status = self.request("status")
            if status.get("pins") == "X":
                break
            time.sleep(0.01)
        self.assertEqual(status["MPos"], [1, 2, 3])

    def test_startup_window(self):
        for _ in range(100):
            if os.path.exists(self.path):
                break
            time.sleep(.01)
        self.assertFalse(select.select([self.master], [], [], .21)[0])
        os.write(self.master, b"GrblHAL 1.1f ready\r\n")
        self.identify()
        self.assertTrue(self.request("status")["connected"])
        self.assertIn("without a device", self.request("status", "/dev/ttyACM0")["error"])

    def test_no_ack(self):
        self.expect(b"$I+\n")
        os.write(self.master, b"[BOARD:PowerSpec Ultra v0.1]\r\n")
        for _ in range(55):
            status = self.request("status")
            if "timed out" in (status["problem"] or ""):
                break
            time.sleep(.1)
        self.assertFalse(status["connected"])
        self.assertIn("PowerSpec Ultra", status["problem"])
        self.identify()

    def test_wrong_board(self):
        self.expect(b"$I+\n")
        os.write(self.master, b"[BOARD:Other]\nok\n")
        self.assertFalse(self.request("jog", "X", "1", "60")["ok"])

    def test_motion(self):
        self.identify()
        for args in [("Z", "1", "121"), ("X", "nan", "10"), ("Y", "11", "60")]:
            self.assertFalse(self.request("jog", *args)["ok"])
        first = self.send("jog", "Y", "-1", "60")
        self.expect(b"$J=G91 G21 Y-1.000 F60.000\n")
        self.assertFalse(self.request("home")["ok"])
        self.assertTrue(self.request("cancel")["ok"])
        self.expect(b"\x85")
        os.write(self.master, b"error:15\r\n")
        self.assertEqual(json.loads(first.recv(1024))["error"], "error:15")
        second = self.send("jog", "X", "1", "60")
        self.expect(b"$J=G91 G21 X1.000 F60.000\n")
        os.write(self.master, b"ok\r\n")
        self.assertTrue(json.loads(second.recv(1024))["accepted"])

    def test_disconnect(self):
        self.identify()
        pending = self.send("jog", "Z", "1", "30")
        self.expect(b"$J=G91 G21 Z1.000 F30.000\n")
        self.device.unlink()
        os.close(self.master)
        os.close(self.slave)
        self.attach()
        self.assertFalse(json.loads(pending.recv(1024))["ok"])
        self.identify()
        self.assertTrue(self.request("hold")["ok"])
        self.expect(b"\x82")


if __name__ == "__main__":
    unittest.main()
