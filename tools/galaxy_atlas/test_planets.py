import json
import unittest
from catalogue import DEFAULT_DATA
from planet_catalogue import quantity


class PlanetCatalogueTests(unittest.TestCase):
    def test_archive_radius_estimates_remain_explicit_and_https_linked(self):
        row={'pl_rade':1.02,'pl_radeerr1':None,'pl_radeerr2':None,'pl_radelim':0,'pl_rade_reflink':'<a refstr=CALCULATED_VALUE href=/docs/pscp_calc.html>Calculated Value</a>'}
        q=quantity(row,'pl_rade')
        self.assertEqual(q['value'],1.02)
        self.assertEqual(q['origin'],'archive_calculated')
        self.assertEqual(q['reference_url'],'https://exoplanetarchive.ipac.caltech.edu/docs/pscp_calc.html')
        for value,flag in [(0,0),(-1,0),(1.02,1),(1.02,-1),(None,0)]:
            row['pl_rade'],row['pl_radelim']=value,flag
            self.assertIsNone(quantity(row,'pl_rade'))

    def test_zero_eccentricity_and_inclination_are_valid_and_preserved(self):
        for column in ('pl_orbeccen','pl_orbincl'):
            row={column:0.,column+'err1':None,column+'err2':None,column+'lim':0,column+'_reflink':'<a href=https://example.test/paper>Published fit</a>'}
            self.assertEqual(quantity(row,column)['value'],0.)
        row['pl_orbincl']=181
        self.assertIsNone(quantity(row,'pl_orbincl'))

    def test_bounded_snapshot_preserves_planet_identifiers_units_and_provenance(self):
        stars=json.loads((DEFAULT_DATA/'nearby-gaia.json').read_text())['stars']
        links=json.loads((DEFAULT_DATA/'nearby-gaia-names.json').read_text())['stars']
        planets=[p for s in stars for p in s['planetary_system']]
        self.assertEqual(len(planets),596)
        self.assertEqual(sum(p['semi_major_au'] is not None for p in planets),560)
        self.assertEqual(sum(p['radius_earth'] and p['radius_earth']['origin']=='archive_calculated' or False for p in planets),360)
        self.assertEqual(sum(p['radius_earth'] and p['radius_earth']['origin']=='published' or False for p in planets),208)
        self.assertEqual(sum(p['radius_earth'] is None for p in planets),28)
        for star in stars:
            if star['planetary_system']:
                self.assertEqual(star['planetary_system'],links[star['source_id']]['planetary_system'])
                self.assertEqual(sorted(p['name'] for p in star['planetary_system']),sorted(star['planets']))
        proxima=next(s for s in stars if s['source_id']=='5853498713190525696')
        by_name={p['name']:p for p in proxima['planetary_system']}
        self.assertEqual(set(by_name),{'Proxima Cen b','Proxima Cen d'})
        for name,a,period,radius in [('Proxima Cen b',.04848,11.18465,1.02),('Proxima Cen d',.02881,5.12338,.692)]:
            p=by_name[name]
            self.assertEqual(p['semi_major_au']['value'],a)
            self.assertEqual(p['period_days']['value'],period)
            self.assertEqual(p['radius_earth']['value'],radius)
            self.assertEqual(p['radius_earth']['origin'],'archive_calculated')
            self.assertIsNone(p['inclination_deg'])
            self.assertEqual(p['mass_kind'],'Msini')
