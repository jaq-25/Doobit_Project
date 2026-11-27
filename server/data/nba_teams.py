"""NBA team data: crest bitmaps (8 rows x 4 cols) and overlay colours for all 30 teams.

Generated from the pixel-art PNGs with tools/png_to_bitmap.py, then tuned by hand.
Keys are the full team names the provider emits (ESPN displayName, e.g. "LA Clippers").
"""

TEAM_BITMAPS = {
    "Atlanta Hawks": [
        ["c5142d", "c5142d", "c5142d", "c5142d"],
        ["ffffff", "ffffff", "c5142d", "c5142d"],
        ["ffffff", "c5142d", "ffffff", "c5142d"],
        ["ffffff", "ffffff", "ffffff", "ffffff"],
        ["ffffff", "ffffff", "c5142d", "ffffff"],
        ["ffffff", "ffffff", "c5142d", "c5142d"],
        ["ffffff", "c5142d", "c5142d", "c5142d"],
        ["c5142d", "c5142d", "c5142d", "c5142d"]
    ],
    "Boston Celtics": [
        ["057f42", "057f42", "057f42", "057f42"],
        ["057f42", "057f42", "ffffff", "ffffff"],
        ["057f42", "057f42", "ffffff", "ffffff"],
        ["d97424", "057f42", "ffffff", "057f42"],
        ["057f42", "ffffff", "ffffff", "ffffff"],
        ["057f42", "057f42", "ffffff", "057f42"],
        ["057f42", "ffffff", "057f42", "ffffff"],
        ["057f42", "057f42", "057f42", "057f42"]
    ],
    "Brooklyn Nets": [
        ["ffffff", "ffffff", "ffffff", "000000"],
        ["ffffff", "000000", "000000", "ffffff"],
        ["ffffff", "000000", "000000", "ffffff"],
        ["ffffff", "ffffff", "ffffff", "000000"],
        ["ffffff", "000000", "000000", "ffffff"],
        ["ffffff", "000000", "000000", "ffffff"],
        ["ffffff", "ffffff", "ffffff", "000000"],
        ["000000", "070708", "000000", "000000"]
    ],
    "Charlotte Hornets": [
        ["1a1260", "1a1260", "1a1260", "1a1260"],
        ["1a1260", "037897", "037897", "037897"],
        ["1a1260", "037897", "037897", "037897"],
        ["1a1260", "1a1260", "1a1260", "1a1260"],
        ["1a1260", "037897", "037897", "1a1260"],
        ["1a1260", "037897", "037897", "1a1260"],
        ["1a1260", "1a1260", "1a1260", "1a1260"],
        ["1a1260", "037897", "037897", "1a1260"]
    ],
    "Chicago Bulls": [
        ["000000", "000000", "000000", "000000"],
        ["000000", "000000", "000000", "c50e3d"],
        ["000000", "000000", "000000", "ffffff"],
        ["c50e3d", "c50e3d", "ffffff", "ffffff"],
        ["c50e3d", "c50e3d", "000000", "000000"],
        ["ffffff", "c50e3d", "000000", "000000"],
        ["c50e3d", "000000", "000000", "000000"],
        ["c50e3d", "000000", "000000", "000000"]
    ],
    "Cleveland Cavaliers": [
        ["000000", "cab041", "000000", "000000"],
        ["000000", "6e2435", "6e2435", "000000"],
        ["6e2435", "cab041", "000000", "6e2435"],
        ["6e2435", "cab041", "000000", "000000"],
        ["6e2435", "cab041", "000000", "000000"],
        ["6e2435", "cab041", "000000", "6e2435"],
        ["cab041", "cab041", "6e2435", "000000"],
        ["000000", "cab041", "000000", "000000"]
    ],
    "Dallas Mavericks": [
        ["ffffff", "ffffff", "ffffff", "0064b1"],
        ["ffffff", "0064b1", "0064b1", "ffffff"],
        ["ffffff", "0064b1", "0064b1", "ffffff"],
        ["ffffff", "ffffff", "ffffff", "0064b1"],
        ["ffffff", "0064b1", "0064b1", "ffffff"],
        ["ffffff", "ffffff", "ffffff", "ffffff"],
        ["ffffff", "0064b1", "0064b1", "ffffff"],
        ["ffffff", "0064b1", "0064b1", "ffffff"]
    ],
    "Denver Nuggets": [
        ["292d70", "292d70", "292d70", "292d70"],
        ["292d70", "dace8e", "292d70", "292d70"],
        ["292d70", "292d70", "dace8e", "292d70"],
        ["292d70", "dace8e", "292d70", "dace8e"],
        ["dace8e", "292d70", "292d70", "292d70"],
        ["292d70", "292d70", "292d70", "292d70"],
        ["292d70", "dace8e", "dace8e", "292d70"],
        ["292d70", "dace8e", "dace8e", "292d70"]
    ],
    "Detroit Pistons": [
        ["314379", "314379", "bd122b", "bd122b"],
        ["314379", "bd122b", "314379", "bd122b"],
        ["314379", "bd122b", "314379", "bd122b"],
        ["314379", "314379", "bd122b", "bd122b"],
        ["ffffff", "ffffff", "ffffff", "bd122b"],
        ["ffffff", "bd122b", "ffffff", "bd122b"],
        ["ffffff", "ffffff", "ffffff", "bd122b"],
        ["ffffff", "bd122b", "bd122b", "bd122b"]
    ],
    "Golden State Warriors": [
        ["fdb927", "1d428a", "1d428a", "1d428a"],
        ["fdb927", "1d428a", "1d428a", "1d428a"],
        ["fdb927", "1d428a", "1d428a", "1d428a"],
        ["fdb927", "fdb927", "1d428a", "1d428a"],
        ["fdb927", "1d428a", "fdb927", "1d428a"],
        ["fdb927", "1d428a", "1d428a", "fdb927"],
        ["fdb927", "fdb927", "fdb927", "fdb927"],
        ["fdb927", "1d428a", "1d428a", "1d428a"]
    ],
    "Houston Rockets": [
        ["2d2d2d", "ce0e2d", "2d2d2d", "2d2d2d"],
        ["2d2d2d", "ce0e2d", "2d2d2d", "2d2d2d"],
        ["ce0e2d", "ce0e2d", "ce0e2d", "ce0e2d"],
        ["2d2d2d", "ce0e2d", "2d2d2d", "ce0e2d"],
        ["2d2d2d", "ce0e2d", "ce0e2d", "2d2d2d"],
        ["2d2d2d", "ce0e2d", "ce0e2d", "ce0e2d"],
        ["2d2d2d", "ce0e2d", "2d2d2d", "ce0e2d"],
        ["2d2d2d", "ce0e2d", "2d2d2d", "ce0e2d"]
    ],
    "Indiana Pacers": [
        ["fcb931", "fcb931", "fcb931", "fcb931"],
        ["fcb931", "042b60", "042b60", "042b60"],
        ["fcb931", "042b60", "fcb931", "042b60"],
        ["fcb931", "042b60", "042b60", "042b60"],
        ["fcb931", "042b60", "fcb931", "fcb931"],
        ["fcb931", "042b60", "fcb931", "fcb931"],
        ["fcb931", "042b60", "fcb931", "fcb931"],
        ["fcb931", "fcb931", "fcb931", "fcb931"]
    ],
    "LA Clippers": [
        ["082a6d", "082a6d", "082a6d", "082a6d"],
        ["082a6d", "fdfcfd", "7a3943", "082a6d"],
        ["082a6d", "7a3943", "fdfcfd", "7a3943"],
        ["082a6d", "7a3943", "7a3943", "7a3943"],
        ["082a6d", "7a3943", "fdfcfd", "7a3943"],
        ["082a6d", "7a3943", "ffffff", "fdfcfd"],
        ["082a6d", "7a3943", "7a3943", "082a6d"],
        ["082a6d", "082a6d", "082a6d", "082a6d"]
    ],
    "Los Angeles Lakers": [
        ["893454", "f2ba2d", "f2ba2d", "f2ba2d"],
        ["893454", "f2ba2d", "f2ba2d", "f2ba2d"],
        ["893454", "f2ba2d", "f2ba2d", "f2ba2d"],
        ["893454", "893454", "893454", "893454"],
        ["f2ba2d", "893454", "893454", "f2ba2d"],
        ["893454", "f2ba2d", "f2ba2d", "893454"],
        ["893454", "893454", "893454", "893454"],
        ["893454", "f2ba2d", "f2ba2d", "893454"]
    ],
    "Memphis Grizzlies": [
        ["1e2667", "5d76a9", "5d76a9", "1e2667"],
        ["1e2667", "1e2667", "1e2667", "1e2667"],
        ["1e2667", "5d76a9", "5d76a9", "1e2667"],
        ["1e2667", "5d76a9", "5d76a9", "1e2667"],
        ["5d76a9", "1e2667", "1e2667", "1e2667"],
        ["1e2667", "5d76a9", "5d76a9", "5d76a9"],
        ["1e2667", "5d76a9", "5d76a9", "1e2667"],
        ["1e2667", "1e2667", "1e2667", "1e2667"]
    ],
    "Miami Heat": [
        ["000000", "000000", "000000", "000000"],
        ["000000", "000000", "000000", "efa415"],
        ["000000", "ffffff", "efa415", "efa415"],
        ["ffffff", "000000", "efa415", "ffffff"],
        ["000000", "ffffff", "ffffff", "000000"],
        ["000000", "91072c", "91072c", "000000"],
        ["91072c", "91072c", "000000", "000000"],
        ["91072c", "91072c", "000000", "000000"]
    ],
    "Milwaukee Bucks": [
        ["eddfc9", "105619", "eddfc9", "105619"],
        ["eddfc9", "eddfc9", "105619", "105619"],
        ["105619", "eddfc9", "eddfc9", "105619"],
        ["eddfc9", "105619", "eddfc9", "105619"],
        ["eddfc9", "105619", "105619", "eddfc9"],
        ["105619", "105619", "eddfc9", "eddfc9"],
        ["000000", "105619", "eddfc9", "eddfc9"],
        ["105619", "eddfc9", "eddfc9", "eddfc9"]
    ],
    "Minnesota Timberwolves": [
        ["c5cdd4", "032a5d", "032a5d", "c5cdd4"],
        ["c5cdd4", "c5cdd4", "c5cdd4", "c5cdd4"],
        ["c5cdd4", "032a5d", "032a5d", "c5cdd4"],
        ["c5cdd4", "032a5d", "032a5d", "c5cdd4"],
        ["c5cdd4", "c5cdd4", "c5cdd4", "c5cdd4"],
        ["032a5d", "c5cdd4", "c5cdd4", "032a5d"],
        ["032a5d", "c5cdd4", "c5cdd4", "032a5d"],
        ["032a5d", "c5cdd4", "c5cdd4", "032a5d"]
    ],
    "New Orleans Pelicans": [
        ["002a61", "002a61", "002a61", "002a61"],
        ["002a61", "002a61", "a08b63", "a08b63"],
        ["002a61", "002a61", "a08b63", "000000"],
        ["002a61", "a08b63", "a08b63", "a08b63"],
        ["a08b63", "a08b63", "a08b63", "bb2034"],
        ["a08b63", "a08b63", "002a61", "bb2034"],
        ["a08b63", "002a61", "002a61", "bb2034"],
        ["002a61", "002a61", "002a61", "bb2034"]
    ],
    "New York Knicks": [
        ["94c0e9", "94c0e9", "ee7020", "94c0e9"],
        ["94c0e9", "ee7020", "94c0e9", "94c0e9"],
        ["94c0e9", "ee7020", "ee7020", "94c0e9"],
        ["ee7020", "ee7020", "ee7020", "ee7020"],
        ["94c0e9", "ee7020", "ee7020", "94c0e9"],
        ["ee7020", "94c0e9", "94c0e9", "ee7020"],
        ["ee7020", "94c0e9", "ee7020", "ee7020"],
        ["94c0e9", "ee7020", "ee7020", "ee7020"]
    ],
    "Oklahoma City Thunder": [
        ["e35031", "e35031", "e35031", "e35031"],
        ["e35031", "e35031", "e35031", "ffffff"],
        ["e35031", "e35031", "ffffff", "1e84ba"],
        ["e35031", "ffffff", "1e84ba", "ffffff"],
        ["ffffff", "1e84ba", "ffffff", "0e2c54"],
        ["1e84ba", "ffffff", "0e2c54", "ffffff"],
        ["ffffff", "0e2c54", "ffffff", "ffffff"],
        ["0e2c54", "ffffff", "ffffff", "ffffff"]
    ],
    "Orlando Magic": [
        ["303436", "649db3", "649db3", "649db3"],
        ["649db3", "303436", "303436", "649db3"],
        ["649db3", "649db3", "303436", "303436"],
        ["649db3", "649db3", "649db3", "303436"],
        ["649db3", "649db3", "303436", "303436"],
        ["649db3", "649db3", "303436", "649db3"],
        ["065d88", "065d88", "303436", "649db3"],
        ["065d88", "065d88", "649db3", "649db3"]
    ],
    "Philadelphia 76ers": [
        ["cc0e2f", "cc0e2f", "cc0e2f", "cc0e2f"],
        ["ffffff", "ffffff", "ffffff", "cc0e2f"],
        ["ffffff", "ffffff", "cc0e2f", "0a38a8"],
        ["ffffff", "cc0e2f", "0a38a8", "ffffff"],
        ["cc0e2f", "0a38a8", "ffffff", "ffffff"],
        ["ffffff", "0a38a8", "0a38a8", "0a38a8"],
        ["ffffff", "0a38a8", "ffffff", "0a38a8"],
        ["ffffff", "0a38a8", "0a38a8", "0a38a8"]
    ],
    "Phoenix Suns": [
        ["f5ab21", "000000", "f5ab21", "000000"],
        ["000000", "f5ab21", "f5ab21", "f5ab21"],
        ["f5ab21", "f5ab21", "e26625", "e26625"],
        ["000000", "f5ab21", "e26625", "e26625"],
        ["000000", "f5ab21", "f5ab21", "f5ab21"],
        ["f5ab21", "000000", "f5ab21", "000000"],
        ["000000", "f5ab21", "000000", "000000"],
        ["f5ab21", "000000", "000000", "000000"]
    ],
    "Portland Trail Blazers": [
        ["000000", "000000", "000000", "b74f5c"],
        ["000000", "000000", "b74f5c", "000000"],
        ["000000", "b74f5c", "000000", "000000"],
        ["b74f5c", "000000", "ffffff", "000000"],
        ["000000", "b74f5c", "000000", "ffffff"],
        ["000000", "000000", "ffffff", "000000"],
        ["000000", "ffffff", "000000", "000000"],
        ["ffffff", "000000", "000000", "000000"]
    ],
    "Sacramento Kings": [
        ["666c6f", "4b2f78", "666c6f", "4b2f78"],
        ["4b2f78", "666c6f", "4b2f78", "666c6f"],
        ["666c6f", "666c6f", "666c6f", "666c6f"],
        ["4b2f78", "666c6f", "666c6f", "4b2f78"],
        ["4b2f78", "666c6f", "4b2f78", "666c6f"],
        ["4b2f78", "4b2f78", "666c6f", "666c6f"],
        ["4b2f78", "666c6f", "4b2f78", "666c6f"],
        ["4b2f78", "666c6f", "666c6f", "4b2f78"]
    ],
    "San Antonio Spurs": [
        ["000000", "c4ced4", "c4ced4", "c4ced4"],
        ["c4ced4", "000000", "000000", "000000"],
        ["c4ced4", "c4ced4", "c4ced4", "c4ced4"],
        ["000000", "000000", "000000", "c4ced4"],
        ["000000", "c4ced4", "c4ced4", "000000"],
        ["c4ced4", "000000", "000000", "c4ced4"],
        ["c4ced4", "c4ced4", "c4ced4", "c4ced4"],
        ["c4ced4", "000000", "000000", "c4ced4"]
    ],
    "Toronto Raptors": [
        ["bd1a20", "bd1a20", "bd1a20", "bd1a20"],
        ["8c8d88", "bd1a20", "bd1a20", "8c8d88"],
        ["8c8d88", "bd1a20", "bd1a20", "8c8d88"],
        ["8c8d88", "bd1a20", "bd1a20", "8c8d88"],
        ["bd1a20", "bd1a20", "bd1a20", "bd1a20"],
        ["bd1a20", "8c8d88", "8c8d88", "bd1a20"],
        ["bd1a20", "bd1a20", "bd1a20", "8c8d88"],
        ["bd1a20", "8c8d88", "8c8d88", "bd1a20"]
    ],
    "Utah Jazz": [
        ["fff31f", "fff31f", "fff31f", "fff31f"],
        ["fff31f", "fff31f", "fff31f", "fff31f"],
        ["fff31f", "000000", "000000", "000000"],
        ["fff31f", "000000", "000000", "000000"],
        ["fff31f", "000000", "000000", "fff31f"],
        ["fff31f", "000000", "fff31f", "fff31f"],
        ["000000", "000000", "fff31f", "fff31f"],
        ["000000", "000000", "fff31f", "fff31f"]
    ],
    "Washington Wizards": [
        ["c1142b", "c1142b", "c1142b", "c1142b"],
        ["c1142b", "ffffff", "c1142b", "c1142b"],
        ["c1142b", "c1142b", "c1142b", "ffffff"],
        ["ffffff", "c1142b", "c1142b", "c1142b"],
        ["c1142b", "ffffff", "053371", "c1142b"],
        ["053371", "ffffff", "053371", "053371"],
        ["053371", "ffffff", "053371", "053371"],
        ["053371", "ffffff", "053371", "053371"]
    ],
}

