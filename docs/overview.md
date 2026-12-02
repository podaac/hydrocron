# Overview

Hydrocron's main API endpoint, [timeseries/](/timeseries), returns the time series of SWOT observations for river reaches, nodes, and lakes.

## Feature ID

The main timeseries endpoint allows users to search by feature ID.

River reach and node ID numbers are defined in the [SWOT River Database (SWORD)](https://doi.org/10.1029/2021WR030054),
and can be browsed using the [SWORD Explorer Interactive Dashboard](https://www.swordexplorer.com/).

Lake ID numbers are defined in the PLD (Prior Lake Database) and can be located in the SWOT shapefiles, see [SWOT Product Description Document for the L2_HR_LakeSP Dataset](https://www.earthdata.nasa.gov/data/catalog/pocloud-swot-l2-hr-lakesp-d-d) for more information on lake identifiers.

SWOT may observe lakes and rivers that do not have an ID in the prior databases. In those cases, hydrology features are added to the Unassigned Lakes data product.
Hydrocron does not currently support Unassigned rivers and lakes.

Hydrocron currently includes data from these datasets:

- Reach and node shapefiles from the Level 2 KaRIn high rate river single pass vector product (SWOT_L2_HR_RiverSP_D)
- PLD-oriented shapefiles from the Level 2 KaRIn high rate lake single pass vector product (SWOT_L2_HR_LakeSP_D)
- River reach discharge from the SWOT Level 4 Sword of Science (SoS) River Discharge Products, Version 3 (SWOT_L4_HR_DAWG_SOS_DISCHARGE_V3)

The Level 4 SoS Discharge (Version 3) fields are available only on river reaches in the Version 2.0 collection (SWORD v16). As of December 1, 2026, Version 2.0 reaches serve only the [Version 2.0 reach fields](#version-2-0-reach-fields) (reach ID, SoS Discharge, times, some SWORD fields); Version 2.0 node and lake data are retired. See the [discharge guide](user-guide/discharge.md) for details.

See this NASA Earthdata [page](https://www.earthdata.nasa.gov/data/platforms/space-based-platforms/swot/data-access-tools) for more information on SWOT datasets.

## Limitations

Data return size is limited to **6 MB**. If your query response is larger than this a 413 error will be returned.

Requests for a reach together with its nodes ([`node_fields`](#node_fields)) are also limited to **25,000 node rows** in the requested time range; above that a 413 error is returned. Reduce the time range to fit.

**For Lake data:** Due to the size of the original polygon in the lake (L2_HR_LakeSP) shapefiles, we are only returning the calculated center point of the lake. This is to facilitate conformance with the GeoJSON specification and center points should not be considered accurate.

## Citation

Cite Hydrocron using the following DOI: [10.5281/zenodo.11176233](https://doi.org/10.5281/zenodo.11176233).
