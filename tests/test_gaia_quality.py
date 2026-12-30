"""Conservative Gaia static-position policy and exact-identity regression tests."""

import copy
import unittest

import numpy as np

from starmaps.gaia_quality import POLICY, quality_checks, arrow_columns


def example():
    columns = {name: np.array([value]) for name, value in {
        'source_id': 9007199254740993, 'ra': 123., 'dec': -35., 'ref_epoch': 2017.5,
        'parallax': 20., 'parallax_error': .01, 'parallax_over_error': 2000.,
        'unreliable_astrometry': False, 'astrometry_origin': 'all_source_astrometry',
        'astrometric_params': 95, 'winner_matches': True, 'ruwe': 1.1,
    }.items()}
    columns['unreliable_astrometry'] = np.array([False], dtype=object)
    diagnostics = {name: np.array([value], dtype=float) for name, value in {
        'ra_error': .1, 'dec_error': .1, 'ra_dec_corr': 0.,
        'ra_parallax_corr': 0., 'dec_parallax_corr': 0.,
        'astrometric_gof_al': 0.8, 'tentative_parallax_bias': -.02, 'blended': 0,
    }.items()}
    return columns, diagnostics


def eligible(columns, diagnostics):
    return bool(np.logical_and.reduce(list(quality_checks(columns, diagnostics).values()))[0])


class GaiaQualityTests(unittest.TestCase):
    def test_valid_static_solution_passes_without_mutating_measurements(self):
        c, d = example()
        old = copy.deepcopy((c, d))
        self.assertTrue(eligible(c, d))
        for left, right in zip((c, d), old):
            for name in left:
                np.testing.assert_array_equal(left[name], right[name])
        self.assertFalse(POLICY['photometry_affects_geometry'])
        self.assertFalse(POLICY['radial_velocity_required_at_native_epoch'])

    def test_flagged_and_unknown_stay_out_even_at_extreme_snr(self):
        for flag in (True, None):
            c, d = example()
            c['unreliable_astrometry'][0] = flag
            c['parallax_error'][0] = .00002
            c['parallax_over_error'][0] = 1000000.
            self.assertFalse(eligible(c, d))

    def test_special_models_and_wrong_parameter_codes_require_review(self):
        for origin, params in [('gaia_source_environment', 31), ('nss_two_body_orbit', 2079),
                               ('crowded_field_source', 95), ('all_source_astrometry', 31)]:
            c, d = example()
            c['astrometry_origin'] = np.array([origin])
            c['astrometric_params'][0] = params
            self.assertFalse(eligible(c, d))

    def test_invalid_errors_or_inconsistent_ratio_fail(self):
        for error in (0., -1., np.nan, np.inf):
            c, d = example()
            c['parallax_error'][0] = error
            self.assertFalse(eligible(c, d))
        c, d = example()
        c['parallax_over_error'][0] = 200.
        self.assertFalse(eligible(c, d))

    def test_native_and_bias_corrected_precision_boundaries(self):
        c, d = example()
        c['parallax'][0] = 10.
        c['parallax_error'][0] = .1
        c['parallax_over_error'][0] = 100.
        d['tentative_parallax_bias'][0] = 0.
        self.assertTrue(eligible(c, d))
        d['tentative_parallax_bias'][0] = .01
        self.assertFalse(eligible(c, d))
        d['tentative_parallax_bias'][0] = np.nan
        self.assertFalse(eligible(c, d))

    def test_high_gof_rejected_even_when_ruwe_looks_good(self):
        c, d = example()
        d['astrometric_gof_al'][0] = 3.
        self.assertTrue(eligible(c, d))
        d['astrometric_gof_al'][0] = 3.001
        self.assertFalse(eligible(c, d))
        d['astrometric_gof_al'][0] = np.nan
        self.assertFalse(eligible(c, d))

    def test_invalid_or_non_psd_covariance_fails(self):
        for values in [(1.1, 0., 0.), (.9, .9, -.9), (np.nan, 0., 0.)]:
            c, d = example()
            for name, value in zip(('ra_dec_corr', 'ra_parallax_corr', 'dec_parallax_corr'), values):
                d[name][0] = value
            self.assertFalse(eligible(c, d))
        c, d = example()
        d['ra_error'][0] = 0.
        self.assertFalse(eligible(c, d))

    def test_blended_ruwe_direction_epoch_and_winner_gates(self):
        for column, value in [('ruwe', 1.401), ('ruwe', np.nan), ('ra', 360.),
                              ('dec', 90.01), ('ref_epoch', 2016.), ('winner_matches', False)]:
            c, d = example()
            c[column][0] = value
            self.assertFalse(eligible(c, d))
        for blend in (1, 2, np.nan):
            c, d = example()
            d['blended'][0] = blend
            self.assertFalse(eligible(c, d))

    def test_winner_identity_does_not_round_ids_above_two_to_53(self):
        import pyarrow as pa
        from starmaps.gaia_download import FIELDS
        cols = {name: pa.array([1.]) for name, (kind, _) in FIELDS.items() if kind == 'float'}
        cols.update(source_id=pa.array([9007199254740993], type=pa.int64()),
                    winning_source_id_astro=pa.array([9007199254740992], type=pa.int64()),
                    astrometric_params=pa.array([95]), astrometry_origin=pa.array(['all_source_astrometry']),
                    unreliable_astrometry=pa.array([False]))
        self.assertFalse(arrow_columns(pa.table(cols))['winner_matches'][0])
        cols['winning_source_id_astro'] = pa.array([None], type=pa.int64())
        self.assertFalse(arrow_columns(pa.table(cols))['winner_matches'][0])


if __name__ == '__main__':
    unittest.main()
