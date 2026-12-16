"""
Tests for API queries
"""
import csv
import datetime
import os
import pathlib

import pytest
import geojson
import geopandas as gpd
import json
import numpy as np
from numpy.testing import assert_almost_equal

from tests.geojson_validation import assert_valid_geojson


def test_timeseries_lambda_handler_json_reach(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sword_version,collection_shortname"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_geojson.json'))
    with open(test_data) as jf:
        expected = json.load(jf)
    assert result['status'] == '200 OK' and \
           json.loads(json.dumps(result['results']['geojson'])) == expected
    assert_valid_geojson(result['results']['geojson'])


def test_timeseries_lambda_handler_json_lake_2_0_retired(hydrocron_api):
    """
    Test the lambda handler returns 410 for Version 2.0 lake data, even though the 2.0 lake table still has rows
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "PriorLake",
            "feature_id": "9120274662",
            "start_time": "2024-06-22T00:00:00-00:00",
            "end_time": "2024-07-13T23:59:59-00:00",
            "output": "geojson",
            "collection_name": "SWOT_L2_HR_LakeSP_2.0",
            "fields": "lake_id,time_str,wse,area_total,quality_f,collection_shortname,crid,PLD_version,range_start_time"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as exc_info:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(exc_info.value) == ('410: PriorLake data for SWOT_L2_HR_LakeSP_2.0 has been retired from Hydrocron. '
                                   'Use collection_name=SWOT_L2_HR_LakeSP_D')


def test_timeseries_lambda_handler_validate_geojson_reach(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint response for valid GeoJSON
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "57203000041",
            "start_time": "2026-04-01T00:00:00Z",
            "end_time": "2026-04-30T00:00:00Z",
            "output": "geojson",
            "collection_name": "SWOT_L2_HR_RiverSP_D",
            "fields": "reach_id,time_str,wse,slope,time"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert geojson.loads(json.dumps((result['results']['geojson']))).is_valid
    assert_valid_geojson(result['results']['geojson'])


def test_timeseries_lambda_handler_csv(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """

    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sword_version,collection_shortname,geometry"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert result['status'] == '200 OK'
    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__))).joinpath('test_data').joinpath('api_query_results_csv.csv'))
    with open(test_data) as csv_file:
        csv_reader = csv.reader(csv_file, delimiter=',', quotechar=None)
        row_str = ""
        for row in csv_reader:
            row_str += f"{','.join(row)}\n"

    assert result['results']['csv'] == row_str


