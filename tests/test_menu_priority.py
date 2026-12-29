"""Find the event thread of the menu in a scripted /proc."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import menu_priority as menu


class Menu(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.proc = Path(tmp.name)
        (self.proc / 'uptime').write_text('1 1')

    def process(self, pid, args, threads):
        folder = self.proc / str(pid)
        for thread, name in threads.items():
            (folder / 'task' / str(thread)).mkdir(parents=True)
            (folder / 'task' / str(thread) / 'comm').write_text(name + '\n')
        (folder / 'cmdline').write_text('\0'.join(args) + '\0')

    def test_only_the_menu(self):
        self.process(10, ['/usr/bin/other'], {10: 'UI-Thread'})
        self.process(11, [menu.JAVA, '--discover'], {11: 'java'})
        self.process(12, ['/bin/sh', menu.JAVA], {12: 'UI-Thread'})
        self.assertIsNone(menu.find(str(self.proc)))
        self.process(13, [menu.JAVA, 'de.vw.mib.MIBMain'], {13: 'java', 14: 'HSM_Task', 15: 'UI-Thread'})
        self.assertEqual(menu.find(str(self.proc)), 15)

    def test_waits_for_the_menu(self):
        clock, found, raised = [0], [None, None, 15], []
        with patch.object(menu, 'now', lambda: clock[0]), patch.object(menu, 'find', lambda: found.pop(0)), \
                patch.object(menu.time, 'sleep', lambda s: clock.__setitem__(0, clock[0] + s)), \
                patch.object(menu, 'prefer', raised.append):
            self.assertEqual(menu.main(), 'real time for thread 15')
        self.assertEqual(raised, [15])

    def test_gives_up(self):
        clock = [0]
        with patch.object(menu, 'now', lambda: clock[0]), patch.object(menu, 'find', lambda: None), \
                patch.object(menu.time, 'sleep', lambda s: clock.__setitem__(0, clock[0] + s)), \
                patch.object(menu, 'prefer', self.fail):
            self.assertEqual(menu.main(), 'no menu')
        self.assertEqual(clock[0], menu.WAIT)


if __name__ == '__main__':
    unittest.main()