TEAM_COLOURS = {  # (digit, background) when this team leads; Knicks/Grizzlies/Hornets tuned by hand (Knicks, Grizzlies, Hornets for legibility; Suns, Pistons, Rockets, Wizards, Heat by request)
    "Atlanta Hawks": ("ffffff", "c5142d"),
    "Boston Celtics": ("ffffff", "057f42"),
    "Brooklyn Nets": ("000000", "ffffff"),
    "Charlotte Hornets": ("00b0c8", "1a1260"),
    "Chicago Bulls": ("c50e3d", "000000"),
    "Cleveland Cavaliers": ("cab041", "000000"),
    "Dallas Mavericks": ("0064b1", "ffffff"),
    "Denver Nuggets": ("dace8e", "292d70"),
    "Detroit Pistons": ("314379", "bd122b"),
    "Golden State Warriors": ("fdb927", "1d428a"),
    "Houston Rockets": ("2d2d2d", "ce0e2d"),
    "Indiana Pacers": ("042b60", "fcb931"),
    "LA Clippers": ("fdfcfd", "082a6d"),
    "Los Angeles Lakers": ("f2ba2d", "893454"),
    "Memphis Grizzlies": ("f5b112", "1e2667"),
    "Miami Heat": ("91072c", "efa415"),
    "Milwaukee Bucks": ("105619", "eddfc9"),
    "Minnesota Timberwolves": ("032a5d", "c5cdd4"),
    "New Orleans Pelicans": ("a08b63", "002a61"),
    "New York Knicks": ("0b2545", "ee7020"),
    "Oklahoma City Thunder": ("e35031", "ffffff"),
    "Orlando Magic": ("303436", "649db3"),
    "Philadelphia 76ers": ("0a38a8", "ffffff"),
    "Phoenix Suns": ("e26625", "000000"),
    "Portland Trail Blazers": ("b74f5c", "000000"),
    "Sacramento Kings": ("ffffff", "666c6f"),
    "San Antonio Spurs": ("000000", "c4ced4"),
    "Toronto Raptors": ("ffffff", "bd1a20"),
    "Utah Jazz": ("000000", "fff31f"),
    "Washington Wizards": ("c1142b", "053371"),
}

# Lower-case nickname -> full name, so a feed that sends "Lakers" still matches.
TEAM_NICKNAMES = {name.split()[-1].lower(): name for name in TEAM_BITMAPS}
