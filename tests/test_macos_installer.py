import signal
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import install_macos_app as installer


class InstallerProcessTests(unittest.TestCase):
    def test_only_exact_installed_app_processes_are_selected(self):
        exe = str(installer.APP / 'Contents/MacOS/Starmaps')
        output = f'41 {exe} --catalogue galaxies\n42 {exe}-backup\n43 /usr/bin/python -c {exe}\n44 /tmp/starmaps-app\n'
        with patch.object(installer.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, stdout=output)):
            self.assertEqual(installer.running_app_pids(), [41])

    def test_old_process_exits_before_installer_can_replace_bundle(self):
        with patch.object(installer, 'running_app_pids', side_effect=[[41], [41], []]), \
             patch.object(installer.os, 'kill') as kill, patch.object(installer.time, 'sleep'):
            self.assertEqual(installer.stop_running_app(), [41])
            kill.assert_called_once_with(41, signal.SIGTERM)

    def test_still_running_process_aborts_instead_of_replacing_live_bundle(self):
        with patch.object(installer, 'running_app_pids', return_value=[41]), \
             patch.object(installer.os, 'kill'), \
             patch.object(installer.time, 'monotonic', side_effect=[0, 11]):
            with self.assertRaisesRegex(RuntimeError, 'left intact'):
                installer.stop_running_app()


if __name__ == '__main__':
    unittest.main()
