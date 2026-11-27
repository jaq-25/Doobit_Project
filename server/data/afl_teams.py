"""AFL team data: crest bitmaps (8 rows x 4 cols), name mapping, overlay colours.

Moved verbatim from the original app.py.
"""

TEAM_BITMAPS = {
    "Adelaide Crows": [
        ["12182b", "12182b", "12182b", "12182b"],
        ["d60818", "d60818", "d60818", "d60818"],
        ["ffaa00", "ffaa00", "ffaa00", "ffaa00"],
        ["12182b", "12182b", "12182b", "12182b"],
        ["d60818", "d60818", "d60818", "d60818"],
        ["ffaa00", "ffaa00", "ffaa00", "ffaa00"],
        ["12182b", "12182b", "12182b", "12182b"],
        ["d60818", "d60818", "d60818", "d60818"]
    ],
    "Brisbane Lions": [
        ["005eb8", "005eb8", "005eb8", "005eb8"],
        ["005eb8", "005eb8", "005eb8", "005eb8"],
        ["005eb8", "005eb8", "005eb8", "005eb8"],
        ["800040", "800040", "e6b85c", "800040"],
        ["e6b85c", "800040", "e6b85c", "e6b85c"],
        ["800040", "e6b85c", "e6b85c", "800040"],
        ["e6b85c", "800040", "800040", "e6b85c"],
        ["800040", "800040", "800040", "800040"]
    ],
    "Carlton": [
        ["081e2b", "081e2b", "ffffff", "ffffff"],
        ["081e2b", "081e2b", "ffffff", "081e2b"],
        ["081e2b", "ffffff", "ffffff", "ffffff"],
        ["ffffff", "081e2b", "ffffff", "081e2b"],
        ["ffffff", "081e2b", "ffffff", "ffffff"],
        ["ffffff", "081e2b", "ffffff", "081e2b"],
        ["081e2b", "ffffff", "ffffff", "ffffff"],
        ["081e2b", "081e2b", "ffffff", "081e2b"]
    ],
    "Collingwood Magpies": [
        ["ffffff", "000000", "ffffff", "000000"],
        ["ffffff", "000000", "ffffff", "000000"],
        ["ffffff", "000000", "ffffff", "000000"],
        ["ffffff", "000000", "ffffff", "000000"],
        ["ffffff", "000000", "ffffff", "000000"],
        ["ffffff", "000000", "ffffff", "000000"],
        ["ffffff", "000000", "ffffff", "000000"],
        ["ffffff", "000000", "ffffff", "000000"]
    ],
    "Essendon": [
        ["000000", "000000", "cc0c24", "cc0c24"],
        ["000000", "000000", "cc0c24", "cc0c24"],
        ["000000", "000000", "cc0c24", "cc0c24"],
        ["000000", "cc0c24", "cc0c24", "000000"],
        ["000000", "cc0c24", "cc0c24", "000000"],
        ["cc0c24", "cc0c24", "000000", "000000"],
        ["cc0c24", "cc0c24", "000000", "000000"],
        ["cc0c24", "cc0c24", "000000", "000000"]
    ],
    "Fremantle Dockers": [
        ["ffffff", "8C00FF", "8C00FF", "ffffff"],
        ["8C00FF", "ffffff", "ffffff", "8C00FF"],
        ["8C00FF", "8C00FF", "8C00FF", "8C00FF"],
        ["ffffff", "8C00FF", "8C00FF", "ffffff"],
        ["8C00FF", "ffffff", "ffffff", "8C00FF"],
        ["8C00FF", "8C00FF", "8C00FF", "8C00FF"],
        ["ffffff", "8C00FF", "8C00FF", "ffffff"],
        ["8C00FF", "ffffff", "ffffff", "8C00FF"]
    ],
    "Geelong Cats": [
        ["042444", "042444", "042444", "042444"],
        ["ffffff", "ffffff", "ffffff", "ffffff"],
        ["042444", "042444", "042444", "042444"],
        ["ffffff", "ffffff", "ffffff", "ffffff"],
        ["042444", "042444", "042444", "042444"],
        ["ffffff", "ffffff", "ffffff", "ffffff"],
        ["042444", "042444", "042444", "042444"],
        ["ffffff", "ffffff", "ffffff", "ffffff"]
    ],
    "Gold Coast Suns": [
        ["b80000", "ffdd44", "ffdd44", "b80000"],
        ["ffdd44", "b80000", "b80000", "b80000"],
        ["ffdd44", "b80000", "b80000", "ffdd44"],
        ["ffdd44", "b80000", "b80000", "ffdd44"],
        ["b80000", "ffdd44", "ffdd44", "ffdd44"],
        ["ffdd44", "b80000", "b80000", "b80000"],
        ["ffdd44", "b80000", "b80000", "b80000"],
        ["b80000", "ffdd44", "ffdd44", "ffdd44"]
    ],
    "GWS Giants": [
        ["202830", "202830", "202830", "202830"],
        ["202830", "ff7700", "ff7700", "ff7700"],
        ["ff7700", "202830", "202830", "202830"],
        ["ff7700", "202830", "202830", "202830"],
        ["ff7700", "202830", "202830", "ff7700"],
        ["ff7700", "202830", "202830", "ff7700"],
        ["ff7700", "ff7700", "ff7700", "ff7700"],
        ["202830", "202830", "202830", "202830"]
    ],
    "Hawthorn Hawks": [
        ["ffcc00", "ffcc00", "ffcc00", "ffcc00"],
        ["ffcc00", "ffcc00", "542404", "542404"],
        ["ffcc00", "542404", "000000", "542404"],
        ["542404", "542404", "542404", "542404"],
        ["542404", "ffcc00", "542404", "542404"],
        ["ffcc00", "ffcc00", "ffcc00", "542404"],
        ["ffcc00", "ffcc00", "ffcc00", "542404"],
        ["ffcc00", "ffcc00", "ffcc00", "ffcc00"]
    ],
    "Melbourne Demons": [
        ["e00414", "e00414", "e00414", "e00414"],
        ["e00414", "e00414", "e00414", "e00414"],
        ["e00414", "e00414", "e00414", "e00414"],
        ["081e34", "e00414", "e00414", "081e34"],
        ["081e34", "081e34", "081e34", "081e34"],
        ["081e34", "081e34", "081e34", "081e34"],
        ["081e34", "081e34", "081e34", "081e34"],
        ["081e34", "081e34", "081e34", "081e34"]
    ],
    "North Melbourne Kangaroos": [
        ["0044b4", "ffffff", "0044b4", "ffffff"],
        ["0044b4", "ffffff", "0044b4", "ffffff"],
        ["0044b4", "ffffff", "0044b4", "ffffff"],
        ["0044b4", "ffffff", "0044b4", "ffffff"],
        ["0044b4", "ffffff", "0044b4", "ffffff"],
        ["0044b4", "ffffff", "0044b4", "ffffff"],
        ["0044b4", "ffffff", "0044b4", "ffffff"],
        ["0044b4", "ffffff", "0044b4", "ffffff"]
    ],
    "Port Adelaide Power": [
        ["000000", "000000", "00f0ff", "00f0ff"],
        ["000000", "00f0ff", "00f0ff", "000000"],
        ["000000", "00f0ff", "00f0ff", "000000"],
        ["00f0ff", "00f0ff", "000000", "000000"],
        ["00f0ff", "00f0ff", "00f0ff", "00f0ff"],
        ["000000", "000000", "00f0ff", "00f0ff"],
        ["000000", "00f0ff", "00f0ff", "000000"],
        ["000000", "00f0ff", "000000", "000000"]
    ],
    "Richmond Tigers": [
        ["000000", "000000", "ffcc00", "ffcc00"],
        ["000000", "000000", "ffcc00", "ffcc00"],
        ["000000", "000000", "ffcc00", "ffcc00"],
        ["000000", "ffcc00", "ffcc00", "000000"],
        ["000000", "ffcc00", "ffcc00", "000000"],
        ["ffcc00", "ffcc00", "000000", "000000"],
        ["ffcc00", "ffcc00", "000000", "000000"],
        ["ffcc00", "ffcc00", "000000", "000000"]
    ],
    "St Kilda Saints": [
        ["f01c24", "f01c24", "f01c24", "f01c24"],
        ["ffffff", "000000", "000000", "ffffff"],
        ["000000", "000000", "000000", "000000"],
        ["000000", "000000", "000000", "000000"],
        ["ffffff", "000000", "000000", "ffffff"],
        ["ffffff", "000000", "000000", "ffffff"],
        ["ffffff", "000000", "000000", "ffffff"],
        ["ffffff", "000000", "000000", "ffffff"]
    ],
    "Sydney Swans": [
        ["e0241c", "e0241c", "e0241c", "e0241c"],
        ["e0241c", "ffffff", "ffffff", "e0241c"],
        ["ffffff", "e0241c", "e0241c", "ffffff"],
        ["e0241c", "ffffff", "e0241c", "e0241c"],
        ["e0241c", "e0241c", "ffffff", "e0241c"],
        ["e0241c", "ffffff", "ffffff", "ffffff"],
        ["ffffff", "ffffff", "ffffff", "ffffff"],
        ["ffffff", "ffffff", "ffffff", "e0241c"]
    ],
    "West Coast Eagles": [
        ["003894", "003894", "003894", "003894"],
        ["ffaa00", "ffaa00", "003894", "003894"],
        ["ffaa00", "000000", "ffaa00", "003894"],
        ["ffaa00", "ffaa00", "ffaa00", "ffaa00"],
        ["ffaa00", "ffaa00", "003894", "ffaa00"],
        ["ffaa00", "003894", "003894", "003894"],
        ["ffaa00", "003894", "003894", "003894"],
        ["003894", "003894", "003894", "003894"]
    ],
    "Western Bulldogs": [
        ["003cb4", "003cb4", "003cb4", "003cb4"],
        ["003cb4", "003cb4", "003cb4", "003cb4"],
        ["c41024", "c41024", "c41024", "c41024"],
        ["c41024", "c41024", "c41024", "c41024"],
        ["003cb4", "003cb4", "003cb4", "003cb4"],
        ["ffffff", "ffffff", "ffffff", "ffffff"],
        ["ffffff", "ffffff", "ffffff", "ffffff"],
        ["003cb4", "003cb4", "003cb4", "003cb4"]
    ]
}