def test_timeseries_row_at_end_time_returned(hydrocron_api):
    """
    A row stored exactly at end_time is returned, with end_time in Z or as a UTC offset. Before the UTC fix,
    times kept a numeric offset ('...+0000' for UTC, '...-0700' for -07:00), which sorts before the stored
    '...Z', so the row at end_time was missed.
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """

    import hydrocron.api.controllers.timeseries

    def query_times(start_time, end_time):
        event = {
            "body": {
                "feature": "Reach",
                "feature_id": "71224100223",
                "start_time": start_time,
                "end_time": end_time,
                "output": "csv",
                "collection_name": "SWOT_L2_HR_RiverSP_2.0",
                "fields": "reach_id,range_start_time"
            },
            "headers": {
                "User-Agent": "curl/8.4.0",
                "X-Forwarded-For": "123.456.789.000"
            }
        }
        result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
        return [row['range_start_time'] for row in csv.DictReader(result['results']['csv'].splitlines())]

    last_time = max(query_times("2023-06-04T00:00:00Z", "2023-06-23T00:00:00Z"))
    last = datetime.datetime.strptime(last_time, "%Y-%m-%dT%H:%M:%SZ")
    last_minus_7 = (last - datetime.timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%S") + "-07:00"

    assert last_time in query_times("2023-06-04T00:00:00Z", last_time)
    assert last_time in query_times("2023-06-04T00:00:00Z", last_minus_7)


def test_timeseries_convert_to_df_lake(hydrocron_api):
    """
    Test conver_to_df function to make sure it creates a correctly formatted
    GeoDataFrame.
    """
    import hydrocron.api.controllers.timeseries

    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_items_lake.json'))
    with open(test_data) as jf:
        items = json.load(jf)
    gdf = hydrocron.api.controllers.timeseries.convert_to_df(items)
    assert_almost_equal(np.array([-999999999999.0, -999999999999.0], dtype=np.float64),
                        gdf['wse'].to_numpy().astype(np.float64))
    assert_almost_equal(np.array([68.693765, 68.693765], dtype=np.float64),
                        gdf['p_lat'].to_numpy().astype(np.float64))
    assert_almost_equal(np.array([-999999999999.0, -999999999999.0], dtype=np.float64),
                        gdf['time'].to_numpy().astype(np.float64))
    geo_array = gpd.points_from_xy(x=[-20.455824376849105, -20.455824376849105],
                                   y=[-25.566241858842833, -25.566241858842833]).to_numpy()
    assert str(geo_array) == str(gdf['geometry'].to_numpy())


def test_timeseries_convert_to_df_node():
    """
    Test conver_to_df function to make sure it creates a correctly formatted
    GeoDataFrame.
    """
    import hydrocron.api.controllers.timeseries

    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_items_node.json'))
    with open(test_data) as jf:
        items = json.load(jf)
    gdf = hydrocron.api.controllers.timeseries.convert_to_df(items)
    assert_almost_equal(np.array([319.3727, 321.95384, 320.88183], dtype=np.float64),
                        gdf['wse'].to_numpy().astype(np.float64))
    assert_almost_equal(np.array([-999999999999.0, -999999999999.0, -999999999999.0], dtype=np.float64),
                        gdf['width'].to_numpy().astype(np.float64))
    assert_almost_equal(np.array([735105930.351, 735449281.545, 735792633.34], dtype=np.float64),
                        gdf['time'].to_numpy().astype(np.float64))
    geo_array = gpd.points_from_xy(x=[-95.060448, -95.060448, -95.060448],
                                   y=[49.359134, 49.359134, 49.359134]).to_numpy()
    assert str(geo_array) == str(gdf['geometry'].to_numpy())


def test_timeseries_convert_to_df_reach():
    """
    Test conver_to_df function to make sure it creates a correctly formatted
    GeoDataFrame.
    """
    import hydrocron.api.controllers.timeseries

    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_items_reach.json'))
    with open(test_data) as jf:
        items = json.load(jf)
    gdf = hydrocron.api.controllers.timeseries.convert_to_df(items)
    assert_almost_equal(np.array([320.2114, 322.3147, 323.3131], dtype=np.float64),
                        gdf['wse'].to_numpy().astype(np.float64))
    assert_almost_equal(np.array([-999999999999.0, -999999999999.0, -999999999999.0], dtype=np.float64),
                        gdf['width'].to_numpy().astype(np.float64))
    assert_almost_equal(np.array([-999999999999.0, -999999999999.0, -999999999999.0], dtype=np.float64),
                        gdf['slope'].to_numpy().astype(np.float64))


def test_add_units():
    """
    Test add_units function.
    """

    import hydrocron.api.controllers.timeseries

    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_items_reach.json'))
    with open(test_data) as jf:
        items = json.load(jf)
    gdf = hydrocron.api.controllers.timeseries.convert_to_df(items)

    columns = ["reach_id", "wse", "width", "slope", "slope2", "geometry"]
    columns = hydrocron.api.controllers.timeseries.add_units(gdf, columns)

    expected_columns = ["reach_id", "wse", "width", "slope", "slope2", "geometry", "wse_units", "width_units",
                        "slope_units", "slope2_units"]
    assert expected_columns == columns


def test_add_units_sos_discharge():
    """SoS discharge fields get constant units (m^3/s) injected, since they are not stored per row."""
    import hydrocron.api.controllers.timeseries

    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_items_reach.json'))
    with open(test_data) as jf:
        items = json.load(jf)
    gdf = hydrocron.api.controllers.timeseries.convert_to_df(items)

    columns = ["reach_id", "sos_consensus_q", "swot_discharge_reanalysis", "geometry"]
    result = hydrocron.api.controllers.timeseries.add_units(gdf, columns)

    assert "sos_consensus_q_units" in result
    assert "swot_discharge_reanalysis_units" in result
    assert (gdf["sos_consensus_q_units"] == "m^3/s").all()
    assert (gdf["swot_discharge_reanalysis_units"] == "m^3/s").all()


def test_timeseries_lambda_handler_missing():
    """
    Test the lambda handler for the timeseries endpoint for missing parameters
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {},
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }
    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(e.value).startswith("400: No parameters given. Example: /timeseries?feature=Reach&")

    event = {
        "body": {
            "feature": "Reach",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "fields": "reach_id,time_str,wse,geometry"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }
    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(e.value) == "400: Missing required parameter: feature_id"


def test_timeseries_lambda_handler_feature():
    """
    Test the lambda handler for the timeseries endpoint for feature parameter
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "River",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "fields": "reach_id,time_str,wse,geometry"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(e.value) == "400: feature 'River' is not valid. Use Reach, Node, or PriorLake (case-sensitive)."


def test_timeseries_lambda_handler_feature_id():
    """
    Test the lambda handler for the timeseries endpoint for feature_id parameter
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "7122ff4100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "fields": "reach_id,time_str,wse,geometry"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(e.value) == "400: feature_id '7122ff4100223' must be digits only."


def test_timeseries_lambda_handler_dates():
    """
    Test the lambda handler for the timeseries endpoint for start_time and
    end_time parameters
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023/06/04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "fields": "reach_id,time_str,wse,geometry"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(e.value) == "400: start_time '2023/06/04T00:00:00Z' is not valid. Use YYYY-MM-DDTHH:MM:SSZ"


def test_timeseries_lambda_handler_output():
    """
    Test the lambda handler for the timeseries output parameters
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "txt",
            "fields": "reach_id,time_str,wse,geometry"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(e.value) == "400: output 'txt' is not valid. Use csv, geojson, or csv_file"


def test_timeseries_lambda_handler_fields():
    """
    Test the lambda handler for the timeseries output parameters
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "fields": "reach_id,time_str,wse,geometry,height"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(e.value) == ("400: Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: height (unknown). "
                            "Valid fields: https://podaac.github.io/hydrocron/user-guide/fields")


def test_timeseries_lambda_handler_not_found():
    """
    Test the lambda handler for cases where the identifier is not found in the
    database.
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100227",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "fields": "reach_id,time_str,wse,geometry,height"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
        assert "400: Results with the specified Feature ID 71224100227 were not found" in str(e.value)


def _lambda_handler_with_large_records(monkeypatch, output, fields, compact="false", row_count=3000):
    """Invoke lambda_handler against `row_count` records whose raw geometry is large.

    Each record carries a full-resolution LINESTRING geometry, so an uncompact geojson response far
    exceeds 6MB while a narrow CSV response (or a compacted geojson response) does not. Exercises the
    final-response size guard. Returns the lambda_handler result, or raises RequestError on a 413.
    """
    import hydrocron.api.controllers.timeseries
    from hydrocron.api.data_access.db import DynamoDataRepository

    big_geometry = "LINESTRING (" + ", ".join(["-127.330039 54.992390"] * 300) + ")"
    row = {
        "reach_id": "81181700021", "time_str": "2024-01-01T00:00:00Z",
        "wse": "386.9557", "slope": "-0.0019823218", "geometry": big_geometry,
    }
    big_results = {"Items": [dict(row) for _ in range(row_count)]}
    monkeypatch.setattr(
        DynamoDataRepository, "get_series_by_feature_id",
        lambda self, *args, **kwargs: big_results,
    )

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "81181700021",
            "start_time": "2023-10-01T00:00:00Z",
            "end_time": "2026-06-03T00:00:00Z",
            "output": output,
            "compact": compact,
            "collection_name": "SWOT_L2_HR_RiverSP_D",
            "fields": fields,
        },
        "headers": {"User-Agent": "pytest", "X-Forwarded-For": "127.0.0.1"},
    }
    return hydrocron.api.controllers.timeseries.lambda_handler(event, "_")


def test_timeseries_413_when_response_exceeds_limit(hydrocron_api, monkeypatch):
    """An uncompact geojson response over the limit raises a 413 reporting the size and a hint."""
    import hydrocron.api.controllers.timeseries

    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as exc_info:
        _lambda_handler_with_large_records(monkeypatch, "geojson", "reach_id,time_str,wse,slope")

    message = str(exc_info.value)
    assert "exceeding the 6MB limit" in message
    assert "MB (" in message  # reports the actual response size and hit count


def test_timeseries_no_413_when_response_small_despite_large_records(hydrocron_api, monkeypatch):
    """A CSV request for a few narrow fields must not 413 just because the underlying records are large.

    Regression: the guard must measure the final response (requested fields only, no geometry), not the
    raw records. The same oversized records that trip the geojson 413 above stay well under the limit as
    a CSV of reach_id,time_str,wse, so the request must succeed.
    """
    result = _lambda_handler_with_large_records(monkeypatch, "csv", "reach_id,time_str,wse")

    assert result["status"] == "200 OK"
    assert result["hits"] == 3000
    assert "reach_id,time_str,wse" in result["results"]["csv"]


def test_timeseries_compact_geojson_not_413_when_uncompact_would_exceed(hydrocron_api, monkeypatch):
    """Compact GeoJSON is sized after compaction, so a request whose uncompact form exceeds the limit
    but whose compacted response (a single aggregated feature) is small must succeed.
    """
    result = _lambda_handler_with_large_records(monkeypatch, "geojson", "reach_id,time_str,wse,slope", compact="true")

    assert result["status"] == "200 OK"
    assert result["results"]["geojson"]["type"] == "FeatureCollection"


def _runtime_size(result):
    """Response size as the Lambda Python 3.12+ runtime serializes it (JSON, Unicode unescaped)."""
    return len(json.dumps(result, ensure_ascii=False).encode('utf-8'))


def _size_event(accept=None, **body):
    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "57203000041",
            "start_time": "2026-04-01T00:00:00Z",
            "end_time": "2026-04-30T00:00:00Z",
            "collection_name": "SWOT_L2_HR_RiverSP_D",
            "fields": "reach_id,time_str,wse",
            **body
        },
        "headers": {"User-Agent": "pytest", "X-Forwarded-For": "127.0.0.1"}
    }
    if accept:
        event["headers"]["Accept"] = accept
    return event


def _assert_413_boundary(monkeypatch, event, size):
    """At the limit: 200 (same response). One byte under: 413."""
    import hydrocron.api.controllers.timeseries

    monkeypatch.setattr(hydrocron.api.controllers.timeseries, 'MAX_RESPONSE_SIZE_BYTES', size)
    assert _runtime_size(hydrocron.api.controllers.timeseries.lambda_handler(event, "_")) == size

    monkeypatch.setattr(hydrocron.api.controllers.timeseries, 'MAX_RESPONSE_SIZE_BYTES', size - 1)
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as exc_info:
        hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert str(exc_info.value).startswith('413: Query response is')


def test_timeseries_413_csv_string_measured_json_encoded(hydrocron_api, monkeypatch):
    """A raw CSV response (Accept: text/csv) is sized JSON-encoded, as Lambda returns it.

    Regression: the raw string undercounts (Lambda adds quotes and escapes each newline), so a CSV
    that fits raw but not encoded must 413 instead of failing at Lambda.
    """
    import hydrocron.api.controllers.timeseries

    event = _size_event(accept="text/csv")
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    raw_size = len(result.encode('utf-8'))
    encoded_size = _runtime_size(result)
    assert encoded_size == raw_size + 2 + result.count('\n')   # quotes + one extra byte per escaped newline

    _assert_413_boundary(monkeypatch, event, encoded_size)

    # Fits raw, too big encoded -> 413
    monkeypatch.setattr(hydrocron.api.controllers.timeseries, 'MAX_RESPONSE_SIZE_BYTES', raw_size)
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError):
        hydrocron.api.controllers.timeseries.lambda_handler(event, "_")


def test_timeseries_413_unicode_measured_unescaped(hydrocron_api, monkeypatch):
    """Non-ASCII text is sized unescaped (Python 3.12+ runtime), not as \\uXXXX escapes."""
    import hydrocron.api.controllers.timeseries
    from hydrocron.api.data_access.db import DynamoDataRepository

    rows = {"Items": [{"reach_id": "71224100223", "time_str": "2023-06-10T19:39:43Z", "river_name": "Río São Ñandú",
                       "geometry": "LINESTRING (0 0, 1 1)"}]}
    monkeypatch.setattr(DynamoDataRepository, "get_series_by_feature_id", lambda self, *args, **kwargs: rows)
    event = _size_event(accept="application/geo+json", fields="reach_id,time_str,river_name")

    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    size = _runtime_size(result)
    assert len(json.dumps(result).encode('utf-8')) > size   # escaped form is bigger

    _assert_413_boundary(monkeypatch, event, size)


def test_timeseries_413_csv_file_wrapper(hydrocron_api, monkeypatch):
    """output=csv_file is sized as the download wrapper dict Lambda returns."""
    import hydrocron.api.controllers.timeseries

    event = _size_event(output="csv_file")
    size = _runtime_size(hydrocron.api.controllers.timeseries.lambda_handler(event, "_"))
    _assert_413_boundary(monkeypatch, event, size)


def test_timeseries_413_reach_and_nodes(hydrocron_api, monkeypatch):
    """Reach + node responses go through the same size check."""
    import hydrocron.api.controllers.timeseries

    event = _size_event(accept="text/csv", node_fields="node_id,time_str,wse")
    size = _runtime_size(hydrocron.api.controllers.timeseries.lambda_handler(event, "_"))
    _assert_413_boundary(monkeypatch, event, size)


def test_timeseries_lambda_handler_elastic_agent():
    """
    Test the lambda handler for cases where invoked by Elastic Agent.
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {},
        "headers": {
            "User-Agent": "Elastic-Heartbeat/7.16.2 (linux; amd64; 3c518f4d17a15dc85bdd68a5a03d5af51d9edd8e; 2021-12-18 21:10:52 +0000 UTC)",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert result == {}


def test_timeseries_lambda_handler_missing_header():
    """
    Test the lambda handler for cases where invoked by Elastic Agent.
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {},
        "headers": {}
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(e.value).startswith("400: Issue encountered with request header")


def test_timeseries_lambda_handler_geojson_accept(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sword_version,collection_shortname",
            "compact": "false"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000",
            "Accept": "application/geo+json"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_geojson.json'))
    with open(test_data) as jf:
        expected = json.load(jf)
    assert json.loads(json.dumps(result)) == expected
    assert_valid_geojson(result)


def test_timeseries_lambda_handler_csv_accept(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """

    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sword_version,collection_shortname,geometry"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000",
            "Accept": "text/csv"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)

    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__))).joinpath('test_data').joinpath('api_query_results_csv.csv'))
    with open(test_data) as csv_file:
        csv_reader = csv.reader(csv_file, delimiter=',', quotechar=None)
        row_str = ""
        for row in csv_reader:
            row_str += f"{','.join(row)}\n"

    assert result == row_str


