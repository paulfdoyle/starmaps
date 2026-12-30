"""Run with python3 -m unittest tests.test_link_starmap."""
from pathlib import Path
import plistlib
import unittest
from unittest.mock import patch

from scripts import link_starmap as links


class MountTests(unittest.TestCase):
    @patch.object(Path, 'is_mount', return_value=True)
    @patch.object(links.subprocess, 'check_output')
    def test_selects_uuid_even_when_mount_has_a_suffix(self, output, is_mount):
        output.return_value = plistlib.dumps(dict(VolumeUUID=links.UUID, MountPoint='/Volumes/STARMAP 1'))
        self.assertEqual(links.mounted_volume(), Path('/Volumes/STARMAP 1'))
        output.assert_called_once_with(['diskutil', 'info', '-plist', links.UUID])

    @patch.object(links.subprocess, 'check_output')
    def test_rejects_wrong_volume_or_unmounted_disk(self, output):
        for info in [dict(VolumeUUID='other', MountPoint='/Volumes/STARMAP'), dict(VolumeUUID=links.UUID)]:
            output.return_value = plistlib.dumps(info)
            with self.assertRaises(SystemExit):
                links.mounted_volume()

    @patch.object(Path, 'is_symlink', return_value=True)
    @patch.object(Path, 'readlink')
    def test_only_retargets_matching_paths(self, target, is_link):
        mount = Path('/Volumes/STARMAP 1')
        source = mount / 'starmaps-data/datasets'
        target.return_value = Path('/Volumes/STARMAP/starmaps-data/datasets')
        self.assertTrue(links.managed_link(Path('datasets'), source, mount))
        target.return_value = Path('/Volumes/other/unrelated')
        self.assertFalse(links.managed_link(Path('datasets'), source, mount))
