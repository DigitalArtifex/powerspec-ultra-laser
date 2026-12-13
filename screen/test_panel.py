import asyncio
import sys
import unittest
import tempfile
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

    def test_idle_is_silent(self):
        idle = [[459,3739,0], [426,3739,0], [450,3741,0]] * 100
        readings = idle + [[1721,1081,342]] * 3 + idle[:2]
        with patch.object(bridge, 'exchange', side_effect=readings), patch.object(bridge.time, 'sleep'), patch('builtins.print') as log:
            self.assertEqual(bridge.capture_point(lambda msg: None), (1721,1081))
        log.assert_called_once_with('Touch down X=1721 Y=1081 Z1=342', flush=True)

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

    def test_second_target_release_drift(self):
        up = [450,3741,0]
        readings = [up,up,[3135,3535,240],[3362,3557,459],[3354,3491,445],
                    [3355,3513,456], [3036,3576,348],up,[3154,3425,245],up,up]
        events = []
        with patch.object(bridge, 'exchange', side_effect=readings), patch.object(bridge.time,'sleep'):
            self.assertEqual(bridge.capture_point(events.append), (3355,3513))
        self.assertEqual(events, ['Press the cross','Hold steady','Release now'])

    def test_drag_does_not_lock(self):
        self.assertIsNone(bridge.stable_point([(2000+i*110,3000) for i in range(7)]))

    def test_four_corner_noise(self):
        raw = [(3500,300),(3500,3500),(400,300),(400,3740)]
        old = bridge.fit(raw[:3])
        self.assertGreater(abs(bridge.project(old,raw[3])[0]-439),16)
        matrix = bridge.fit_four(raw)
        for p, goal in zip(raw,bridge.TARGETS):
            for a,b in zip(bridge.project(matrix,p),goal):
                self.assertLessEqual(abs(a-b),16)
        with self.assertRaises(ValueError):
            bridge.fit_four([raw[0]]*4)

    def test_retry_save_and_restart(self):
        taps = [(3500,300),(3500,3500),(400,300),(3500,300),(400,3500)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(bridge,'draw',return_value=True), patch.object(
                bridge,'capture_point',side_effect=taps) as read, patch.object(bridge.time,'sleep'):
            config = Path(tmp)/'sub/touch.json'
            old = {1:b'tile'}
            matrix = bridge.load_or_calibrate(config,old,None)
            self.assertEqual(old,{})
            self.assertEqual(bridge.project(matrix,taps[-1]),(439,279))
            self.assertEqual(list(matrix),bridge.load_or_calibrate(config,old,None))
            self.assertEqual(read.call_count,5)

    def test_unwritable_config_keeps_session(self):
        matrix = (1,0,0,0,1,0)
        with tempfile.TemporaryDirectory() as tmp, patch.object(bridge,'calibrate',return_value=matrix):
            parent = Path(tmp)/'file'
            parent.touch()
            self.assertEqual(bridge.load_or_calibrate(parent/'touch.json',{},None),matrix)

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
