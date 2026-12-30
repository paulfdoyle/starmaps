"""Reviewable bibliographic facts; no novel text or fictional astrometry.

Chapter locators are reported by a reader concordance, not asserted for every
edition. Later-book secondary summaries provide partial coverage, not a census.
"""
READER = 'https://www.reddit.com/r/bobiverse/comments/j4f57b/'
TIMELINE = 'https://www.reddit.com/r/bobiverse/comments/j779xf/'
BOOK4 = 'https://progressiontime.com/primers/bobiverse/book-04/'
BOOK5 = 'https://progressiontime.com/primers/bobiverse/book-05/'
BOOK6 = 'https://sobrief.com/books/the-infinite-extent'
PUBLISHER = 'https://www.audible.com/press/press-releases/the-infinite-extent'
BOOKS = [
    ('bob-1', 'We Are Legion (We Are Bob)', 2016, TIMELINE),
    ('bob-2', 'For We Are Many', 2017, READER),
    ('bob-3', 'All These Worlds', 2017, READER),
    ('bob-4', 'Heaven’s River', 2020, BOOK4),
    ('bob-5', 'Not Till We Are Lost', 2024, BOOK5),
    ('bob-6', 'The Infinite Extent', 2026, PUBLISHER),
]
# IDs were checked against catalogue identification sources; positions are read
# from the existing local Hipparcos catalogue, never from fictional distances.
EXTRA_STARS = [
    ('Zeta Tucanae', 1599, ['Zeta Tuc', 'Gliese 17', 'Zeta Tucani (reader spelling)']),
    ('Gliese 54', 5496, ['GJ 54', 'GL 54']),
    ('Pi3 Orionis', 22449, ['Tabit', 'Pi³ Orionis', 'Pi3 Ori']),
    ('11 Leonis Minoris', 47080, ['11 LMi', 'Gliese 356']),
    ('Delta Doradus', 27100, ['Delta Dor', 'Del Dor']),
    ('p Eridani', None, ['p Eri', 'P Eridani']),
    ('NN 4285', None, ['NN4285']),
]
# star, book number, concise locator. These entries are curated, not a parser
# inferring that a star appears in every later book of a series.
CHAPTERS = [
    ('Sun', 1, 'Reader timeline, ch. 2–12, 21, 24'),
    ('Sun', 2, 'Reader timeline: Sol / Earth threads'),
    ('Sun', 3, 'Reader timeline, ch. 57–76'),
    ('Epsilon Eridani', 1, 'Reader concordance, ch. 14, 25, 32, 42'),
    ('Epsilon Eridani', 2, 'Reader concordance, ch. 12, 34, 36, 44'),
    ('Epsilon Eridani', 3, 'Reader concordance, ch. 6, 11, 17, 55, 70'),
    ('40 Eridani A', 1, 'Reader concordance, ch. 19, 23, 32, 41'),
    ('40 Eridani A', 2, 'Reader concordance, ch. 2, 5, 7, 26'),
    ('40 Eridani A', 3, 'Reader concordance, ch. 4, 7, 9, 14'),
    ('40 Eridani A', 4, 'Reader concordance, ch. 2, 7, 9, 16, 26'),
    ('Delta Eridani', 1, 'Reader concordance, ch. 27, 30, 35, 44'),
    ('Delta Eridani', 2, 'Reader concordance, ch. 1, 3, 9, 11'),
    ('Delta Eridani', 3, 'Reader concordance, ch. 1, 5, 10, 28'),
    ('Delta Eridani', 4, 'Reader concordance, ch. 2, 15, 19'),
    ('Epsilon Indi', 1, 'Reader concordance, ch. 40'),
    ('Epsilon Indi', 2, 'Reader concordance, ch. 32, 44, 62'),
    ('Epsilon Indi', 3, 'Reader concordance, ch. 18, 43, 62'),
    ('Epsilon Indi', 4, 'Reader concordance, ch. 3, 13'),
    ('82 Eridani', 1, 'Reader concordance, ch. 46, 60'),
    ('82 Eridani', 2, 'Reader concordance, ch. 34, 50, 52, 62'),
    ('82 Eridani', 3, 'Reader concordance, ch. 18, 21, 25, 30'),
    ('82 Eridani', 4, 'Reader concordance, ch. 3, 10, 12, 22'),
    ('Beta Hydri', 1, 'Reader concordance, ch. 57'),
    ('Beta Hydri', 2, 'Reader concordance, ch. 10, 60'),
    ('Eta Cassiopeiae', 2, 'Reader concordance, ch. 4, 6, 7, 49'),
    ('Eta Cassiopeiae', 3, 'Reader concordance, ch. 3, 13, 26, 39'),
    ('Eta Cassiopeiae', 4, 'Reader concordance, ch. 3, 13, 20'),
    ('Kappa Ceti', 1, 'Reader timeline, ch. 39'),
    ('Kappa Ceti', 2, 'Reader concordance, ch. 27'),
    ('Gamma Leporis', 1, 'Reader concordance, ch. 39'),
    ('Gamma Leporis', 4, 'Reader concordance, ch. 2'),
    ('Pi3 Orionis', 2, 'Reader concordance, ch. 24'),
    ('Zeta Tucanae', 2, 'Reader concordance, ch. 10, 55, 60, 77'),
    ('Zeta Tucanae', 3, 'Reader concordance, ch. 70'),
    ('Gliese 54', 2, 'Reader concordance, ch. 13, 38, 53, 54'),
    ('Gliese 54', 3, 'Reader concordance, ch. 51'),
    ('Gliese 877', 2, 'Reader concordance, ch. 30, 38, 53, 54'),
    ('Gliese 877', 3, 'Reader concordance, ch. 11, 33, 51, 70'),
    ('11 Leonis Minoris', 2, 'Reader concordance, ch. 57'),
    ('Gamma Pavonis', 2, 'Reader concordance, ch. 59, 60, 64'),
    ('Gamma Pavonis', 3, 'Reader concordance, ch. 11, 75'),
    ('Delta Pavonis', 2, 'Reader concordance, ch. 59, 63, 64, 77'),
    ('Delta Pavonis', 3, 'Reader concordance, ch. 22, 24, 27, 51'),
    ('Delta Pavonis', 4, 'Reader concordance, ch. 1, 6, 17'),
    ('HIP 14101', 2, 'Reader concordance, ch. 67, 70'),
    ('HIP 14101', 3, 'Reader concordance, ch. 20, 41'),
    ('HIP 84051', 2, 'Reader concordance: New Pav / HIP 84051-2, ch. 77'),
    ('HIP 84051', 3, 'Reader concordance: New Pav, ch. 45, 48'),
    ('HIP 84051', 4, 'Reader concordance: New Pav, ch. 1, 17'),
    ('p Eridani', 3, 'Reader concordance, ch. 21; physical component unresolved'),
    ('Tau Ceti', 3, 'Reader concordance, ch. 21; reader spelling “Tau Setti”'),
    ('Eta Leporis', 4, 'Reader concordance, ch. 2, 3, 6, 26; Heaven’s River setting'),
    ('Alpha Centauri A', 1, 'Reader concordance, ch. 28, 45'),
    ('Alpha Centauri A', 2, 'Reader concordance, ch. 61'),
    ('Alpha Centauri B', 1, 'Reader concordance, ch. 28, 45'),
    ('Alpha Centauri B', 2, 'Reader concordance, ch. 61, 64'),
    ('NN 4285', 2, 'Reader concordance, ch. 59, 64; astrometric identity unresolved'),
    ('NN 4285', 3, 'Reader concordance, ch. 51; astrometric identity unresolved'),
]
ASSOCIATIONS = {}
for name, book, locator in CHAPTERS:
    source = TIMELINE if 'timeline' in locator else READER
    ASSOCIATIONS[(name, f'bob-{book}')] = dict(
        source_url=source, confidence='reader_chapter_index', locator=locator,
        association_type='named_star_or_identified_system')


