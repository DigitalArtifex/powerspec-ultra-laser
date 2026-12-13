import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import bridge
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "controller"))
from powerspec import Controller


class Panel(unittest.IsolatedAsyncioTestCase):
    def test_probe(self):
        with patch.object(bridge, 'exchange', side_effect=bridge.Rejected('error:3')):
            with self.assertRaisesRegex(bridge.Rejected, 'Src/panel.c'):
                bridge.probe()
        with patch.object(bridge, 'exchange', side_effect=[None, [0,0,0]]) as call, patch.object(bridge.time, 'sleep'):
            bridge.probe()
            self.assertEqual(call.call_count, 2)

    def test_fallback(self):
        solid = '0000F'
        bitmap = '1001' + '12'*32
        with patch.object(bridge, 'single_tiles', False), patch.object(
                bridge, 'exchange', side_effect=[bridge.Rejected(),True,True]) as tx:
            self.assertTrue(bridge.send_tiles(solid + bitmap))
            self.assertEqual([c.args[0] for c in tx.call_args_list], [solid+bitmap, solid, bitmap])
        with patch.object(bridge, 'exchange', side_effect=bridge.Rejected()):
            with self.assertRaises(bridge.Rejected):
                bridge.send_tiles(bitmap)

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

    def test_contact(self):
        up = [0,352,0]
        down = [1721,1081,342]
        readings = [down,up,up,down,up,up,down,None,up,down,down,up,up]
        messages = []
        with patch.object(bridge, 'exchange', side_effect=readings), patch.object(bridge.time,'sleep'):
            self.assertEqual(bridge.capture_point(messages.append), (1721,1081))
        self.assertEqual(messages,['Press the cross','Hold a little longer','Release now'])

    def test_unstable(self):
        up = [0,352,0]
        a, b = [1200,1100,220], [1500,1100,220]
        messages = []
        with patch.object(bridge, 'exchange', side_effect=[up,up,a,b,a,up,up,b,b,b,up,up]), patch.object(bridge.time,'sleep'):
            self.assertEqual(bridge.capture_point(messages.append), (1500,1100))
        self.assertIn('Moved - try again',messages)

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
