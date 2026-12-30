"""Coordinate layout and exact integer conservation for the catalogue image view."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from publish_catalogue_maps import raster,SOURCE,OUTPUT
from starmaps.hipparcos_download import file_sha256


class CatalogueMapTests(unittest.TestCase):
    def test_histogram_x_y_axes_become_image_rows_y_columns_x(self):
        original=np.array([[1,2,3],[4,5,6]],dtype=np.int64)
        actual=raster(original)
        self.assertEqual(actual.tolist(),[[1,4],[2,5],[3,6]])
        self.assertEqual(actual.dtype,np.dtype('<u8'))
        self.assertEqual(int(actual[2,1]),int(original[1,2]))
        self.assertEqual(int(actual.sum()),int(original.sum()))

    def test_negative_or_noninteger_values_are_never_count_maps(self):
        for data in [np.array([[-1]],dtype=np.int64),np.array([[1.5]]),np.array([[np.nan]])]:
            with self.assertRaises(AssertionError):raster(data)

    @unittest.skipUnless((OUTPUT/'manifest.json').exists(),'Publish the verified full-population maps first')
    def test_published_arrays_all_pixels_counts_and_world_axes_match_verified_source(self):
        manifest=json.loads((OUTPUT/'manifest.json').read_text())
        source_report=json.loads((SOURCE/'report.json').read_text())
        with np.load(SOURCE/'count-maps.npz') as arrays:
            for f in manifest['frames']:
                path=OUTPUT/f['file'];self.assertEqual(file_sha256(path),f['sha256'])
                actual=np.fromfile(path,dtype='<u8').reshape(f['height'],f['width'])
                np.testing.assert_array_equal(actual.T,arrays[f['id']])
                self.assertEqual(int(actual.sum()),f['records_in_frame'])
                self.assertEqual(int(actual.sum())+f['records_outside_frame'],manifest['parent_rows'])
                if f['id'].startswith('full_'):
                    x0,x1,y0,y1=f['bounds_kpc'];xs=x0+(np.arange(f['width'])+.5)*(x1-x0)/f['width'];ys=y0+(np.arange(f['height'])+.5)*(y1-y0)/f['height']
                    centroid=[float(np.dot(actual.sum(axis=0),xs)/actual.sum()),float(np.dot(actual.sum(axis=1),ys)/actual.sum())]
                    expected=source_report['metrics']['centroid_gc_kpc']
                    self.assertAlmostEqual(centroid[0],expected[0],delta=.1)
                    self.assertAlmostEqual(centroid[1],expected[f['axis']],delta=.1)

    @unittest.skipUnless((ROOT/'datasets/cepheid-tracers/processed/v1/manifest.json').exists(),'Acquire the pinned Cepheid table first')
    def test_complete_native_cepheid_ids_units_sentinel_and_uncertainty_are_preserved(self):
        work=ROOT/'datasets/cepheid-tracers/processed/v1';manifest=json.loads((work/'manifest.json').read_text())
        table=pq.read_table(work/'native.parquet');rows=json.loads((work/'tracers.json').read_text())['rows']
        self.assertEqual((len(table),len(rows),len({r['id'] for r in rows})),(3424,3424,3424))
        self.assertEqual(table.schema.field('d-av').metadata[b'unit'],b'pc')
        self.assertEqual(table.schema.field('age').metadata[b'unit'],b'Myr')
        self.assertEqual(table['gaia-id'].type.bit_width,64)
        for native,row in zip(table.to_pylist(),rows):
            self.assertEqual(int(row['gaia_dr3_source_id']),native['gaia-id'])
            self.assertEqual(row['distance_pc'],native['d-av'])
            self.assertEqual(row['reported_distance_error_pc'],native['e_d-av'])
            self.assertEqual(row['quality_q'],None if native['Q']==9999 else native['Q'])
        self.assertEqual(file_sha256(work/'native.parquet'),manifest['native_sha256'])


if __name__=='__main__':unittest.main()
