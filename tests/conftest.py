"""
conftest file to set up local dynamodb connection
"""
import datetime
import functools
import os.path

import boto3
import moto
import pytest
from pytest_dynamodb import factories

from hydrocron.db import HydrocronTable
from hydrocron.db.io import swot_shp
from hydrocron.utils import constants

DB_TEST_TABLE_NAME = "hydrocron-swot-test-table"

TEST_SHAPEFILE_PATH_REACH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Reach_548_011_NA_20230610T193337_20230610T193344_PIA1_01.zip'  # noqa
)

TEST_SHAPEFILE_PATH_REACH_TRACK = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    "SWOT_L2_HR_RiverSP_Reach_020_149_NA_20240825T231711_20240825T231722_PIC0_01.zip"
)

TEST_SHAPEFILE_PATH_LAKE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_LakeSP_Prior_018_100_GR_20240713T111741_20240713T112027_PIC0_01.zip'  # noqa
)

TEST_SHAPEFILE_PATH_REACH_CRID = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Reach_009_499_AF_20240121T225107_20240121T225110_PIC0_01.zip'  # noqa
)

TEST_SHAPEFILE_PATH_NODE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Node_032_166_SI_20250503T222433_20250503T222608_PIC2_01.zip'  # noqa
)

TEST_SHAPEFILE_PATH_REACH_VERSION_D = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Reach_049_058_AU_20260419T185249_20260419T190852_PID0_01.zip'  # noqa
)

TEST_SHAPEFILE_PATH_NODE_VERSION_D = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Node_046_219_SI_20260221T225751_20260221T230720_PID0_01.zip'  # noqa
)

TEST_SHAPEFILE_PATH_LAKE_VERSION_D = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_LakeSP_Prior_033_506_AU_20250605T225724_20250605T230824_PID0_01.zip'  # noqa
)

# Node files matching existing reach files (same pass/tile/CRID), for reach + node requests.
# Node rows are grouped by reach in file order:
#   2.0: rows 0-54 = 71140100251 (no observed nodes), rows 134-189 = 71140300273 (56 nodes, 23 observed)
#   D:   rows 0-22 = 57203000033 (no observed nodes), rows 23-74 = 57203000041 (52 nodes, 16 observed)
TEST_SHAPEFILE_PATH_NODE_REACH_MATCH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Node_020_149_NA_20240825T231711_20240825T231722_PIC0_01.zip'  # noqa
)

TEST_SHAPEFILE_PATH_NODE_REACH_MATCH_VERSION_D = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Node_049_058_AU_20260419T185249_20260419T190852_PID0_01.zip'  # noqa
)

# 2.0 second pass (next cycle, 2024-09-15), same reaches/nodes and row layout as 020: gives
# 71140300273 a second time step (reach observed; 19 nodes observed on both passes).
TEST_SHAPEFILE_PATH_REACH_TRACK_PASS_2 = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Reach_021_149_NA_20240915T200226_20240915T200228_PIC0_01.zip'  # noqa
)

TEST_SHAPEFILE_PATH_NODE_REACH_MATCH_PASS_2 = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Node_021_149_NA_20240915T200226_20240915T200228_PIC0_01.zip'  # noqa
)

# D second pass (next cycle, 2026-05-10), same reaches/nodes and row layout as 049: gives
# 57203000041 a second time step (reach observed; 19 nodes observed, 17 of them also in 049).
TEST_SHAPEFILE_PATH_REACH_VERSION_D_PASS_2 = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Reach_050_058_AU_20260510T153753_20260510T155356_PID0_02.zip'  # noqa
)

TEST_SHAPEFILE_PATH_NODE_REACH_MATCH_VERSION_D_PASS_2 = os.path.join(
    os.path.dirname(os.path.realpath(__file__)),
    'data',
    'SWOT_L2_HR_RiverSP_Node_050_058_AU_20260510T153753_20260510T155356_PID0_02.zip'  # noqa
)


@functools.lru_cache(maxsize=None)
def read_shapefile_cached(path, columns):
    """Read a shapefile once per test session (columns as a tuple, for caching)."""
    return swot_shp.read_shapefile(path, obscure_data=False, columns=list(columns))

dynamo_test_proc = factories.dynamodb_proc(
    dynamodb_dir=os.path.join(os.path.dirname(os.path.realpath(__file__)),
                              'dynamodb_local'), port=8000)

