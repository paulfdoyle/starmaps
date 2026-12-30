"""Run with the galaxy-atlas unittest discovery command."""
import json
import math
import unittest
from catalogue import DEFAULT_DATA
from stellar_appearance import blackbody_rgb, estimate, choose


class StellarAppearanceTests(unittest.TestCase):
    def test_temperature_colours_are_warm_white_and_blue_without_neon_bins(self):
        cool,solar,hot=[blackbody_rgb(t) for t in (2900,5772,15000)]
        self.assertGreater(cool[0],cool[1]);self.assertGreater(cool[1],cool[2])
        self.assertLess(max(solar)-min(solar),30)
        self.assertGreater(hot[2],hot[0])
        self.assertLess(max(abs(a-b) for a,b in zip(blackbody_rgb(5800),blackbody_rgb(5801))),2)

    def test_limits_and_invalid_values_never_become_physical_radii(self):
        for value,flag in [(None,0),(0,0),(-1,0),(math.nan,0),(1,1),(1,-1)]:
            self.assertIsNone(estimate(value,None,None,flag,None,'st_rad','planet'))
        value=estimate(.141,.021,-.021,0,'<a href=https://example.test/paper>Published &amp; source</a>','st_rad','Proxima Cen b')
        self.assertEqual(value['reference'],'Published & source')
        self.assertEqual(value['reference_url'],'https://example.test/paper')
        self.assertEqual(value['error_minus'],-.021)
        precise=estimate(.15,.001,-.001,0,None,'st_rad','other planet')
        self.assertEqual(choose([value,precise,value]),precise)
        self.assertEqual(choose([precise,value]),precise)

    def test_snapshot_preserves_catalogue_parameters_and_unknowns(self):
        data=json.loads((DEFAULT_DATA/'nearby-gaia.json').read_text())
        stars=data['stars'];links=json.loads((DEFAULT_DATA/'nearby-gaia-names.json').read_text())['stars']
        self.assertEqual(sum(bool((s['stellar_parameters'] or {}).get('radius_solar')) for s in stars),359)
        self.assertEqual(sum(bool((s['stellar_parameters'] or {}).get('temperature_k')) for s in stars),360)
        for star in stars:
            if star['stellar_parameters']:
                self.assertEqual(star['stellar_parameters'],links[star['source_id']]['stellar_parameters'])
                for key in ('radius_solar','temperature_k'):
                    measurement=star['stellar_parameters'][key]
                    if measurement:
                        self.assertGreater(measurement['value'],0)
                        self.assertTrue(measurement['reference'])
            else:
                self.assertNotIn('published effective temperature',star['colour_source'])
        proxima=stars[0]
        self.assertEqual(proxima['source_id'],'5853498713190525696')
        self.assertEqual(proxima['stellar_parameters']['radius_solar']['value'],.141)
        self.assertEqual(proxima['stellar_parameters']['temperature_k']['value'],2900)
        self.assertEqual(proxima['rgb'],[255,182,103])