def test_timeseries_lambda_handler_geojson_accept_output():
    """
    Test the lambda handler for the timeseries endpoint
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "fields": "reach_id,time_str,wse,sword_version,collection_shortname,crid"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000",
            "Accept": "application/geo+json"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert "400: Invalid combination of Accept header (application/geo+json) and output request parameter (geojson)" in str(e.value)


def test_timeseries_lambda_handler_json_no_output(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sword_version,collection_shortname"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_geojson.json'))
    with open(test_data) as jf:
        expected = json.load(jf)
    assert result['status'] == '200 OK' and \
           json.loads(json.dumps(result['results']['geojson'])) == expected


def test_timeseries_lambda_handler_json_multi_accept(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sword_version,collection_shortname"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000",
            "Accept": "image/webp,image/*,*/*;q=0.8"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_geojson.json'))
    with open(test_data) as jf:
        expected = json.load(jf)
    assert result['status'] == '200 OK' and \
           json.loads(json.dumps(result['results']['geojson'])) == expected


def test_timeseries_lambda_handler_unsupported():
    """
    Test the lambda handler for the timeseries endpoint
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "fields": "reach_id,time_str,wse,sword_version,collection_shortname,crid"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000",
            "Accept": "image/jpg"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert "415: Unsupported media type in Accept request header: image/jpg." in str(e.value)


