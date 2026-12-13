import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

import bridge
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "controller"))
from powerspec import Controller


class Panel(unittest.IsolatedAsyncioTestCase):
    def test_frame(self):
        image = bridge.Image.new("P", (480,320), 7)
        old = {}
        for data, changed in bridge.packets(image, old):
            self.assertLessEqual(len(data), 222)
            old.update(changed)
        self.assertEqual(len(old),2400)
        self.assertEqual(list(bridge.packets(image,old)),[])
        image.putpixel((479,319), 2)
        data, changed = next(bridge.packets(image,old))
        self.assertEqual(data, '195F'+'7'*63+'2')
        self.assertEqual(list(changed),[2399])

    def test_touch(self):
        raw = [(3500,300),(3500,3500),(400,300),(400,3500)]
        matrix = bridge.fit(raw[:3])
        self.assertEqual([bridge.project(matrix,p) for p in raw],list(bridge.TARGETS))

    async def test_service(self):
        c = Controller()
        c.verified = True
        c.command = AsyncMock(return_value=["[TOUCH:540,1024,200]"])
        for payload in ["", "T\n$H", "G1", "A"*223]:
            with self.assertRaises(ValueError):
                await c.request(["panel",payload])
        c.command.assert_not_awaited()
        self.assertEqual(await c.request(["panel","T"]), {"panel":[540,1024,200]})
        c.command.assert_awaited_once_with("$LCD=T",2)
        c.panel_free.clear()
        task = asyncio.create_task(c.request(["status"]))
        await asyncio.sleep(0)
        self.assertFalse(task.done())
        c.send = lambda data: self.assertEqual(data,bytes([130]))
        await c.request(["hold"])
        c.panel_free.set()
        self.assertTrue((await task)["connected"])


if __name__ == "__main__":
    unittest.main()