dynamo_db_resource = factories.dynamodb("dynamo_test_proc")


def create_tables(dynamo_db, table_name, feature_id, non_key_atts, reach_index=False):
    """Create DynamoDB tables for testing. reach_index adds the node tables' ReachIdIndex."""

    attribute_definitions = [
        {'AttributeName': feature_id, 'AttributeType': 'S'},
        {'AttributeName': 'range_start_time', 'AttributeType': 'S'},
        {'AttributeName': 'granuleUR', 'AttributeType': 'S'}
    ]
    indexes = [
        {
            "IndexName": "GranuleURIndex",
            "KeySchema": [
                {
                    "AttributeName": "granuleUR",
                    "KeyType": "HASH"
                },
                {
                    "AttributeName": "range_start_time",
                    "KeyType": "RANGE"
                }
            ],
            "Projection": {
                "ProjectionType": "INCLUDE",
                "NonKeyAttributes": non_key_atts
            },
            "ProvisionedThroughput": {
                "ReadCapacityUnits": 5,
                "WriteCapacityUnits": 5
            }
        }
    ]
    if reach_index:
        attribute_definitions.append({'AttributeName': 'reach_id', 'AttributeType': 'S'})
        indexes.append({
            "IndexName": constants.SWOT_NODE_REACH_INDEX_NAME,
            "KeySchema": [
                {"AttributeName": "reach_id", "KeyType": "HASH"},
                {"AttributeName": "range_start_time", "KeyType": "RANGE"}
            ],
            "Projection": {"ProjectionType": "KEYS_ONLY"},
            "ProvisionedThroughput": {"ReadCapacityUnits": 5, "WriteCapacityUnits": 5}
        })

    dynamo_db.create_table(
        TableName=table_name,
        AttributeDefinitions=attribute_definitions,
        KeySchema=[
            {
                'AttributeName': feature_id,
                'KeyType': 'HASH'
            },
            {
                'AttributeName': 'range_start_time',
                'KeyType': 'RANGE'
            }
        ],
        BillingMode='PROVISIONED',
        ProvisionedThroughput={
            'ReadCapacityUnits': 10,
            'WriteCapacityUnits': 10
        },
        GlobalSecondaryIndexes=indexes
    )


def _put_all(hydro_table, items):
    """Bulk-load items into a table with batch_writer (much faster than put_item per item)."""
    with hydro_table.table.batch_writer(
            overwrite_by_pkeys=[hydro_table.partition_key_name, hydro_table.sort_key_name]) as writer:
        for item in items:
            writer.put_item(Item=item)


@pytest.fixture()
def restore_items():
    """
    Snapshot items for the given keys of a (session-shared) table and put them back
    on teardown. Usage: ``restore_items(table, [{'reach_id': ..., 'range_start_time': ...}])``.
    """
    saved = []

    def _snapshot(table, keys):
        for key in keys:
            item = table.get_item(Key=key).get('Item')
            saved.append((table, key, item))

    yield _snapshot
    for table, key, item in saved:
        if item is None:
            table.delete_item(Key=key)
        else:
            table.put_item(Item=item)


