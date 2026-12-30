"""Native byte-field preservation, including missing estimates and source types."""
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from download_vvv_cepheids import parse_native,parse_ogle_review


class VvvNativeTests(unittest.TestCase):
    def sample(self, number):
        text=(ROOT/f'datasets/vvv-cepheids/raw/apjab3b60t{number}_mrt.txt').read_text()
        lines=text.splitlines()
        boundary=max(i for i,line in enumerate(lines) if len(line)>20 and set(line)=={'-'})
        return '\n'.join(lines[:boundary+3])+'\n'

    def test_native_coordinate_id_stays_string_and_sexagesimal_units_survive(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'coordinate.txt';path.write_text(self.sample(4))
            table=parse_native(path)
            self.assertEqual(table['ID'].type,pa.string())
            self.assertEqual(table['ID'].to_pylist(),['1','2'])
            self.assertEqual(table.schema.field('RAh').metadata[b'unit'],b'h')
            self.assertEqual(table['DE-'].to_pylist(),['-','-'])

    def test_missing_distance_remains_null_and_native_zero_error_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'distance.txt';path.write_text(self.sample(8))
            table=parse_native(path)
            self.assertEqual(table['d(JK)'].to_pylist(),[8.31,None])
            self.assertEqual(table['d(HK)staterr'].to_pylist(),[None,None])
            self.assertEqual(table['d(HK)syserr'].to_pylist(),[0.,0.])
            self.assertEqual(table.schema.field('d(JK)').metadata[b'unit'],b'kpc')
            self.assertEqual(table['d(JK)staterr'][0].as_py(),.06)
            self.assertEqual(table['d(JK)syserr'][0].as_py(),.19)

    def test_native_format_precision_is_metadata_and_does_not_round_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'bad.txt';path.write_text(self.sample(8).replace('F6.2','F6.1',1))
            # Retain exact encoded numeric values even if a format label differs.
            table=parse_native(path)
            self.assertEqual(table['d(JK)'][0].as_py(),8.31)
            self.assertEqual(table.schema.field('d(JK)').metadata[b'native_format'],b'F6.1')

    def test_primary_review_uses_column_five_and_checks_coordinates(self):
        # The real list's first row has index 6 but explicitly associates object 7.
        row={'ID':'7','RAh':11,'RAm':57,'RAs':12.48,'DE-':'-',
             'DEd':63,'DEm':24,'DEs':32.2}
        line='6 gd1320.24.3421 4.349690 1 7 11:57:12.48 -63:24:32.2\n'
        with tempfile.TemporaryDirectory() as directory:
            raw=Path(directory)
            for label in ['CC','CC_CAND','ECL','MISC','SPOT','T2CEP']:
                (raw/f'ogle-{label}.list').write_text(line if label=='CC' else '')
            result,counts=parse_ogle_review(raw,pa.Table.from_pylist([row]))
            self.assertEqual(result['native_object_id'].to_pylist(),['7'])
            self.assertEqual(result['native_first_column'].to_pylist(),[6])
            self.assertEqual(counts['CC'],1)
            (raw/'ogle-CC.list').write_text(line+line.replace('gd1320.24.3421','second-ogle-id'))
            result,counts=parse_ogle_review(raw,pa.Table.from_pylist([row]))
            self.assertEqual(len(result),2)
            self.assertEqual(set(result['native_object_id'].to_pylist()),{'7'})
            (raw/'ogle-CC.list').write_text(line.replace('11:57:12.48','11:57:22.48'))
            with self.assertRaisesRegex(ValueError,'conflicts with native sky'):
                parse_ogle_review(raw,pa.Table.from_pylist([row]))


if __name__=='__main__':unittest.main()