TEAM_NAME_MAPPING = {
    "adelaide": "Adelaide Crows",
    "brisbane lions": "Brisbane Lions",
    "brisbane": "Brisbane Lions",
    "carlton": "Carlton",
    "collingwood": "Collingwood Magpies",
    "essendon": "Essendon",
    "fremantle": "Fremantle Dockers",
    "geelong": "Geelong Cats",
    "gold coast": "Gold Coast Suns",
    "gws": "GWS Giants",
    "greater western sydney": "GWS Giants",
    "giants": "GWS Giants",
    "hawthorn": "Hawthorn Hawks",
    "melbourne": "Melbourne Demons",
    "north melbourne": "North Melbourne Kangaroos",
    "port adelaide": "Port Adelaide Power",
    "richmond": "Richmond Tigers",
    "st kilda": "St Kilda Saints",
    "sydney": "Sydney Swans",
    "swans": "Sydney Swans",
    "west coast": "West Coast Eagles",
    "western bulldogs": "Western Bulldogs",
    "bulldogs": "Western Bulldogs"
}

# digit_colour, background_colour
TEAM_COLOURS = {
    "Adelaide Crows":            ("ffaa00", "12182b"),
    "Brisbane Lions":            ("e6b85c", "800040"),
    "Carlton":                   ("ffffff", "081e2b"),
    "Collingwood Magpies":       ("ffffff", "000000"),
    "Essendon":                  ("cc0c24", "000000"),
    "Fremantle Dockers":         ("8C00FF", "000000"),  # purple on black (stealth)
    "Geelong Cats":              ("00386F", "E1E1E1"),  # navy on white
    "Gold Coast Suns":           ("ffdd44", "b80000"),
    "GWS Giants":                ("ff7700", "202830"),  # orange on charcoal
    "Hawthorn Hawks":            ("ffcc00", "542404"),
    "Melbourne Demons":          ("e00414", "081e34"),
    "North Melbourne Kangaroos": ("ffffff", "0044b4"),
    "Port Adelaide Power":       ("00f0ff", "000000"),
    "Richmond Tigers":           ("ffcc00", "000000"),
    "St Kilda Saints":           ("ffffff", "f01c24"),
    "Sydney Swans":              ("e0241c", "ffffff"),
    "West Coast Eagles":         ("ffaa00", "003894"),
    "Western Bulldogs":          ("e00414", "003cb4"),
}

# Optional accent colour painted across the top 3 rows behind the score digits
# when this team is leading (Brisbane's blue band).
TEAM_OVERLAY_BAND = {
    "Brisbane Lions": "005eb8",
}