@pytest.fixture(scope="session")
def hydrocron_dynamo_instance(dynamo_test_proc):
    """
    Set up a connection to a local dynamodb instance and create and seed the
    API test tables ONCE per test session (seeding is the dominant test cost).

    The tables are shared, so tests must treat them as read-only. A test that
    has to modify seeded data must restore it afterwards (see the
    ``restore_items`` fixture).
    """
    dynamo_db = boto3.resource(
        "dynamodb",
        endpoint_url=f"http://{dynamo_test_proc.host}:{dynamo_test_proc.port}",
        aws_access_key_id='fakeMyKeyId',
        aws_secret_access_key='fakeSecretAccessKey',
        region_name='us-west-2',
    )
    
    create_tables(
        dynamo_db, 
        constants.API_TEST_REACH_TABLE_NAME, 
        'reach_id', 
        ['reach_id', 'collection_shortname', 'collection_version', 'crid', 'cycle_id', 'pass_id', 'continent_id', 'ingest_time']
    )
    
    create_tables(
        dynamo_db,
        constants.API_TEST_PLAKE_TABLE_NAME,
        'lake_id',
        ['lake_id', 'collection_shortname', 'collection_version', 'crid', 'cycle_id', 'pass_id', 'continent_id', 'ingest_time']
    )

    create_tables(
        dynamo_db,
        constants.API_TEST_NODE_TABLE_NAME,
        'node_id',
        ['node_id', 'collection_shortname', 'collection_version', 'crid', 'cycle_id', 'pass_id', 'continent_id', 'ingest_time'],
        reach_index=True
    )

    create_tables(
        dynamo_db,
        constants.API_TEST_NODE_TABLE_NAME_D,
        'node_id',
        ['node_id', 'collection_shortname', 'collection_version', 'crid', 'cycle_id', 'pass_id', 'continent_id', 'ingest_time'],
        reach_index=True
    )

    create_tables(
        dynamo_db,
        constants.API_TEST_REACH_TABLE_NAME_D,
        'reach_id',
        ['reach_id', 'collection_shortname', 'collection_version', 'crid', 'cycle_id', 'pass_id', 'continent_id', 'ingest_time']
    )

    create_tables(
        dynamo_db,
        constants.API_TEST_PLAKE_TABLE_NAME_D,
        'lake_id',
        ['lake_id', 'collection_shortname', 'collection_version', 'crid', 'cycle_id', 'pass_id', 'continent_id', 'ingest_time']
    )

    # load reach table
    reach_hydro_table = HydrocronTable(dynamo_db, constants.API_TEST_REACH_TABLE_NAME)
    reach_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_REACH,
        obscure_data=False,
        columns=constants.REACH_DATA_COLUMNS)
    _put_all(reach_hydro_table, reach_items[:10])

    # load lake table
    lake_hydro_table = HydrocronTable(dynamo_db, constants.API_TEST_PLAKE_TABLE_NAME)
    lake_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_LAKE,
        obscure_data=False,
        columns=constants.PRIOR_LAKE_DATA_COLUMNS)
    _put_all(lake_hydro_table, lake_items[:1602])

    # load node table (2.0) - limited to 110 records for test speed
    node_2_hydro_table = HydrocronTable(dynamo_db, constants.API_TEST_NODE_TABLE_NAME)
    node_2_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_NODE,
        obscure_data=False,
        columns=constants.NODE_DATA_COLUMNS)
    _put_all(node_2_hydro_table, node_2_items[:110])

    # load reach table (Version D)
    reach_d_hydro_table = HydrocronTable(dynamo_db, constants.API_TEST_REACH_TABLE_NAME_D)
    reach_d_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_REACH_VERSION_D,
        obscure_data=False,
        columns=constants.REACH_DATA_COLUMNS)
    _put_all(reach_d_hydro_table, reach_d_items)

    # load node table (Version D with wse_sm fields) - limited to first 100 records for speed
    node_hydro_table = HydrocronTable(dynamo_db, constants.API_TEST_NODE_TABLE_NAME_D)
    node_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_NODE_VERSION_D,
        obscure_data=False,
        columns=constants.NODE_DATA_COLUMNS)
    _put_all(node_hydro_table, node_items[:100])

    # reach + node data: reaches with matching nodes (see TEST_SHAPEFILE_PATH_NODE_REACH_MATCH)
    reach_match_items = read_shapefile_cached(TEST_SHAPEFILE_PATH_REACH_TRACK, tuple(constants.REACH_DATA_COLUMNS))
    _put_all(reach_hydro_table, reach_match_items[:4])
    node_match_items = read_shapefile_cached(TEST_SHAPEFILE_PATH_NODE_REACH_MATCH, tuple(constants.NODE_DATA_COLUMNS))
    _put_all(node_2_hydro_table, node_match_items[:55] + node_match_items[134:190])

    # 2.0 second pass (2024-09-15) for the same reaches and nodes
    _put_all(reach_hydro_table, read_shapefile_cached(TEST_SHAPEFILE_PATH_REACH_TRACK_PASS_2, tuple(constants.REACH_DATA_COLUMNS))[:4])
    node_2_pass_2_items = read_shapefile_cached(TEST_SHAPEFILE_PATH_NODE_REACH_MATCH_PASS_2, tuple(constants.NODE_DATA_COLUMNS))
    _put_all(node_2_hydro_table, node_2_pass_2_items[:55] + node_2_pass_2_items[134:190])
    node_match_d_items = read_shapefile_cached(TEST_SHAPEFILE_PATH_NODE_REACH_MATCH_VERSION_D, tuple(constants.NODE_DATA_COLUMNS))
    _put_all(node_hydro_table, node_match_d_items[:75])

    # D second pass (2026-05-10) for the same reaches and nodes
    _put_all(reach_d_hydro_table, read_shapefile_cached(TEST_SHAPEFILE_PATH_REACH_VERSION_D_PASS_2, tuple(constants.REACH_DATA_COLUMNS)))
    node_pass_2_items = read_shapefile_cached(TEST_SHAPEFILE_PATH_NODE_REACH_MATCH_VERSION_D_PASS_2, tuple(constants.NODE_DATA_COLUMNS))
    _put_all(node_hydro_table, node_pass_2_items[:75])

    # load lake table (Version D with qual_f_b field)
    lake_d_hydro_table = HydrocronTable(dynamo_db, constants.API_TEST_PLAKE_TABLE_NAME_D)
    lake_d_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_LAKE_VERSION_D,
        obscure_data=False,
        columns=constants.PRIOR_LAKE_DATA_COLUMNS)
    _put_all(lake_d_hydro_table, lake_d_items[:10])

    yield dynamo_db
    for table in dynamo_db.tables.all():  # pylint:disable=no-member
        table.delete()


