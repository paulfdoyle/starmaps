"""Scientific membership/provenance checks for the saved bright-star review."""

import json
from pathlib import Path
import tempfile
import unittest

from astropy.table import Table

from starmaps.catalog_download import DEFAULT_BSC_REFERENCE, DEFAULT_CURRENT_CATALOG, ROOT, sha256
from starmaps.catalog_review import (
    DEFAULT_HIP, build_review, checked_hipparcos, combined_magnitude, write_review,
)


CANDIDATE = ROOT / 'data/raw/candidates/bsc5/20261222T224616213365Z-122628cde2d8-29de3efe'


class BrightCatalogReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.input_paths = [DEFAULT_CURRENT_CATALOG, DEFAULT_BSC_REFERENCE,
                           CANDIDATE / 'catalog.ecsv', CANDIDATE / 'source.tdat.gz',
                           DEFAULT_HIP, DEFAULT_HIP.with_suffix('.source.json')]
        cls.before = {path: sha256(path.read_bytes()) for path in cls.input_paths}
        cls.rows, cls.summary = build_review(CANDIDATE)
        cls.by_hr = {row['hr']: row for row in cls.rows}

    def test_exact_membership_and_cutoff_direction(self):
        self.assertEqual(self.summary['actions'], {'added': 97, 'excluded': 83})
        self.assertEqual(len(self.rows), len(self.by_hr))
        self.assertEqual(self.summary['current_bright_entries'], 8390)
        self.assertEqual(self.summary['candidate_bright_entries'], 8404)
        self.assertEqual(self.summary['shared_bright_entries'], 8307)
        self.assertEqual(self.summary['missing_current_hr_ids'], [596])
        for row in self.rows:
            with self.subTest(hr=row['hr']):
                if row['action'] == 'added':
                    self.assertLessEqual(row['candidate_vmag'], 6.5)
                    if row['current_vmag'] is not None:
                        self.assertGreater(row['current_vmag'], 6.5)
                        self.assertLess(row['delta_vmag'], 0)
                else:
                    self.assertLessEqual(row['current_vmag'], 6.5)
                    self.assertGreater(row['candidate_vmag'], 6.5)
                    self.assertGreater(row['delta_vmag'], 0)

    def test_hipparcos_correspondence_and_archive_lineage(self):
        self.assertEqual(self.summary['comparable_entries'], 179)
        for key in ('current_matches_hip_v', 'current_matches_archive_v', 'hd_matches_hip'):
            self.assertEqual(self.summary[key], 179)
        self.assertLess(self.summary['max_current_hip_v_difference_mag'], 0.000001)
        counts = self.summary['evidence_counts_overlap']
        self.assertEqual(counts['hip_v_sources'], {'H': 136, 'G': 35, 'T': 8})
        self.assertEqual(counts['hip_combined_v'], 41)
        self.assertEqual(counts['hip_hvar_types']['D'], 44)

    def test_magnitude_bins_cover_all_comparable_entries(self):
        self.assertEqual(list(self.summary['abs_delta_bins_mag'].values()), [77, 30, 21, 21, 30])
        self.assertEqual(sum(self.summary['abs_delta_bins_mag'].values()), 179)
        self.assertEqual(self.by_hr[5958]['review_category'], 'recurrent_nova')
        self.assertEqual(self.by_hr[5958]['delta_vmag'], -8.08)
        self.assertEqual(self.by_hr[1893]['review_category'], 'contaminated_multiple_photometry')
        self.assertEqual(self.by_hr[4947]['review_category'], 'unresolved_photometry')
        # A duplicity-induced flag must not be interpreted as periodic intrinsic variability.
        self.assertEqual(self.by_hr[5756]['hip_hvar_type'], 'D')
        self.assertEqual(self.by_hr[5756]['review_category'], 'component_scope')

    def test_alrescha_is_missing_component_of_existing_combined_system(self):
        self.assertIsNone(self.by_hr[596]['current_vmag'])
        self.assertEqual(self.by_hr[596]['candidate_vmag'], 4.33)
        self.assertEqual(self.by_hr[596]['review_category'], 'missing_component_row')
        context = self.summary['alrescha_context']
        self.assertTrue(context['hip_combined_v'])
        self.assertEqual(context['current_hr_595_vmag'], 3.82)
        self.assertEqual(context['archive_hr_596_vmag'], '')

    def test_flux_addition_handles_unresolved_subthreshold_pair(self):
        # Equal 7th-mag components produce a naked-eye-limit system, not V=7 or V=14.
        self.assertAlmostEqual(combined_magnitude([7, 7]), 6.24742501084)
        self.assertAlmostEqual(combined_magnitude([7, 7.1]), 6.296274125)
        self.assertEqual(combined_magnitude([-1.46]), -1.46)
        with self.assertRaises(ValueError):
            combined_magnitude([])

    def test_hipparcos_provenance_rejects_missing_rows_even_with_fresh_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'subset.vot'
            table = Table.read(DEFAULT_HIP, format='votable')
            table[:-1].write(path, format='votable')
            provenance = json.loads(DEFAULT_HIP.with_suffix('.source.json').read_text())
            provenance['sha256'] = sha256(path.read_bytes())
            path.with_suffix('.source.json').write_text(json.dumps(provenance))
            with self.assertRaisesRegex(ValueError, 'missing or unexpected HIP'):
                checked_hipparcos(path)
            path.write_bytes(b'changed after acquisition')
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                checked_hipparcos(path)

    def test_candidate_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / 'manifest.json').write_bytes((CANDIDATE / 'manifest.json').read_bytes())
            (path / 'catalog.ecsv').write_bytes(b'changed candidate')
            with self.assertRaisesRegex(ValueError, 'Candidate checksum mismatch'):
                build_review(path)

    def test_report_outputs_are_complete_and_do_not_mutate_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            output = write_review(self.rows, self.summary, directory)
            self.assertEqual(len((output / 'entries.csv').read_text().splitlines()), 181)
            self.assertEqual(json.loads((output / 'summary.json').read_text()), self.summary)
            before = (output / 'entries.csv').read_bytes()
            with self.assertRaises(FileExistsError):
                write_review(self.rows, self.summary, directory)
            self.assertEqual((output / 'entries.csv').read_bytes(), before)
        self.assertEqual(self.before, {path: sha256(path.read_bytes()) for path in self.input_paths})
        self.assertEqual(self.before[DEFAULT_CURRENT_CATALOG],
                         '424bdc9a15e285b4370b68e146f6dcdd076e68d90866a1e94b774a5aaa5e72d8')


if __name__ == '__main__':
    unittest.main()