def add(name, book, source, locator, kind='named_star_or_identified_system'):
    ASSOCIATIONS[(name, f'bob-{book}')] = dict(
        source_url=source, confidence='secondary_summary', locator=locator,
        association_type=kind)


add('Sun', 4, BOOK4, 'Book 4 summary: Earth visit; Earth’s host is the Sun', 'setting_host')
add('Epsilon Eridani', 4, BOOK4, 'Book 4 character / setting summary: Bill’s location')
add('Epsilon Eridani', 5, BOOK5, 'Book 5 summary: research location and wormhole hub')
add('40 Eridani A', 5, BOOK5, 'Book 5 summary: Romulus / Omicron2 Eridani', 'setting_host')
add('Eta Leporis', 5, BOOK5, 'Book 5 Quiniverse / Heaven’s River setting; host from Book 4 concordance', 'setting_host_inference')
add('Sun', 6, BOOK6, 'Summary section 6: Earth settlement; Earth’s host is the Sun', 'setting_host')
add('82 Eridani', 6, BOOK6, 'Summary section 12: named system’s navy')
add('Delta Doradus', 6, BOOK6, 'Character reference: Bobby’s system')

UNPLACED_SETTINGS = [
    ('Jabberwocky', ['bob-5', 'bob-6'], [BOOK5, BOOK6]),
    ('Skippyland', ['bob-5'], [BOOK5]),
    ('Nemesis (Bobiverse fictional galaxy)', ['bob-5', 'bob-6'], [BOOK5, PUBLISHER]),
]
