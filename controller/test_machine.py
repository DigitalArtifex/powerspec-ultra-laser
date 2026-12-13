import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from powerspec_machine import load, synchronize

TEMPLATE = Path(__file__).with_name("machine.cfg")


class Machine(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.profile = load(TEMPLATE)
        self.board = {22: 0, **self.profile["settings"]}
        self.writes = []
        self.idle = AsyncMock()

    async def command(self, line):
        if line == "$+":
            return [f"${k}={v}" for k, v in self.board.items()]
        self.writes.append(line)
        key, value = line[1:].split("=")
        self.board[int(key)] = float(value)
        if key == "22":
            self.board.update(dict.fromkeys(self.profile["homing"], 30))
        return []

    def test_without_home(self):
        import runpy
        from unittest.mock import patch
        with patch.object(Path, "home", side_effect=RuntimeError("No home")):
            module = runpy.run_path(str(TEMPLATE.with_name("powerspec_machine.py")))
            self.assertEqual(module["load"](TEMPLATE), self.profile)

    def test_template(self):
        self.assertEqual(self.profile["travel"], [200, 148, 150])
        self.assertEqual(self.profile["settings"], {
            23: 4, 27: 3, 100: 94.11765, 101: 94.11765, 102: 400,
            110: 4800, 111: 4800, 112: 300, 120: 500, 121: 500,
            122: 50, 130: 200, 131: 148, 132: 150})

    def test_invalid(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.cfg"
            for field in ("microsteps: 15", "microsteps: nan", "typo: 16"):
                path.write_text(TEMPLATE.read_text().replace("microsteps: 16", field))
                with self.assertRaises(ValueError):
                    load(path)

    async def test_restart(self):
        self.board[110] = 600
        for _ in range(2):
            self.assertFalse(await synchronize(self.profile, self.command, self.idle))
        self.assertEqual(self.writes, ["$110=4800"])
        self.idle.assert_awaited_once()

    async def test_homing(self):
        self.board[22] = 3
        self.assertTrue(await synchronize(self.profile, self.command, self.idle))
        self.assertEqual(self.board[22], 515)
        self.assertEqual([self.board[k] for k in (180,181,182,190,191,192)],
                         [180,180,60,1200,1200,120])

    async def test_busy(self):
        self.board[120] = 50
        self.idle.side_effect = ValueError("busy")
        with self.assertRaisesRegex(ValueError, "busy"):
            await synchronize(self.profile, self.command, self.idle)
        self.assertFalse(self.writes)

    async def test_readback(self):
        self.board[121] = 50
        stale = AsyncMock(return_value=await self.command("$+"))
        with self.assertRaisesRegex(ValueError, "verification"):
            await synchronize(self.profile, stale, self.idle)