def test_timeseries_lambda_handler_reachid_not_found():
    """
    Test the lambda handler for the timeseries endpoint
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100228",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "fields": "reach_id,time_str,wse,sword_version,collection_shortname,crid"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000",
            "Accept": "image/jpg"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as e:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
        assert "400: Results with the specified Feature ID 71224100228 were not found" in str(e.value)


def test_timeseries_lambda_handler_json_compact(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sword_version,collection_shortname",
            "compact": "true"
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_geojson_compact.json'))
    with open(test_data) as jf:
        expected = json.load(jf)
    assert result['status'] == '200 OK' and \
           json.loads(json.dumps(result['results']['geojson'])) == expected


def test_timeseries_lambda_handler_geojson_accept_compact(hydrocron_api):
    """
    Test the lambda handler for the timeseries endpoint
    Parameters
    ----------
    hydrocron_api: Fixture ensuring the database is configured for the api
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sword_version,collection_shortname",
        },
        "headers": {
            "User-Agent": "curl/8.4.0",
            "X-Forwarded-For": "123.456.789.000",
            "Accept": "application/geo+json"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    test_data = (pathlib.Path(os.path.dirname(os.path.realpath(__file__)))
                 .joinpath('test_data').joinpath('api_query_results_geojson_compact.json'))
    with open(test_data) as jf:
        expected = json.load(jf)
    assert json.loads(json.dumps(result)) == expected


def test_get_collection_name():
    """Test API get_collection_name function.
    """
    os.environ['HYDROCRON_ENV'] = 'test'
    os.environ['HYDROCRON_dynamodb_endpoint_url'] = 'http://localhost:8000'
    os.environ['DEFAULT_RIVER_COLLECTION'] = 'SWOT_L2_HR_RiverSP'
    os.environ['DEFAULT_LAKE_COLLECTION'] = 'SWOT_L2_HR_LakeSP'
    os.environ['DEFAULT_COLLECTION_VERSION'] = 'D'
    import hydrocron.api.controllers.timeseries

    # Default
    event = {
        "headers": {
            "Accept": "text/csv",
            "User-Agent": "me",
            "X-Forwarded-For": "123.456.789"
        },
        "body": {
            "feature": "Reach",
            "feature_id": "78322700021",
            "start_time": "2024-05-16T00:00:00-00:00",
            "end_time": "2024-06-26T23:59:59-00:00",
            "fields": "reach_id,time_str,wse,width,slope,slope2,sword_version,collection_shortname,crid"
        }
    }

    collection_name = hydrocron.api.controllers.timeseries.get_collection_name(event)
    assert collection_name == "SWOT_L2_HR_RiverSP_D"

    # Test 2.0 version
    event = {
        "headers": {
            "Accept": "text/csv",
            "User-Agent": "me",
            "X-Forwarded-For": "123.456.789"
        },
        "body": {
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "feature": "Reach",
            "feature_id": "78322700021",
            "start_time": "2024-05-16T00:00:00-00:00",
            "end_time": "2024-06-26T23:59:59-00:00",
            "fields": "reach_id,time_str,wse,width,slope,slope2,sword_version,collection_shortname,crid"
        }
    }

    collection_name = hydrocron.api.controllers.timeseries.get_collection_name(event)
    assert collection_name == "SWOT_L2_HR_RiverSP_2.0"

    # Test D version (explicit)
    event = {
        "headers": {
            "Accept": "text/csv",
            "User-Agent": "me",
            "X-Forwarded-For": "123.456.789"
        },
        "body": {
            "collection_name": "SWOT_L2_HR_RiverSP_D",
            "feature": "Reach",
            "feature_id": "78322700021",
            "start_time": "2024-05-16T00:00:00-00:00",
            "end_time": "2024-06-26T23:59:59-00:00",
            "fields": "reach_id,time_str,wse,width,slope,slope2,sword_version,collection_shortname,crid"
        }
    }
    collection_name = hydrocron.api.controllers.timeseries.get_collection_name(event)
    assert collection_name == "SWOT_L2_HR_RiverSP_D"


def test_is_fields_valid_wse_sm():
    """
    Test that wse_sm fields are valid for Node requests only.
    These are smoothed WSE fields available in Version D Node data.
    """
    os.environ['HYDROCRON_ENV'] = 'test'
    os.environ['HYDROCRON_dynamodb_endpoint_url'] = 'http://localhost:8000'
    os.environ['DEFAULT_RIVER_COLLECTION'] = 'SWOT_L2_HR_RiverSP'
    os.environ['DEFAULT_LAKE_COLLECTION'] = 'SWOT_L2_HR_LakeSP'
    os.environ['DEFAULT_COLLECTION_VERSION'] = 'D'
    import hydrocron.api.controllers.timeseries

    # Test fields_problems accepts wse_sm for Node with Version D collection
    # (2.0 node data is retired: 410 before the fields check)
    assert not hydrocron.api.controllers.timeseries.fields_problems(
        'fields',
        'Node',
        'node_id,time_str,wse_sm,wse_sm_u,wse_sm_q,wse_sm_q_b',
        'SWOT_L2_HR_RiverSP_D'
    )

    # Test that wse_sm fields are NOT valid for Reach (Node-only fields)
    assert hydrocron.api.controllers.timeseries.fields_problems(
        'fields',
        'Reach',
        'reach_id,time_str,wse_sm',
        'SWOT_L2_HR_RiverSP_D'
    ) == ['Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: wse_sm (Node field; use node_fields).']

    # Test that wse_sm fields are NOT valid for PriorLake
    assert hydrocron.api.controllers.timeseries.fields_problems(
        'fields',
        'PriorLake',
        'lake_id,time_str,wse_sm',
        'SWOT_L2_HR_LakeSP_D'
    ) == ['Invalid fields for PriorLake in SWOT_L2_HR_LakeSP_D: wse_sm (Node field).']


def test_is_fields_valid_qual_f_b():
    """
    Test that qual_f_b field is valid for PriorLake requests only.
    This field is available in Version D PriorLake data.
    """
    os.environ['HYDROCRON_ENV'] = 'test'
    os.environ['HYDROCRON_dynamodb_endpoint_url'] = 'http://localhost:8000'
    os.environ['DEFAULT_RIVER_COLLECTION'] = 'SWOT_L2_HR_RiverSP'
    os.environ['DEFAULT_LAKE_COLLECTION'] = 'SWOT_L2_HR_LakeSP'
    os.environ['DEFAULT_COLLECTION_VERSION'] = 'D'
    import hydrocron.api.controllers.timeseries

    # Test fields_problems accepts qual_f_b for PriorLake with Version D collection
    # (2.0 lake data is retired: 410 before the fields check)
    assert not hydrocron.api.controllers.timeseries.fields_problems(
        'fields',
        'PriorLake',
        'lake_id,time_str,wse,qual_f_b',
        'SWOT_L2_HR_LakeSP_D'
    )

    # Test that qual_f_b field is NOT valid for Reach (PriorLake-only field)
    assert hydrocron.api.controllers.timeseries.fields_problems(
        'fields',
        'Reach',
        'reach_id,time_str,wse,qual_f_b',
        'SWOT_L2_HR_RiverSP_D'
    ) == ['Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: qual_f_b (PriorLake field).']

    # Test that qual_f_b field is NOT valid for Node
    assert hydrocron.api.controllers.timeseries.fields_problems(
        'fields',
        'Node',
        'node_id,time_str,wse,qual_f_b',
        'SWOT_L2_HR_RiverSP_D'
    ) == ['Invalid fields for Node in SWOT_L2_HR_RiverSP_D: qual_f_b (PriorLake field).']


def test_timeseries_node_wse_sm_fields(hydrocron_api):
    """
    Test that wse_sm fields can be queried from Version D Node data.
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Node",
            "feature_id": "31241400580011",
            "start_time": "2026-02-01T00:00:00Z",
            "end_time": "2026-02-28T00:00:00Z",
            "output": "csv",
            "fields": "node_id,time_str,wse,wse_sm,wse_sm_u,wse_sm_q,wse_sm_q_b"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)

    assert result['status'] == '200 OK'
    # Verify wse_sm fields are in the CSV response
    csv_result = result['results']['csv']
    assert 'wse_sm' in csv_result
    assert 'wse_sm_u' in csv_result
    assert 'wse_sm_q' in csv_result
    assert 'wse_sm_q_b' in csv_result


def test_timeseries_priorlake_qual_f_b_field(hydrocron_api):
    """
    Test that qual_f_b field can be queried from Version D PriorLake data.
    """
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "PriorLake",
            "feature_id": "5160001832",
            "start_time": "2025-06-01T00:00:00-00:00",
            "end_time": "2025-06-30T23:59:59-00:00",
            "output": "csv",
            "collection_name": "SWOT_L2_HR_LakeSP_D",
            "fields": "lake_id,time_str,wse,area_total,quality_f,qual_f_b"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)

    assert result['status'] == '200 OK'
    # Verify qual_f_b field is in the CSV response
    csv_result = result['results']['csv']
    assert 'qual_f_b' in csv_result


@pytest.mark.parametrize("collection_name,feature,feature_id,start_time,end_time,id_field", [
    ("SWOT_L2_HR_RiverSP_reach_D",   "Reach", "57203000041",    "2026-04-01T00:00:00Z", "2026-04-30T00:00:00Z", "reach_id"),
    ("SWOT_L2_HR_RiverSP_node_D",    "Node",  "31241400580011", "2026-02-01T00:00:00Z", "2026-02-28T00:00:00Z", "node_id"),
    ("SWOT_L2_HR_RiverSP_reach_2.0", "Reach", "71224100223",    "2023-06-04T00:00:00Z", "2023-06-23T00:00:00Z", "reach_id"),
])
def test_timeseries_child_collection_river(hydrocron_api, collection_name, feature, feature_id, start_time, end_time, id_field):
    """Test that child RiverSP collection names resolve to the correct DynamoDB table and return data (2.0: reach fields only)."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": feature,
            "feature_id": feature_id,
            "start_time": start_time,
            "end_time": end_time,
            "output": "csv",
            "collection_name": collection_name,
            "fields": f"{id_field},time_str" if collection_name.endswith('_2.0') else f"{id_field},time_str,wse"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")

    assert result['status'] == '200 OK'
    assert id_field in result['results']['csv']


@pytest.mark.parametrize("collection_name,feature_id,start_time,end_time", [
    ("SWOT_L2_HR_LakeSP_prior_D",   "5160001832", "2025-06-01T00:00:00-00:00", "2025-06-30T23:59:59-00:00"),
])
def test_timeseries_child_collection_lake(hydrocron_api, collection_name, feature_id, start_time, end_time):
    """Test that child LakeSP collection names resolve to the correct DynamoDB table and return data."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "PriorLake",
            "feature_id": feature_id,
            "start_time": start_time,
            "end_time": end_time,
            "output": "csv",
            "collection_name": collection_name,
            "fields": "lake_id,time_str,wse"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")

    assert result['status'] == '200 OK'
    assert 'lake_id' in result['results']['csv']


@pytest.mark.parametrize("collection_name,feature", [
    ("SWOT_L2_HR_RiverSP_reach_D",   "Node"),
    ("SWOT_L2_HR_RiverSP_reach_D",   "PriorLake"),
    ("SWOT_L2_HR_RiverSP_node_D",    "Reach"),
    ("SWOT_L2_HR_RiverSP_node_D",    "PriorLake"),
    ("SWOT_L2_HR_LakeSP_prior_D",    "Reach"),
    ("SWOT_L2_HR_RiverSP_reach_2.0", "Node"),
    ("SWOT_L2_HR_RiverSP_reach_2.0", "PriorLake"),
    ("SWOT_L2_HR_RiverSP_node_2.0",  "Reach"),
    ("SWOT_L2_HR_LakeSP_prior_2.0",  "Node"),
])
def test_timeseries_child_collection_feature_mismatch(hydrocron_api, collection_name, feature):
    """Test that a mismatched sub-collection and feature type returns a 400 error (before any 2.0 retirement 410)."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": feature,
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv",
            "collection_name": collection_name,
            "fields": "reach_id,time_str,wse"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as exc_info:
        hydrocron.api.controllers.timeseries.lambda_handler(event, "_")

    use = 'SWOT_L2_HR_LakeSP_D' if feature == 'PriorLake' else 'SWOT_L2_HR_RiverSP_D'
    assert str(exc_info.value) == f"400: {collection_name} has no {feature} data. Use collection_name={use}"


def test_is_fields_valid_sos_reach(hydrocron_api):
    """Test that SOS discharge fields are valid for Reach 2.0 requests only."""
    import hydrocron.api.controllers.timeseries

    fields_problems = hydrocron.api.controllers.timeseries.fields_problems

    # SOS fields should be valid for Reach with 2.0 collection
    assert not fields_problems(
        'fields',
        'Reach',
        'reach_id,time_str,sos_consensus_q,sos_hivdi_q,sos_metroman_q,sos_momma_q,sos_sad_q,sos_sic4dvar_q,sos_lakeflow_q,swot_discharge_reanalysis',
        'SWOT_L2_HR_RiverSP_2.0'
    )

    # SOS fields should NOT be valid for Reach with Version D collection
    assert fields_problems('fields', 'Reach', 'reach_id,time_str,sos_consensus_q', 'SWOT_L2_HR_RiverSP_D') == \
        ['Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: sos_consensus_q (only in SWOT_L2_HR_RiverSP_2.0).']

    # swot_discharge_reanalysis should NOT be valid for Version D
    assert fields_problems('fields', 'Reach', 'reach_id,time_str,swot_discharge_reanalysis', 'SWOT_L2_HR_RiverSP_D')

    # SOS fields should NOT be valid for Node or PriorLake (Reach fields)
    assert fields_problems('fields', 'Node', 'node_id,time_str,sos_consensus_q', 'SWOT_L2_HR_RiverSP_D') == \
        ['Invalid fields for Node in SWOT_L2_HR_RiverSP_D: sos_consensus_q (Reach field).']
    assert fields_problems('fields', 'PriorLake', 'lake_id,time_str,sos_consensus_q', 'SWOT_L2_HR_LakeSP_D')


def test_sos_fields_fill_value_when_missing_in_db(hydrocron_api):
    """Test that SOS fields return fill value when not present in DynamoDB via lambda handler."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sos_consensus_q,sos_hivdi_q,sos_metroman_q,sos_momma_q,sos_sad_q,sos_sic4dvar_q,sos_lakeflow_q,swot_discharge_reanalysis"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert result['status'] == '200 OK'
    features = result['results']['geojson']['features']
    assert len(features) > 0
    sos_fields = [
        'sos_consensus_q', 'sos_hivdi_q', 'sos_metroman_q', 'sos_momma_q',
        'sos_sad_q', 'sos_sic4dvar_q', 'sos_lakeflow_q', 'swot_discharge_reanalysis'
    ]
    for feature in features:
        props = feature['properties']
        for field in sos_fields:
            # Value is the fill value (no SoS data ingested)...
            assert props[field] == "-999999999999.0"
            # ...but units are served as constants (m^3/s) regardless of value.
            assert props[f'{field}_units'] == "m^3/s"


def test_sos_fields_with_values(hydrocron_api, restore_items):
    """Test that SOS fields return values when present via lambda handler."""
    import hydrocron.api.controllers.timeseries
    import hydrocron.utils.connection

    # Add SOS values to reach 71224100223 in the test DB (simulating SOS ingest)
    table = hydrocron.utils.connection.dynamodb_resource.Table(
        "hydrocron-swot-reach-table"
    )
    # the seeded tables are shared across the session: restore this item afterwards
    restore_items(table, [{"reach_id": "71224100223", "range_start_time": "2023-06-10T19:33:37Z"}])
    table.update_item(
        Key={"reach_id": "71224100223", "range_start_time": "2023-06-10T19:33:37Z"},
        UpdateExpression="SET sos_consensus_q = :cq, sos_sic4dvar_q = :sq, sos_lakeflow_q = :lq",
        ExpressionAttributeValues={
            ":cq": "460.756",
            ":sq": "513.42",
            ":lq": "21.315",
        }
    )

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,sos_consensus_q,sos_metroman_q,sos_momma_q,sos_sad_q,sos_sic4dvar_q,sos_lakeflow_q,swot_discharge_reanalysis"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }

    context = "_"
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert result['status'] == '200 OK'
    features = result['results']['geojson']['features']
    assert len(features) == 1

    props = features[0]['properties']

    # Fields that were written by simulated SOS ingest
    assert props['sos_consensus_q'] == "460.756"
    assert props['sos_sic4dvar_q'] == "513.42"
    assert props['sos_lakeflow_q'] == "21.315"
    # Fields that were NOT written — should get fill value
    assert props['sos_metroman_q'] == "-999999999999.0"
    assert props['sos_momma_q'] == "-999999999999.0"
    assert props['sos_sad_q'] == "-999999999999.0"
    # Alias should match consensus
    assert props['swot_discharge_reanalysis'] == "460.756"
    assert props['swot_discharge_reanalysis'] == props['sos_consensus_q']

    # Units are served as constants (m^3/s) for every requested SoS discharge field
    for field in ('sos_consensus_q', 'sos_metroman_q', 'sos_momma_q', 'sos_sad_q',
                  'sos_sic4dvar_q', 'sos_lakeflow_q', 'swot_discharge_reanalysis'):
        assert props[f'{field}_units'] == "m^3/s"


@pytest.mark.parametrize("output", ['csv', 'geojson'])
def test_reach_2_0_all_kept_fields(hydrocron_api, output):
    """A 2.0 reach request with all REACH_2_0_FIELDS returns data; the output holds only those fields and their units."""
    import hydrocron.api.controllers.timeseries
    from hydrocron.utils import constants

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": output,
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": ",".join(constants.REACH_2_0_FIELDS)
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")

    assert result['status'] == '200 OK' and result['hits'] == 1
    if output == 'csv':
        columns = result['results']['csv'].splitlines()[0].split(',')
    else:
        columns = list(result['results']['geojson']['features'][0]['properties']) + ['geometry']
    kept = set(constants.REACH_2_0_FIELDS)
    assert set(columns) - kept == {column for column in columns if column.endswith('_units') and column[:-len('_units')] in kept}
    assert kept <= set(columns)


def test_sos_fields_error_message_without_collection_name(hydrocron_api):
    """Test that requesting SOS fields without collection_name returns error (defaults to vD)."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "fields": "reach_id,time_str,sos_consensus_q"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }

    context = "_"
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as exc_info:
        hydrocron.api.controllers.timeseries.lambda_handler(event, context)
    assert str(exc_info.value) == ('400: Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: '
                                   'sos_consensus_q (only in SWOT_L2_HR_RiverSP_2.0).')


def test_csv_file_output_returns_download_wrapper(hydrocron_api):
    """Test that output=csv_file returns the download wrapper with default filename."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv_file",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,p_lat"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert result['__hydrocron_download__'] is True
    assert 'reach_id,time_str,p_lat' in result['csv_data']
    assert result['filename'] == 'hydrocron_Reach_71224100223_2023-06-04_2023-06-23.csv'


def test_csv_file_output_with_custom_filename(hydrocron_api):
    """Test that filename param is used and .csv is appended."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv_file",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,p_lat",
            "filename": "my_export"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert result['filename'] == 'my_export.csv'


def test_csv_file_output_filename_already_has_extension(hydrocron_api):
    """Test that filename with .csv extension is used as-is."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv_file",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,p_lat",
            "filename": "report.csv"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert result['filename'] == 'report.csv'


def test_csv_file_filename_sanitized(hydrocron_api):
    """Test that unsafe characters in filename are replaced."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv_file",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,p_lat",
            "filename": "../../etc/passwd"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert '/' not in result['filename']
    assert result['filename'].endswith('.csv')


def test_csv_file_filename_max_length(hydrocron_api):
    """Test that long filenames are truncated to 200 chars max."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv_file",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,p_lat",
            "filename": "a" * 300
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert len(result['filename']) <= 200
    assert result['filename'].endswith('.csv')


def test_csv_file_filename_ignored_when_output_is_csv(hydrocron_api):
    """Test that filename param is silently ignored when output=csv."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,p_lat",
            "filename": "custom"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert result['status'] == '200 OK'
    assert '__hydrocron_download__' not in result


def test_csv_file_filename_ignored_when_output_is_geojson(hydrocron_api):
    """Test that filename param is silently ignored when output=geojson."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "geojson",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,p_lat",
            "filename": "custom"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    result = hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert result['status'] == '200 OK'
    assert '__hydrocron_download__' not in result


def test_csv_file_invalid_with_non_json_accept():
    """Test that output=csv_file with Accept: text/csv returns 400."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "71224100223",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv_file",
            "fields": "reach_id,time_str,wse"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1",
            "Accept": "text/csv"
        }
    }
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as exc_info:
        hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    # The error must name the caller's actual output value (csv_file), not the translated 'csv'.
    assert "Invalid combination of Accept header" in str(exc_info.value)
    assert "(csv_file)" in str(exc_info.value)
    assert "(csv)" not in str(exc_info.value)


