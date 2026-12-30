"""Coverage-first bulk scheduling without remote requests or live mutations."""
import copy
import unittest

from starmaps import gaia_bulk as bulk, gaia_structure as g
from starmaps.gaia_bulk_schedule import cell_schedule, proof_repair_cells

PARTS = {(p['cell'], g.SHELLS_PC.index(p['distance_lo_pc'])): p for p in g.strata()}


def retained(cell, shells=range(9), rows=256, population=10000):
    return [{**PARTS[cell, shell], 'sample_rows': rows, 'population_rows': population,
             'files': {}} for shell in shells]


def inventory(costs):
    return {product: [{'region': bulk.cell_name(cell), 'path': f'{cell}/{product}',
                       'url': f'{cell}/{product}', 'bytes': size}
                      for cell, size in costs.items()] for product in ('source', 'ap')}


class Remaining:
    def __init__(self, costs): self.costs = costs
    def remaining_bytes(self, entry): return self.costs.get(entry['url'], entry['bytes'])


class BulkScheduleTests(unittest.TestCase):
    def schedule(self, parts, costs, *, remaining=None, target=256, cells=None):
        state = {'coverage_quota': 256, 'partitions': parts}
        before = copy.deepcopy(state)
        result = cell_schedule(Remaining(remaining or {}), inventory(costs), state, target,
                               cells=list(costs) if cells is None else cells)
        self.assertEqual(state, before, 'Scheduling must not alter scientific data or weights')
        return result

    def test_missing_sky_cell_then_missing_pairs_before_cached_coverage_upgrades(self):
        parts = retained(1, [4]) + retained(2, rows=8)
        queue = self.schedule(parts, {0: 100000, 1: 1000, 2: 0})
        self.assertEqual([p['stage'] for p in queue],
                         ['missing_sky_cell', 'missing_pairs', 'coverage_upgrade'])
        self.assertEqual([p['cell'] for p in queue], [0, 1, 2])

    def test_remaining_bytes_including_partial_work_beat_original_full_size(self):
        parts = retained(0, [4]) + retained(1, [4])
        queue = self.schedule(parts, {0: 10, 1: 1000},
                              remaining={'1/source': 1, '1/ap': 0})
        self.assertEqual(queue[0]['cell'], 1)
        self.assertEqual(queue[0]['remaining_transfer_bytes'], 1)
        self.assertEqual(queue[0]['full_cell_bytes'], 2000)
        self.assertEqual(queue[0]['gain_pairs'], 8)

    def test_local_missing_pairs_win_without_extra_downloads(self):
        parts = retained(0, [4]) + retained(1, [4])
        queue = self.schedule(parts, {0: 1000, 1: 1},
                              remaining={'0/source': 0, '0/ap': 0})
        self.assertEqual(queue[0]['cell'], 0)
        self.assertEqual(queue[0]['remaining_transfer_bytes'], 0)

    def test_equal_cost_prefers_a_weaker_distance_range(self):
        parts = retained(0, range(1, 9)) + retained(1, [0, *range(2, 9)])
        parts += [p for cell in range(2, 10) for p in retained(cell, [0])]
        queue = self.schedule(parts, {0: 10, 1: 10})
        self.assertEqual(queue[0]['cell'], 1)
        self.assertEqual(queue[0]['missing_shells'], [1])

    def test_equal_cost_prefers_a_weaker_sky_face(self):
        parts = retained(0, range(1, 9)) + retained(16, range(1, 9))
        parts += [p for cell in range(2, 10) for p in retained(cell)]
        queue = self.schedule(parts, {0: 10, 16: 10})
        self.assertEqual(queue[0]['cell'], 16)

    def test_recompute_finishes_gaps_then_coverage_then_detail(self):
        parts = retained(0, [4], rows=8) + retained(1, [4], rows=8)
        costs = {0: 0, 1: 1}
        self.assertEqual(self.schedule(parts, costs)[0]['cell'], 0)
        parts += retained(0, [0, 1, 2, 3, 5, 6, 7, 8])
        self.assertEqual(self.schedule(parts, costs)[0]['cell'], 1)
        parts += retained(1, [0, 1, 2, 3, 5, 6, 7, 8])
        self.assertTrue(all(p['stage'] == 'coverage_upgrade' for p in self.schedule(parts, costs)))
        for p in parts: p['sample_rows'] = 256
        self.assertEqual(self.schedule(parts, costs), [])
        self.assertTrue(all(p['stage'] == 'detail_upgrade'
                            for p in self.schedule(parts, costs, target=1024)))

    def test_verified_empty_or_small_populations_are_already_complete(self):
        parts = retained(0, rows=0, population=0) + retained(1, rows=7, population=7)
        self.assertEqual(self.schedule(parts, {0: 10, 1: 10}, target=4096), [])

    def test_bounded_cell_selection_and_deterministic_ties(self):
        parts = retained(0, [4]) + retained(1, [4])
        self.assertEqual([p['cell'] for p in self.schedule(parts, {0: 10, 1: 10})], [0, 1])
        self.assertEqual([p['cell'] for p in self.schedule(parts, {0: 10, 1: 10}, cells=[1])], [1])
        for cells in [[-1], [192]]:
            with self.assertRaisesRegex(ValueError, 'scheduling cell'):
                self.schedule(parts, {0: 10}, cells=cells)
        with self.assertRaisesRegex(ValueError, 'scheduling quota'):
            self.schedule(parts, {0: 10}, target=255)
        with self.assertRaisesRegex(ValueError, 'Duplicate scheduling'):
            self.schedule(parts + [parts[0]], {0: 10})

    def test_only_old_bulk_entries_without_candidate_proof_need_startup_repair(self):
        parts = retained(0, [0]) + retained(1, [0]) + retained(2, [0])
        for p in parts[:2]: p['acquisition_route'] = 'official_bulk_parquet_complete_cell'
        parts[1]['files']['bulk-cell-001-example-candidates.parquet'] = {}
        self.assertEqual(proof_repair_cells({'partitions': parts}), [0])


if __name__ == '__main__': unittest.main()
