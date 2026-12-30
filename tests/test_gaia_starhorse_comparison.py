"""Synthetic association cases only; no fixture measurements enter catalogues."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from compare_gaia_starhorse import ordered, release_matches


def star(old, recno=1):
    return {'GaiaEDR3': old, 'APOGEE': 'synthetic-association-test', 'recno': recno}


def neighbour(old, new, probable=True):
    return {'dr3_source_id': old, 'source_id': new, 'probable_match': probable}


class ReleaseAssociationTests(unittest.TestCase):
    def test_changed_large_identifier_uses_official_association(self):
        old, new = 2**60+17, 2**60+31
        link = neighbour(old, new)
        result = release_matches([star(old)], [link], [link])[0]
        self.assertEqual(result['gaia_dr4_id'], new)
        self.assertEqual(result['gaia_edr3_id'], old)
        self.assertEqual(result['status'], 'unique_reciprocal_probable')

    def test_same_numeric_id_without_probable_flag_is_held(self):
        link = neighbour(100, 100, False)
        result = release_matches([star(100)], [link], [link])[0]
        self.assertIsNone(result['gaia_dr4_id'])
        self.assertEqual(result['status'], 'no_probable_match')

    def test_forward_and_reverse_ambiguity_are_held(self):
        a, b = neighbour(100, 200), neighbour(100, 201)
        result = release_matches([star(100)], [a, b], [a, b])[0]
        self.assertEqual(result['status'], 'ambiguous_multiple_dr4_matches')
        # Reverse competitor is outside the input sample: it must still count.
        result = release_matches([star(100)], [a], [a, neighbour(999, 200)])[0]
        self.assertEqual(result['status'], 'ambiguous_reverse_match')
        self.assertIsNone(result['gaia_dr4_id'])

    def test_missing_and_unassociated_records_are_retained(self):
        results = release_matches([star(None, 1), star(0, 2), star(100, 3)], [], [])
        self.assertEqual(len(results), 3)
        self.assertEqual([r['status'] for r in results],
                         ['missing_native_gaia_id', 'missing_native_gaia_id', 'no_official_neighbour'])
        self.assertTrue(all(r['gaia_dr4_id'] is None for r in results))

    def test_reciprocal_evidence_must_identify_the_same_old_source(self):
        with self.assertRaises(AssertionError):
            release_matches([star(100)], [neighbour(100, 200)], [neighbour(999, 200)])

    def test_finite_positive_ordered_native_intervals_required(self):
        self.assertTrue(ordered([.9, 1, 1.2]))
        self.assertTrue(ordered([1, 1, 1]))
        for values in [[None, 1, 2], [0, 1, 2], [1, float('nan'), 2],
                       [1, 2, float('inf')], [1, 3, 2], [-2, -1, 1]]:
            with self.subTest(values=values):
                self.assertFalse(ordered(values))


if __name__ == '__main__':
    unittest.main()