@pytest.fixture()
def hydrocron_dynamo_table(dynamo_test_proc):
    """
    Create table for testing (dropped afterwards; leaves the session-shared API tables alone)
    """
    dynamo_db_resource = boto3.resource(
        "dynamodb",
        endpoint_url=f"http://{dynamo_test_proc.host}:{dynamo_test_proc.port}",
        aws_access_key_id='fakeMyKeyId',
        aws_secret_access_key='fakeSecretAccessKey',
        region_name='us-west-2',
    )
    dynamo_db_resource.create_table(
        TableName=DB_TEST_TABLE_NAME,
        AttributeDefinitions=[
            {'AttributeName': 'reach_id', 'AttributeType': 'S'},
            {'AttributeName': 'range_start_time', 'AttributeType': 'S'}
        ],
        KeySchema=[
            {
                'AttributeName': 'reach_id',
                'KeyType': 'HASH'
            },
            {
                'AttributeName': 'range_start_time',
                'KeyType': 'RANGE'
            }
        ],
        BillingMode='PROVISIONED',
        ProvisionedThroughput={
            'ReadCapacityUnits': 10,
            'WriteCapacityUnits': 10
        }
    )

    hydro_table = HydrocronTable(dynamo_db_resource, DB_TEST_TABLE_NAME)

    items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_REACH,
        obscure_data=False,
        columns=constants.REACH_DATA_COLUMNS)

    _put_all(hydro_table, items)

    yield hydro_table
    dynamo_db_resource.Table(DB_TEST_TABLE_NAME).delete()


