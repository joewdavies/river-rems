# River REMs

![Nine stretches of river, coloured by height above the river](docs/sheet.jpg)

Maps of European rivers from open lidar, as relative elevation models (REMs): colours show the height above the river
instead of above the sea, which brings out old channels, scroll bars and terraces. The method is Dan Coe's
[IDW tutorial](https://dancoecarto.com/creating-rems-in-qgis-the-idw-method), as a script.

    conda env create -f environment.yml
    conda activate river-rems
    python rem.py loire-digoin        # downloads, then output/<name>/rem.tif
    python render.py loire-digoin 4   # quick preview.jpg
    python render.py loire-digoin     # map.png in full size and map.jpg
    python render.py loire-digoin portrait  # portrait.jpg, 4:5 for phones
    python animate.py loire-digoin    # reveal.gif: the phone map lights up from the river to the hills. Add mp4 for a video
    python animate.py loire-digoin story  # story.mp4 and the still story.jpg, 9:16 for Instagram Stories
    python sheet.py                   # all rivers on one sheet: same scale, same 0 to 10 m for all
    python sheet.py portrait          # the same for phones, 4:5
    python test_rem.py

Maps so far: Loire at Digoin (teal), Rhine at Speyer (ember), Danube at Straubing (violet), Garonne at Castelsarrasin (forest),
Severn south of Welshpool (rose), Wye at Glasbury (cobalt), Trent at Newark (gold), Danube at Vienna (violet), Ebro near Calahorra (olive).

Rivers are entries in `rivers.py`. The fonts are those of Windows. The minimaps need three files of Natural Earth (public domain) in
`data/natural-earth`: ne_10m_admin_0_countries, ne_10m_rivers_lake_centerlines and ne_10m_rivers_europe, as .geojson.

## Method, and where it differs from the tutorial

| Step | Tutorial (QGIS) | Here |
|---|---|---|
| River line | drawn by hand | OpenStreetMap, from 3 km before the map to 3 km after it, so the edges are right |
| Points | one river width apart (QChainage) | same |
| Water level | height at the point | 20th percentile within half a river width, then made to never rise downstream |
| Interpolation | IDW at 10 times the cell size | same, but power 3: about half the error far from the river compared with power 2 |
| Resample, subtract | bilinear, DEM − surface | same |
| Colours | light to dark, 0 to 10 m or 0 to 5 m | 0 to 10 m, not linear: more colours for the first metres |
| Hillshade | z factor 5, soft light | same, from four directions, weaker on hills, none on the water |

Colours: every river has its own hue, but all palettes in `render.py` have the same steps of lightness (made in OKLCH, checked by
`test_rem.py`), so they work in grey and for colour blind people, and the maps form a series. No rainbow, no diverging ramps:
height above the river has one direction. `top` in `rivers.py` is 10 m, 14 m where the valley floor is high (Garonne) and 5 m where it is low (Severn).

Map rules: water names in italics
along their course with a flow arrow, title and legend on dark ground, and always a legend, scale, north and credits.

## Sources

A river has either a WMS that gives real heights (France), files per km² (German states), or one or more large files read in windows (Wales, Austria). Check the type of the numbers first:
the WCS of Baden-Württemberg gives whole metres, which is useless here, so its files are used. The Polish service did not answer.
The service of the Environment Agency (England) refuses many requests in a row, so a map there needs slow, single requests.
The national service of Spain gives whole metres too; the one of Navarre gives exact heights, at most 1000 x 1000 at a time.
Where two states meet, `rem.py` prints the height difference between them.

## Limits

- Behind flood banks the land can be as low as the river, and is then as pale as water (Severn below Welshpool).
- A dam in the reach makes the zero level jump: choose the frame above or below it, or set `dam`.
- Vienna uses `dam`: above the Freudenau dam the Danube stands several metres too high, so there the zero level is an estimate that goes on
  upstream with the slope of the free river below the dam (0.4 m per km). The Danube, New Danube, Old Danube and Danube Canal
  have the colour of water from OpenStreetMap outlines (`waters`), not from their height.
- At Newark the Trent has two channels. Zero is the one past Kelham; the one through the town is held up by weirs and looks higher.
- Heights are above the *mapped* river. In a tributary valley they are still measured from the main river.
- Everything less than 0.4 m above the river has the colour of the water: low gravel bars, and gravel pits too.
- Far from the river the zero level is a guess: roughly 0.3 m off at 1.5 km, where the river falls 0.5 m per km.
- Steep, dammed, tidal or braided reaches suit this method less. Coe's
  [cross-section method](https://dancoecarto.com/creating-rems-in-qgis-the-cross-section-method) is the alternative.

## Credits and licences

Method: Dan Coe's REM tutorials, linked at the end of this page.

All elevation data were downloaded on 28 December 2026 and changed: heights were recalculated relative to the river, then coloured and shaded.
The data owners do not endorse these maps. This covers the picture above and the maps listed here.

| Maps | Source | Licence |
|---|---|---|
| Loire, Garonne | IGN, [MNT LiDAR HD](https://www.data.gouv.fr/datasets/mnt-lidar-hd), listed there as last updated on 30 September 2026 | [Licence Ouverte 2.0](https://www.etalab.gouv.fr/wp-content/uploads/2018/11/open-licence.pdf) |
| Rhine, west bank | © GeoBasis-DE / LVermGeoRP 2026, dl-de/by-2-0, [www.lvermgeo.rlp.de](https://lvermgeo.rlp.de/geodaten-geoshop/open-data/) [Daten bearbeitet] | [dl-de/by-2-0](https://www.govdata.de/dl-de/by-2-0) |
| Rhine, east bank | Datenquelle: LGL, [www.lgl-bw.de](https://www.lgl-bw.de/Produkte/Open-Data/), dl-de/by-2-0, changed | [dl-de/by-2-0](https://www.govdata.de/dl-de/by-2-0) |
| Danube at Straubing | Bayerische Vermessungsverwaltung – [www.geodaten.bayern.de](https://geodaten.bayern.de/opengeodata/OpenDataDetail.html?pn=dgm1), changed | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Danube at Vienna | © BEV, [ALS DTM 1 m, reference date 15 September 2024](https://data.bev.gv.at/geonetwork/srv/api/records/5ce253fc-b7c5-4362-97af-6556c18a45d9), changed | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Severn, Wye | Welsh Government and Natural Resources Wales, via [DataMapWales](https://datamap.gov.wales/maps/lidar-data-download/). Contains public sector information licensed under the Open Government Licence v3.0 | [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| Trent | © Environment Agency copyright and/or database right, [LIDAR Composite DTM 1 m](https://www.data.gov.uk/search?q=LIDAR+Composite+DTM+1m). Contains public sector information licensed under the Open Government Licence v3.0 | [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| Ebro | © Gobierno de Navarra, [IDENA](https://idena.navarra.es), changed | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

River lines, water outlines and names: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the Open Database License.
Minimaps: made with [Natural Earth](https://www.naturalearthdata.com), public domain.

## Tutorials read

[Preparing lidar DEMs](https://dancoecarto.com/downloading-and-preparing-lidar-dems-for-rem-processing) ·
[IDW method](https://dancoecarto.com/creating-rems-in-qgis-the-idw-method) ·
[Cross-section method](https://dancoecarto.com/creating-rems-in-qgis-the-cross-section-method) ·
[Exporting images](https://dancoecarto.com/exporting-images-from-qgis)
