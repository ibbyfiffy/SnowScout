# Local mountain and ski area datasets

## Ski resort index

The application reads `ski_resorts.sqlite3` from this directory. It does not download or refresh resort data at startup or during an investigation. To regenerate the database, download the OpenSkiData ski-area GeoJSON and its snapshot metadata, then run the importer:

```powershell
$geojson = Join-Path $env:TEMP 'ski_areas.geojson'
$metadata = Join-Path $env:TEMP 'openskidata-metadata.json'
Invoke-WebRequest 'https://tiles.openskimap.org/geojson/ski_areas.geojson' -OutFile $geojson
Invoke-WebRequest 'https://tiles.openskimap.org/metadata.json' -OutFile $metadata
python backend/scripts/import_ski_resorts.py $geojson --metadata $metadata
```

The importer retains named United States features tagged for downhill skiing, deduplicates by upstream source identifier and resort location, and stores the imported snapshot version, UTC import date, record/state/elevation counts, and source checksum. It prefers a highest-elevation 3D geometry coordinate when supplied; the current source has no 3D resort coordinates, so it uses OpenSkiData's representative viewport center and retains its mapped maximum elevation when available.

The dataset is OpenSkiData / OpenSkiMap, built from OpenStreetMap and Skimap.org records, with place data from Who's On First and elevation augmentation from Mapterhorn. OpenSkiData states that the data is licensed under the Open Database License (ODbL) 1.0; attribution is required, and distributed derivative databases must comply with the share-alike terms. The application attribution is: “Data from OpenSkiData / OpenSkiMap.org, © OpenStreetMap contributors (ODbL), Skimap.org, Who's On First, © Mapterhorn.” See [OpenSkiData's license and attribution terms](https://www.openskidata.org/) before redistributing the database.

The December 1, 2026 import contains 1,063 named US downhill resort records across 44 states; 593 records include mapped maximum elevation. OpenSkiData's national coverage does not imply a downhill resort exists or is mapped in every state.

## GNIS summit index

The separate `gnis_summits.sqlite3` database is generated from the official USGS GNIS Domestic Names national text archive using `backend/scripts/import_gnis_summits.py`. See that script's `--help` output for its source-file and output-path arguments. GNIS records represent summit locations; the Domestic Names source does not supply elevations.