def test_csv_file_output_no_data_raises_error(hydrocron_api):
    """output=csv_file with a feature_id that has no data must raise, not return a download wrapper."""
    import hydrocron.api.controllers.timeseries

    event = {
        "body": {
            "feature": "Reach",
            "feature_id": "00000000000000",
            "start_time": "2023-06-04T00:00:00Z",
            "end_time": "2023-06-23T00:00:00Z",
            "output": "csv_file",
            "collection_name": "SWOT_L2_HR_RiverSP_2.0",
            "fields": "reach_id,time_str,p_lat"
        },
        "headers": {
            "User-Agent": "pytest",
            "X-Forwarded-For": "127.0.0.1"
        }
    }
    with pytest.raises(hydrocron.api.controllers.timeseries.RequestError) as exc_info:
        hydrocron.api.controllers.timeseries.lambda_handler(event, "_")
    assert "were not found" in str(exc_info.value)


def test_sanitize_filename(hydrocron_api):
    """Test sanitize_filename with various inputs."""
    from hydrocron.api.controllers.timeseries import sanitize_filename

    assert sanitize_filename("simple") == "simple.csv"
    assert sanitize_filename("my file (1)") == "my_file__1_.csv"
    assert sanitize_filename("../../etc/passwd") == ".._.._etc_passwd.csv"
    assert sanitize_filename("already.csv") == "already.csv"
    assert sanitize_filename("special!@#$%^&*chars") == "special________chars.csv"
    assert sanitize_filename(123) == "123.csv"
    result = sanitize_filename("a" * 300)
    assert len(result) <= 200
    assert result.endswith('.csv')


def test_build_default_filename(hydrocron_api):
    """Test build_default_filename across feature types."""
    from hydrocron.api.controllers.timeseries import build_default_filename

    assert build_default_filename("Reach", "71224100223", "2023-06-04T00:00:00Z", "2023-06-23T00:00:00Z") == \
        "hydrocron_Reach_71224100223_2023-06-04_2023-06-23.csv"
    assert build_default_filename("Node", "31241400580011", "2024-01-01T00:00:00Z", "2024-12-31T23:59:59Z") == \
        "hydrocron_Node_31241400580011_2024-01-01_2024-12-31.csv"
    assert build_default_filename("PriorLake", "9120274662", "2024-06-22T00:00:00-00:00", "2024-07-13T23:59:59-00:00") == \
        "hydrocron_PriorLake_9120274662_2024-06-22_2024-07-13.csv"