@pytest.fixture()
def mock_s3():
   
    mock_aws = moto.mock_aws()
    mock_aws.start()
   
    s3 = boto3.resource("s3")
    s3.Bucket("podaac-swot-ops-cumulus-protected").create(CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    key = f"SWOT_L2_HR_RiverSP_2.0/{os.path.basename(TEST_SHAPEFILE_PATH_REACH_TRACK)}"
    s3.Bucket("podaac-swot-ops-cumulus-protected").upload_file(Filename=TEST_SHAPEFILE_PATH_REACH_TRACK, Key=key)

    yield s3

    mock_aws.stop()


@pytest.fixture()
def mock_ssm():
   
    mock_aws = moto.mock_aws()
    mock_aws.start()
   
    os.environ["AWS_DEFAULT_REGION"] = "us-west-2"
   
    ssm = boto3.client("ssm")
    runtime = (datetime.datetime.now() - datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S")
    ssm.put_parameter(Name="/service/hydrocron/track-ingest-runtime/SWOT_L2_HR_RiverSP_reach_2.0", Value=runtime, Type="String")
    ssm.put_parameter(Name="/service/hydrocron/track-ingest-runtime/SWOT_L2_HR_LakeSP_prior_2.0", Value=runtime, Type="String")
   
    yield ssm

    mock_aws.stop()

@pytest.fixture()
def mock_sns():

    mock_aws = moto.mock_aws()
    mock_aws.start()

    os.environ["AWS_DEFAULT_REGION"] = "us-west-2"

    sns = boto3.client("sns")
    sns.create_topic(Name="svc-hydrocron-test-cnm-response")

    yield sns

    mock_aws.stop()

@pytest.fixture()
def hydrocron_api(hydrocron_dynamo_instance, dynamo_test_proc, mock_ssm):
    os.environ['HYDROCRON_ENV'] = 'test'
    os.environ['HYDROCRON_dynamodb_endpoint_url'] = f"http://{dynamo_test_proc.host}:{dynamo_test_proc.port}"
    os.environ['DEFAULT_RIVER_COLLECTION'] = 'SWOT_L2_HR_RiverSP'
    os.environ['DEFAULT_LAKE_COLLECTION'] = 'SWOT_L2_HR_LakeSP'
    os.environ['DEFAULT_COLLECTION_VERSION'] = 'D'
    import hydrocron.utils.connection    # noqa: E501 # pylint: disable=import-outside-toplevel
    hydrocron.utils.connection._dynamodb_resource = hydrocron_dynamo_instance
    # Plain low-level client (not resource.meta.client, which re-serializes typed values)
    hydrocron.utils.connection._dynamodb_client = boto3.client(
        "dynamodb",
        endpoint_url=f"http://{dynamo_test_proc.host}:{dynamo_test_proc.port}",
        aws_access_key_id='fakeMyKeyId',
        aws_secret_access_key='fakeSecretAccessKey',
        region_name='us-west-2',
    )


@pytest.fixture()
def s3_connection():
    import hydrocron.utils.connection  # noqa: E501 # pylint: disable=import-outside-toplevel
    hydrocron.utils.connection.retrieve_credentials = lambda: {
        "accessKeyId": "testkey",
        "secretAccessKey": "testsecret",
        "sessionToken": "testtoken"
    }


@pytest.fixture()
def track_ingest_dynamo_instance(request, dynamo_test_proc):
    dynamo_db = boto3.resource(
        "dynamodb",
        endpoint_url=f"http://{dynamo_test_proc.host}:{dynamo_test_proc.port}",
        aws_access_key_id='fakeMyKeyId',
        aws_secret_access_key='fakeSecretAccessKey',
        region_name='us-west-2',
    )
    
    # reach table. This test uses the same table name as the session-shared API seed but with
    # different data, so set the shared table aside (if it exists) and restore it on teardown.
    reach_cols = ['reach_id', 'collection_shortname', 'collection_version', 'crid', 'cycle_id', 'pass_id', 'continent_id', 'ingest_time']
    shared_reach_items = None
    existing = [t.name for t in dynamo_db.tables.all()]  # pylint:disable=no-member
    if constants.API_TEST_REACH_TABLE_NAME in existing:
        shared = dynamo_db.Table(constants.API_TEST_REACH_TABLE_NAME)
        shared_reach_items = []
        scan = shared.scan()
        shared_reach_items.extend(scan['Items'])
        while 'LastEvaluatedKey' in scan:
            scan = shared.scan(ExclusiveStartKey=scan['LastEvaluatedKey'])
            shared_reach_items.extend(scan['Items'])
        shared.delete()
        shared.wait_until_not_exists()
    create_tables(dynamo_db, constants.API_TEST_REACH_TABLE_NAME, 'reach_id', reach_cols)
    reach_hydro_table = HydrocronTable(dynamo_db, constants.API_TEST_REACH_TABLE_NAME)
    reach_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_REACH_TRACK,
        obscure_data=False,
        columns=constants.REACH_DATA_COLUMNS)
    for item_attrs in reach_items:
        reach_hydro_table.add_data(**item_attrs)
    reach_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_REACH_CRID,
        obscure_data=False,
        columns=constants.REACH_DATA_COLUMNS)
    for item_attrs in reach_items:
        reach_hydro_table.add_data(**item_attrs)
    
    # track table
    dynamo_db.create_table(
        TableName=constants.TEST_REACH_TRACK_INGEST_TABLE_NAME,
        AttributeDefinitions=[
            {'AttributeName': 'granuleUR', 'AttributeType': 'S'},
            {'AttributeName': 'revision_date', 'AttributeType': 'S'},
            {'AttributeName': 'status', 'AttributeType': 'S'}
        ],
        KeySchema=[
            {
                'AttributeName': 'granuleUR',
                'KeyType': 'HASH'
            },
            {
                'AttributeName': 'revision_date',
                'KeyType': 'RANGE'
            }
        ],
        BillingMode='PROVISIONED',
        ProvisionedThroughput={
            'ReadCapacityUnits': 10,
            'WriteCapacityUnits': 10
        },
        GlobalSecondaryIndexes=[
            {
                "IndexName": "statusIndex",
                "KeySchema": [
                    {
                        "AttributeName": "status",
                        "KeyType": "HASH"
                    }
                ],
                "Projection": {
                    "ProjectionType": "ALL",
                },
                "ProvisionedThroughput": {
                    "ReadCapacityUnits": 5,
                    "WriteCapacityUnits": 5
                }
            }
        ]
    )
    track_reach_table = HydrocronTable(dynamo_db, constants.TEST_REACH_TRACK_INGEST_TABLE_NAME)
    track_items = swot_shp.read_shapefile(
        TEST_SHAPEFILE_PATH_REACH_TRACK,
        obscure_data=False,
        columns=constants.REACH_DATA_COLUMNS)
    track_ingest_record = [{
        "granuleUR": os.path.basename(TEST_SHAPEFILE_PATH_REACH_TRACK),
        "revision_date": "2024-05-22T19:15:44.572Z",
        "expected_feature_count": len(track_items),
        "actual_feature_count": 0,
        "checksum": "0823db619be0044e809a5f992e067d03",
        "status": "to_ingest"
        }]
    track_reach_table.batch_fill_table(track_ingest_record)
    track_ingest_record = [{
        "granuleUR": os.path.basename(TEST_SHAPEFILE_PATH_REACH_CRID),
        "revision_date": "2024-07-17T06:06:42.102Z",
        "expected_feature_count": 682,
        "actual_feature_count": 682,
        "checksum": "7620183b46f90758241a5eac86c4efb3"
        }]
    track_reach_table.batch_fill_table(track_ingest_record)
    
    try:
        request.cls.dynamo_db = dynamo_db
    except AttributeError:
        pass

    yield dynamo_db
    # Drop only what this fixture created; the other API test tables are shared for the whole session.
    dynamo_db.Table(constants.TEST_REACH_TRACK_INGEST_TABLE_NAME).delete()
    dynamo_db.Table(constants.API_TEST_REACH_TABLE_NAME).delete()
    dynamo_db.Table(constants.API_TEST_REACH_TABLE_NAME).wait_until_not_exists()
    if shared_reach_items is not None:
        create_tables(dynamo_db, constants.API_TEST_REACH_TABLE_NAME, 'reach_id', reach_cols)
        with dynamo_db.Table(constants.API_TEST_REACH_TABLE_NAME).batch_writer() as writer:
            for item in shared_reach_items:
                writer.put_item(Item=item)

