# Dataset input folder

The competition dataset was **not available** in the workspace where this repository was generated, and catalogue
records are never invented. Copy the provided files here **unchanged** (byte-for-byte):

    restaurants.json  restaurants.csv  dishes.json  dishes.csv  intents.json  README.md
    (dishes(1).json / dishes(1).csv are accepted aliases for dishes.json / dishes.csv)

The provided `README.md` describes the dataset and is separate from the project README at the repository root.

Windows:  `Copy-Item "$HOME\Downloads\dataset\*" .\dataset\`

Then: `python -m scripts.seed_database` (strict validation: 120 restaurants R001-R120, 3,000 dishes D0001-D3000, 25 per
restaurant, 6 cities, 40 intents; JSON is seeded, CSV only cross-checked).
