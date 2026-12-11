import asyncio
import os
import pty
import time
import tty
import unittest

from powerspec import Controller, capabilities, laser_settings, identify_board, BOARD, FAN_BOARD


class Checks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device, port = pty.openpty()
        self.addCleanup(os.close, self.device)
        self.addCleanup(os.close, port)
        tty.setraw(port)
        self.board = Controller()
        self.board.fd = port
        self.board.buffer = b""
        self.board.verified = True

    def report(self, text):
        os.write(self.device, (text + "\n").encode())
        self.board.receive()

    async def test_faults(self):
        for report in ("<Idle|Pn:D>", "<Idle|Pn:E>", "<Door:1>", "<Idle|A:S>", "<Idle|A:C>"):
            self.report(report)
            for args in (["jog", "X", "1", "60"], ["home"], ["resume"]):
                with self.assertRaises(ValueError):
                    await self.board.request(args)
        self.report("<Idle|MPos:1,2,3>")
        self.assertTrue(self.board.motion_fault())
        await self.board.request(["hold"])
        await self.board.request(["cancel"])
        self.assertEqual(os.read(self.device, 10), b"\x82\x85")
        self.report("<Idle|A:>")
        self.assertIsNone(self.board.motion_fault())
        self.board.updated = time.monotonic() - 2
        with self.assertRaises(ValueError):
            await self.board.request(["home"])

    def test_identity(self):
        self.assertFalse(identify_board([BOARD])["fanBench"])
        self.assertTrue(identify_board([FAN_BOARD, "[OPT:V,16,128]"])["fanBench"])
        for invalid in ([], [BOARD, FAN_BOARD], ["[BOARD:Other]"]):
            with self.assertRaises(ValueError):
                identify_board(invalid)

    async def test_settings(self):
        task = asyncio.create_task(self.board.request(["settings"]))
        await asyncio.sleep(0)
        self.assertEqual(os.read(self.device, 10), b"$$\n")
        self.report("$30=1000\n$31=0\n$32=1\nok")
        await task
        self.assertEqual((await self.board.request(["status"]))["settings"],
                         {"$30": 1000, "$31": 0, "$32": 1})
        self.assertEqual(capabilities(["[OPT:V,16,128]", "[SIGNALS:DE]"]),
                         {"signals": "DE", "variable": True})
        self.assertFalse(capabilities([])["variable"])
        with self.assertRaises(ValueError):
            laser_settings(["$30=nan"])
        for args in (["M3", "S100"], ["arm"], ["run"]):
            with self.assertRaises(ValueError):
                await self.board.request(args)


if __name__ == "__main__":
    unittest.main()