@pytest.fixture()
def track_ingest_fixture(track_ingest_dynamo_instance, dynamo_test_proc, mock_ssm, mock_s3):
    os.environ['HYDROCRON_ENV'] = 'test'
    os.environ['HYDROCRON_dynamodb_endpoint_url'] = f"http://{dynamo_test_proc.host}:{dynamo_test_proc.port}"
    os.environ['BATCH_STATUS'] = '500'
    os.environ['DEBUG_LOGS'] = '0'
    import hydrocron.utils.connection    # noqa: E501 # pylint: disable=import-outside-toplevel
    hydrocron.utils.connection._dynamodb_resource = track_ingest_dynamo_instance
    hydrocron.utils.connection._s3_resource = mock_s3

@pytest.fixture()
def track_ingest_cnm_fixture(dynamo_test_proc, mock_sns):
    os.environ['HYDROCRON_ENV'] = 'test'
    os.environ['HYDROCRON_dynamodb_endpoint_url'] = f"http://{dynamo_test_proc.host}:{dynamo_test_proc.port}"
    os.environ['BATCH_STATUS'] = '500'
    os.environ['DEBUG_LOGS'] = '0'
    import hydrocron.utils.connection    # noqa: E501 # pylint: disable=import-outside-toplevel
    
    hydrocron.utils.connection._sns_client = mock_sns
