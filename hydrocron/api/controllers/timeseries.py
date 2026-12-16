"""
Hydrocron API timeseries controller
"""
# pylint: disable=R0801
# pylint: disable=C0103
# pylint: disable=C0302
import datetime
import difflib
import json
import logging
import os
import re
import time
from concurrent.futures import wait

from accept_types import get_best_match
from botocore.exceptions import ClientError
import pandas as pd
import geopandas as gpd
from shapely.wkt import loads

from hydrocron.api.data_access.db import DynamoDataRepository, ItemLimitExceeded, NODE_QUERY_POOL
from hydrocron.utils import connection
from hydrocron.utils import constants


logging.getLogger().setLevel(logging.INFO)


ACCEPT_TYPES = ['application/json', 'text/csv', 'application/geo+json']
# Lambda's synchronous response payload limit (6 MB; API Gateway REST allows 10 MB); larger responses return a 413.
MAX_RESPONSE_SIZE_BYTES = 6 * 1024 * 1024
# Columns added first to every row of a reach + node (node_fields) response.
REACH_AND_NODE_ID_COLUMNS = ['feature_type', 'reach_id', 'node_id']
DEFAULT_RIVER_COLLECTION = os.environ['DEFAULT_RIVER_COLLECTION']
DEFAULT_LAKE_COLLECTION = os.environ['DEFAULT_LAKE_COLLECTION']
DEFAULT_COLLECTION_VERSION = os.environ['DEFAULT_COLLECTION_VERSION']
ISSUES_URL = 'https://github.com/podaac/hydrocron/issues'
DOCS_URL = 'https://podaac.github.io/hydrocron/'
FIELDS_DOCS_URL = 'https://podaac.github.io/hydrocron/user-guide/fields'
# A working request (Version D reach with OPS data in this range), shown in the 400 for a request with no parameters.
EXAMPLE_REQUEST = ('/timeseries?feature=Reach&feature_id=18180900091&start_time=2024-01-12T00:00:00Z'
                   '&end_time=2024-02-03T00:00:00Z&fields=reach_id,time_str,wse')
# User values echoed in error messages are cut to this length.
MAX_ECHO_LENGTH = 100
# Separates the problems listed in one 400.
PROBLEM_SEPARATOR = ' | '
# AWS error codes that mean "busy, retry later" (503); any other AWS error is a 500.
RETRYABLE_AWS_ERROR_CODES = ('ProvisionedThroughputExceededException', 'ThrottlingException', 'RequestLimitExceeded',
                             'InternalServerError', 'ServiceUnavailable')
# Default log code per HTTP status, for errors raised without a specific code.
DEFAULT_ERROR_CODES = {400: 'BAD_REQUEST', 404: 'NOT_FOUND', 410: 'GONE', 413: 'RESPONSE_TOO_LARGE', 415: 'UNSUPPORTED_MEDIA_TYPE',
                       500: 'INTERNAL_ERROR', 503: 'SERVICE_BUSY'}


class RequestError(Exception):
    """
    Exception thrown if there is an error encountered with the request.

    The message starts with the HTTP status ('400: ...'); API Gateway picks the status from it.
    code is a short name for logs (e.g. FEATURE_NOT_FOUND); defaults by status.
    """

    def __init__(self, message, code=None):
        super().__init__(message)
        status = message.split(':', 1)[0]
        self.http_code = int(status) if status.isdigit() else 500
        self.code = code or DEFAULT_ERROR_CODES.get(self.http_code, 'ERROR')


class DataIntegrityError(Exception):
    """
    Exception thrown if stored data is inconsistent (e.g. a node's reach_id differs from the reach it was found for).
    Not a RequestError: lambda_handler logs it and returns the generic 500 message (detail stays in logs).
    """


def get_request_headers(event):
    """Return request headers from event object.

    :param event: Request data dictionary
    :type event: dict

    :rtype: dict
    """

    headers = {}
    try:
        headers['user_agent'] = event['headers']['User-Agent']
        headers['user_ip'] = event['headers']['X-Forwarded-For'].split(',')[0]
        headers['accept'] = '*/*' if 'Accept' not in event['headers'].keys() else event['headers']['Accept']
    except KeyError as e:
        raise RequestError(f'400: Issue encountered with request header: {e}') from e
    return headers


def get_request_parameters(event, accept_header):
    """Return request parameters from event object.

    All problems are listed in one 400; checks whose inputs are missing or bad are skipped. A request for
    retired Version 2.0 data gets a 410 first (check_retired), even with other problems, unless the
    feature / collection_name is bad. start_time and end_time are returned in UTC.

    :param event: Request data dictionary
    :type event: dict
    :param accept_header: Accept request header
    :type accept_header: str

    :rtype: dict
    """

    body = event['body']
    if not body:
        raise RequestError(f'400: No parameters given. Example: {EXAMPLE_REQUEST} Docs: {DOCS_URL}', 'EMPTY_REQUEST')

    missing = [name for name in constants.REQUIRED_PARAMETERS if name not in body]
    collection_problems = validate_collection_and_feature(body.get('collection_name'), body.get('feature'))
    problems = ([missing_parameters_message(body, missing)] if missing else []) + collection_problems

    # Required parameters not sent are None
    parameters = {
        'feature': body.get('feature'),
        'feature_id': body.get('feature_id'),
        'start_time': body.get('start_time'),
        'end_time': body.get('end_time'),
        'output': body.get('output', 'default'),
        'compact': body.get('compact', 'true' if accept_header == 'application/geo+json' else 'false'),   # Default is different for geo+json
        'filename': body.get('filename', ''),
        'collection_name': get_collection_name(event),
        'fields': _clean_fields(body.get('fields')),
        # node_fields (optional): its presence requests the reach's node data too
        'node_fields': _clean_fields(body.get('node_fields'))
    }

    # 410 before any 400 the user would fix first, except a bad feature / collection (the 410 names a replacement)
    if not collection_problems:
        check_retired(parameters['collection_name'], parameters['feature'], parameters['fields'] or '', parameters['node_fields'])

    problems += validate_parameters(parameters, parameters['feature'] is not None and not collection_problems)
    if problems:
        raise RequestError('400: ' + PROBLEM_SEPARATOR.join(problems))

    parameters['start_time'], parameters['end_time'] = sanitize_time(parameters['start_time'], parameters['end_time'])
    return parameters


def _clean_fields(fields):
    """Return a fields list without spaces or empty names (None if not sent)."""

    if fields is None:
        return None
    return ','.join(field.strip() for field in fields.split(',') if field.strip())


def missing_parameters_message(body, missing):
    """Return the missing-parameters problem, with a did-you-mean hint for each unknown parameter name
    that is close to a known one not sent (alias list first, then spelling).

    :param body: Request parameters as sent
    :type body: dict
    :param missing: Required parameters not sent
    :type missing: list of str

    :rtype: str
    """

    noun = 'parameter' if len(missing) == 1 else 'parameters'
    message = f'Missing required {noun}: {", ".join(missing)}'
    known = constants.REQUIRED_PARAMETERS + constants.OPTIONAL_PARAMETERS
    hints = []
    for name in body:
        if name in known:
            continue
        suggestion = constants.PARAMETER_ALIASES.get(name) or next(iter(difflib.get_close_matches(name, known, n=1, cutoff=0.8)), None)
        if suggestion and suggestion not in body:
            hints.append(f'Unknown parameter {quote_value(name)}: did you mean {suggestion}?')
    if hints:
        message = ' '.join([message + '.'] + hints)
    return message


def get_collection_name(event):
    """Return the collection_name parameter, or the default collection for the feature if it wasn't sent.

    :param event: Request data dictionary
    :type event: dict

    :rtype: str
    """

    if 'collection_name' in event['body']:
        return event['body']['collection_name']
    return default_collection(event['body'].get('feature'))


def default_collection(feature):
    """Return the default collection for a feature ('' for an invalid or missing feature).

    :param feature: The type of feature, either 'Reach', 'Node', or 'PriorLake', or None
    :type feature: str

    :rtype: str
    """

    if feature in ('Reach', 'Node'):
        return f'{DEFAULT_RIVER_COLLECTION}_{DEFAULT_COLLECTION_VERSION}'
    if feature == 'PriorLake':
        return f'{DEFAULT_LAKE_COLLECTION}_{DEFAULT_COLLECTION_VERSION}'
    return ''


def quote_value(value):
    """Return a user value for an error message: quoted, cut to MAX_ECHO_LENGTH characters.

    :param value: Value sent by the user
    :type value: str

    :rtype: str
    """

    return f"'{_cut_value(value)}'"


def _cut_value(value):
    """Return a user value as text, cut to MAX_ECHO_LENGTH characters."""

    text = str(value)
    if len(text) > MAX_ECHO_LENGTH:
        text = text[:MAX_ECHO_LENGTH] + '...'
    return text


def get_return_type(accept_header, output):
    """Determine return type and output value requested by user from Accept header

    :param accept_header: Accept request header
    :type accept_header: str

    :param output: Output type requested by user: 'default', 'csv', 'geojson', or 'csv_file'.
        'csv_file' is validated like 'csv' (a JSON Accept is required) and then mapped to 'csv'.
    :type output: str

    :rtype: str, str
    """

    return_type = get_best_match(accept_header, ACCEPT_TYPES)

    if return_type is None:
        raise RequestError(f'415: Unsupported media type in Accept request header: {accept_header}. Hydrocron '
                           f'only supports the following media types: {ACCEPT_TYPES}')

    if output != 'default':
        if return_type != 'application/json':
            raise RequestError(f'400: Invalid combination of Accept header ({accept_header}) and '
                               + f'output request parameter ({output}). Remove output request parameter when '
                               + 'requesting application/geo+json or text/csv')

    else:
        if return_type in ('application/json', 'application/geo+json'):
            output = 'geojson'
        elif return_type == 'text/csv':
            output = 'csv'

    # csv_file validates like output=csv above (a JSON Accept is required), then maps to csv for
    # downstream formatting; the caller detects csv_file separately to wrap the download.
    if output == 'csv_file':
        output = 'csv'

    return return_type, output


def validate_parameters(parameters, check_fields):
    """
    Return the problems with the parameter values sent (empty list if none), in parameter order.
    Parameters not sent (None) are skipped.

    :param parameters: Dictionary of query parameters
    :type parameters: dict
    :param check_fields: True if feature and collection_name are valid, so fields and node_fields can be checked
    :type check_fields: bool

    :rtype: list of str
    """

    problems = []
    if parameters['feature_id'] is not None and not parameters['feature_id'].isdigit():
        problems.append(f'feature_id {quote_value(parameters["feature_id"])} must be digits only.')

    problems += date_problems(parameters['start_time'], parameters['end_time'])

    if parameters['output'] not in ('csv', 'geojson', 'csv_file', 'default'):
        problems.append(f'output {quote_value(parameters["output"])} is not valid. Use csv, geojson, or csv_file')

    if check_fields and parameters['fields'] is not None:
        problems += fields_problems('fields', parameters['feature'], parameters['fields'], parameters['collection_name'])

    if check_fields and parameters['node_fields'] is not None:
        if parameters['feature'] != 'Reach':
            problems.append(f'node_fields only works with feature=Reach (got feature={parameters["feature"]}).')
        else:
            problems += fields_problems('node_fields', 'Node', parameters['node_fields'], parameters['collection_name'])

    if parameters['compact'] not in ('true', 'false'):
        problems.append(f'compact {quote_value(parameters["compact"])} is not valid. Use true or false')

    return problems


def date_problems(start_time, end_time):
    """
    Return the problems with start_time and end_time: each invalid one, else start_time after end_time (in UTC).
    A time not sent (None) is skipped.

    :param start_time: Start time of the timeseries, or None
    :type start_time: str
    :param end_time: End time of the timeseries, or None
    :type end_time: str

    :rtype: list of str
    """

    problems = []
    for name, value in (('start_time', start_time), ('end_time', end_time)):
        if value is not None and not is_date_valid(value):
            problem = f'{name} {quote_value(value)} is not valid. Use YYYY-MM-DDTHH:MM:SSZ'
            if ' ' in value:
                problem += " ('+' in a URL becomes a space: use Z or %2B.)"
            problems.append(problem)

    if not problems and start_time is not None and end_time is not None:
        start_utc, end_utc = sanitize_time(start_time, end_time)
        if start_utc > end_utc:
            problems.append(f'start_time {start_utc} is after end_time {end_utc}')

    return problems


def fields_problems(parameter, feature, fields, collection_name):
    """
    Return the problem with a fields or node_fields list as a one-item list (empty list if valid):
    empty, or each invalid field with its reason, plus the fields docs link if any field is unknown.

    :param parameter: 'fields' or 'node_fields'
    :type parameter: str
    :param feature: The type of feature the fields are for, either 'Reach', 'Node', or 'PriorLake'
    :type feature: str
    :param fields: List of requested columns
    :type fields: str
    :param collection_name: Name of collection being queried
    :type collection_name: str

    :rtype: list of str
    """

    if not fields:
        id_field = {'Reach': 'reach_id', 'Node': 'node_id', 'PriorLake': 'lake_id'}[feature]
        noun = 'node fields' if parameter == 'node_fields' else 'fields'
        # Version 2.0 reaches don't serve wse (it would get a 410)
        example = 'sos_consensus_q' if collection_name in constants.REACH_2_0_COLLECTIONS else 'wse'
        return [f'{parameter} is empty. List {noun}, e.g. {parameter}={id_field},time_str,{example}']

    invalid = []
    for field in dict.fromkeys(fields.split(',')):
        reason = field_problem(parameter, feature, field, collection_name)
        if reason:
            invalid.append(f'{_cut_value(field)} ({reason})')
    if not invalid:
        return []

    where = f'for {feature} in' if parameter == 'fields' else 'in'
    problem = f'Invalid {parameter} {where} {collection_name}: {", ".join(invalid)}.'
    if any(item.endswith('(unknown)') for item in invalid):
        problem += f' Valid fields: {FIELDS_DOCS_URL}'
    return [problem]


def field_problem(parameter, feature, field, collection_name):
    """
    Return why a requested field is invalid ('' if valid): unknown, a field of another feature type,
    only in Version 2.0 (SoS Discharge), or not served for Version 2.0 reaches.

    :param parameter: 'fields' or 'node_fields'
    :type parameter: str
    :param feature: The type of feature the field is for, either 'Reach', 'Node', or 'PriorLake'
    :type feature: str
    :param field: Requested column
    :type field: str
    :param collection_name: Name of collection being queried
    :type collection_name: str

    :rtype: str
    """

    reason = ''
    if field not in constants.FEATURE_COLUMNS[feature]:
        other = next((name for name, columns in constants.FEATURE_COLUMNS.items() if name != feature and field in columns), None)
        if other is None:
            reason = 'unknown'
        elif parameter == 'fields' and feature == 'Reach' and other == 'Node':
            reason = 'Node field; use node_fields'
            if collection_name in constants.REACH_2_0_COLLECTIONS:
                reason += f' with {constants.RETIRED_RIVER_REPLACEMENT}'  # 2.0 node data is retired (410)
        elif parameter == 'node_fields' and other == 'Reach':
            reason = 'Reach field; use fields'
            if collection_name.endswith('_D') and field in constants.REACH_VERSION_2_0_ONLY_FIELDS:
                reason = f'Reach field, only in {constants.REACH_2_0_COLLECTIONS[0]}'  # SoS: fields would fail too
        else:
            reason = f'{other} field'

    elif feature == 'Reach' and collection_name.endswith('_D') and field in constants.REACH_VERSION_2_0_ONLY_FIELDS:
        reason = f'only in {constants.REACH_2_0_COLLECTIONS[0]}'

    elif feature == 'Reach' and collection_name in constants.REACH_2_0_COLLECTIONS and field not in constants.REACH_2_0_FIELDS:
        reason = f'not served for Version 2.0; use {constants.RETIRED_RIVER_REPLACEMENT}'

    return reason


def validate_collection_and_feature(collection_name, feature):
    """
    Return the problems with the feature and collection_name parameters (empty list if valid): an invalid
    feature, an invalid collection name, or a feature the collection doesn't hold (e.g. a lake collection
    with feature=Reach). None means not sent: a missing feature is reported with the other missing
    parameters; a missing collection_name means the feature's default collection.

    :param collection_name: Name of collection being queried, or None
    :type collection_name: str
    :param feature: The type of feature, either 'Reach', 'Node', or 'PriorLake', or None
    :type feature: str

    :rtype: list of str
    """

    problems = []
    feature_valid = feature in ('Reach', 'Node', 'PriorLake')
    if feature is not None and not feature_valid:
        problems.append(f'feature {quote_value(feature)} is not valid. Use Reach, Node, or PriorLake (case-sensitive).')

    if collection_name is None:
        return problems

    collections_list = []
    for version in constants.CURRENT_VERSION_LIST:
        collections_list.extend([f"{collection}_{version}" for collection in constants.COLLECTIONS_LIST])

    if collection_name not in collections_list:
        # Main collections only, newest version first; retired ones are still accepted (410) but not listed
        valid = [f'{collection}_{version}' for version in reversed(constants.CURRENT_VERSION_LIST)
                 for collection in (DEFAULT_RIVER_COLLECTION, DEFAULT_LAKE_COLLECTION)
                 if f'{collection}_{version}' not in constants.RETIRED_COLLECTIONS]
        problems.append(f'collection_name {quote_value(collection_name)} is not valid. Valid: {", ".join(valid)}')

    elif feature_valid and feature not in constants.COLLECTION_FEATURES[collection_name.rsplit('_', 1)[0]]:
        problems.append(f'{collection_name} has no {feature} data. Use collection_name={default_collection(feature)}')

    return problems


def check_retired(collection_name, feature, fields, node_fields):
    """
    Raise a 410 RequestError if the request asks for retired Version 2.0 data: a lake or node collection,
    feature=Node or node_fields on a 2.0 river collection, or reach fields not in REACH_2_0_FIELDS.
    Expects a valid collection + feature pair (validate_collection_and_feature); feature may be None (not sent).
    Unknown fields (or no fields) skip the field check, so the request gets the usual 400. Runs before any DB call.

    :param collection_name: Name of collection being queried
    :type collection_name: str
    :param feature: The type of feature, either 'Reach', 'Node', or 'PriorLake', or None
    :type feature: str
    :param fields: List of requested columns ('' if not sent)
    :type fields: str
    :param node_fields: List of requested node columns, or None
    :type node_fields: str
    """

    if collection_name in constants.RETIRED_COLLECTIONS:
        retired_feature, replacement = constants.RETIRED_COLLECTIONS[collection_name]
        raise RequestError(f'410: {retired_feature} data for {collection_name} has been retired from Hydrocron. '
                           f'Use collection_name={replacement}', 'RETIRED_COLLECTION')

    if collection_name not in constants.REACH_2_0_COLLECTIONS:
        return

    if feature == 'Node' or node_fields is not None:
        raise RequestError(f'410: Node data for {collection_name} has been retired from Hydrocron. '
                           f'Use collection_name={constants.RETIRED_RIVER_REPLACEMENT}', 'RETIRED_COLLECTION')

    fields_list = fields.split(',')
    retired_fields = [field for field in dict.fromkeys(fields_list) if field not in constants.REACH_2_0_FIELDS]
    if feature == 'Reach' and retired_fields and all(field in constants.REACH_ALL_COLUMNS for field in fields_list):
        raise RequestError(f'410: These fields are no longer served for {collection_name}: {", ".join(retired_fields)}. '
                           'Version 2.0 reaches serve only SoS discharge, ID, time and SWORD fields. '
                           f'Use collection_name={constants.RETIRED_RIVER_REPLACEMENT}', 'RETIRED_FIELD')


def is_date_valid(query_date):
    """
    Check if the query date conforms to the correct format and converts to UTC (a year-1 or year-9999
    time with an offset can overflow).

    :param query_date: Start or end time of the timeseries
    :type query_date: str

    :rtype: bool
    """

    try:
        datetime.datetime.strptime(query_date, "%Y-%m-%dT%H:%M:%S%z").astimezone(datetime.timezone.utc)
        return True
    except (ValueError, OverflowError):
        return False


def sanitize_time(start_time, end_time):
    """
    Return the times in UTC as YYYY-MM-DDTHH:MM:SSZ, the format stored in range_start_time (compared as
    strings). Also pads non-padded numbers.

    :param start_time: Start time of the timeseries
    :type start_time: str
    :param end_time: End time of the timeseries
    :type end_time: str

    :rtype: str, str
    """

    start_time = datetime.datetime.strptime(start_time, "%Y-%m-%dT%H:%M:%S%z").astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    end_time = datetime.datetime.strptime(end_time, "%Y-%m-%dT%H:%M:%S%z").astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return start_time, end_time


def sanitize_filename(filename):
    """Sanitize user-provided filename, keeping only safe characters."""
    # Coerce to str so non-string inputs don't raise.
    sanitized = re.sub(r'[^a-zA-Z0-9_\-.]', '_', str(filename))
    if not sanitized.lower().endswith('.csv'):
        sanitized += '.csv'
    if len(sanitized) > 200:
        sanitized = sanitized[:196] + '.csv'
    return sanitized


def build_default_filename(feature, feature_id, start_time, end_time):
    """Build default download filename from request parameters."""
    start_date = start_time[:10]
    end_date = end_time[:10]
    return f"hydrocron_{feature}_{feature_id}_{start_date}_{end_date}.csv"


def timeseries_get(collection_name, feature, feature_id, start_time, end_time, output, fields,  # pylint: disable=too-many-arguments,too-many-positional-arguments
                   node_fields=None):
    """Get Timeseries for a particular Reach, Node, or LakeID

    Get Timeseries for a particular Reach, Node, or LakeID # noqa: E501

    :param collection_name: Name of collection to query data for
    :type collection_name: str
    :param feature: Data requested for Reach or Node or Lake
    :type feature: str
    :param feature_id: ID of the feature to retrieve
    :type feature_id: str
    :param start_time: Start time of the timeseries
    :type start_time: str
    :param end_time: End time of the timeseries
    :type end_time: str
    :param output: Format of the data returned
    :type output: str
    :param fields: List of requested columns
    :type fields: str
    :param node_fields: List of requested node columns; if set (feature=Reach), the reach's nodes are returned too
    :type node_fields: str

    :rtype: Dict, integer
    """

    if node_fields is not None:
        return timeseries_get_reach_and_nodes(collection_name, feature_id, start_time, end_time, output, fields, node_fields)

    results = {'Items': []}
    data = {}
    hits = 0

    data_repository = DynamoDataRepository(connection.dynamodb_resource)
    results = data_repository.get_series_by_feature_id(collection_name, feature, feature_id, start_time, end_time)

    if len(results['Items']) == 0:
        data['http_code'] = '400 Bad Request'
        data['error_message'] = f'400: Results with the specified Feature ID {feature_id} were not found'
    else:
        gdf = convert_to_df(results['Items'])
        if output == 'geojson':
            data, hits = format_json(gdf, fields)
        if output == 'csv':
            data, hits = format_csv(gdf, fields)

    return data, hits


def timeseries_get_reach_and_nodes(collection_name, reach_id, start_time, end_time, output, fields,  # pylint: disable=too-many-arguments,too-many-positional-arguments
                                   node_fields):
    """Get the time series for a reach and all of its nodes.

    The reach query and the ReachIdIndex lookup run in parallel; node rows are then fetched with
    one projected query per node. Returns a 413 before fetching nodes if the reach has more node
    rows than constants.MAX_REACH_NODE_ITEMS.

    :param collection_name: Name of collection to query data for (reach and node tables of the same version)
    :type collection_name: str
    :param reach_id: ID of the reach to retrieve
    :type reach_id: str
    :param start_time: Start time of the timeseries
    :type start_time: str
    :param end_time: End time of the timeseries
    :type end_time: str
    :param output: Format of the data returned
    :type output: str
    :param fields: List of requested reach columns
    :type fields: str
    :param node_fields: List of requested node columns
    :type node_fields: str

    :rtype: Dict, integer
    """

    data = {}
    hits = 0

    data_repository = DynamoDataRepository(connection.dynamodb_resource, connection.dynamodb_client)
    reach_future = NODE_QUERY_POOL.submit(data_repository.get_series_by_feature_id,
                                          collection_name, 'Reach', reach_id, start_time, end_time)
    try:
        node_ids, node_row_count = data_repository.get_node_ids_by_reach_id(collection_name, reach_id, start_time, end_time,
                                                                            constants.MAX_REACH_NODE_ITEMS)
    except ItemLimitExceeded as e:
        data['http_code'] = '413 Payload Too Large'
        data['error_message'] = (f'413: Reach {reach_id} has more than {e.limit} node rows in the requested time range. '
                                 'Reduce the time range.')
        return data, hits
    finally:
        # Never return with the reach query still running: Lambda freezes leftover threads and resumes them
        # in the next invocation (and the boto3 resource it uses isn't thread-safe).
        wait([reach_future])

    reach_items = reach_future.result()['Items']
    node_items = data_repository.get_node_series(collection_name, node_ids, start_time, end_time, build_node_projection(node_fields))
    logging.info('reach_and_nodes: %s', json.dumps(
        {'reach_id': reach_id, 'reach_rows': len(reach_items), 'nodes': len(node_ids),
         'node_keys': node_row_count, 'node_rows': len(node_items)}))

    for item in node_items:
        if item.get('reach_id') != reach_id:
            logging.error(json.dumps({'error': 'node reach_id mismatch', 'node_id': item.get('node_id'),
                                      'stored_reach_id': item.get('reach_id'), 'requested_reach_id': reach_id}))
            raise DataIntegrityError(f"Data integrity error: node {item.get('node_id')} has reach_id "
                                     f"{item.get('reach_id')}, expected {reach_id}")

    if not reach_items and not node_items:
        data['http_code'] = '400 Bad Request'
        data['error_message'] = f'400: Results with the specified Feature ID {reach_id} were not found'
    else:
        data, hits = format_reach_and_nodes(reach_items, node_items, fields, node_fields, output)

    return data, hits


def build_node_projection(node_fields):
    """Return the node attributes to fetch: requested fields, their units, alias sources, keys and geometry.

    Geometry is always fetched (convert_to_df requires it; a node point is small).

    :param node_fields: List of requested node columns
    :type node_fields: str

    :rtype: list of str
    """

    fields_list = node_fields.split(',')
    attributes = fields_list + ['node_id', 'reach_id', 'range_start_time', 'geometry']
    attributes += [f'{field}_units' for field in fields_list]
    attributes += [constants.FIELD_ALIASES[field] for field in fields_list if field in constants.FIELD_ALIASES]
    return list(dict.fromkeys(attributes))


def convert_to_df(items) -> gpd.GeoDataFrame:
    """Convert reach-level results for GeoPandas Dataframe.

    :param items Dictionary of query results
    :type items: dict

    :rtype: gpd.GeoDataFrame
    """

    df = pd.DataFrame.from_records(items)
    df['geometry'] = df['geometry'].apply(loads)
    gdf = gpd.GeoDataFrame(df, geometry='geometry')
    return gdf


def _fill_missing_columns(gdf, columns):
    """Add missing columns to GeoDataFrame with fill value. Resolves aliases."""
    # First, ensure all non-alias columns exist and are filled (order-independent).
    for col in columns:
        if col == "geometry" or col in constants.FIELD_ALIASES:
            continue
        if col not in gdf.columns:
            gdf[col] = constants.FILL_VALUE
        else:
            gdf[col] = gdf[col].fillna(constants.FILL_VALUE)

    # Second, resolve aliases after sources have been created/filled.
    for alias, source in constants.FIELD_ALIASES.items():
        if alias not in columns:
            continue
        if source in gdf.columns:
            gdf[alias] = gdf[source].fillna(constants.FILL_VALUE)
        else:
            gdf[alias] = constants.FILL_VALUE

    return gdf


def format_json(gdf, fields):  # noqa: E501 # pylint: disable=W0613,R0912
    """ Format the results to the file format that the user selects (geojson)

    :param gdf: DataFrame of results from query
    :type gdf: gpd.GeoDataFrame
    :param fields: List of requested columns
    :type fields: str

    :rtype: dict, integer
    """

    columns = fields.split(',')
    columns = add_units(gdf, columns)
    if 'geometry' not in fields:
        columns.append('geometry')   # Add geometry to convert to geoJSON
    gdf = _fill_missing_columns(gdf, columns)
    gdf = gdf[columns]
    # Build the GeoJSON FeatureCollection dict directly; it is serialized once at the response boundary.
    gdf_json = gdf.to_geo_dict()

    data = {
        'http_code': '200 OK',
        'response': gdf_json
    }
    hits = gdf.shape[0]

    return data, hits


def format_csv(gdf, fields):  # noqa: E501 # pylint: disable=W0613
    """ Format the results to the file format that the user selects (csv)

    :param gdf: DataFrame of results from query
    :type gdf: gpd.GeoDataFrame
    :param fields: List of requested columns
    :type fields: str

    :rtype: dict, integer
    """

    columns = fields.split(',')
    columns = add_units(gdf, columns)
    gdf = _fill_missing_columns(gdf, columns)
    gdf = gdf[columns]
    gdf_csv = gdf.to_csv(index=False)

    data = {
        'http_code': '200 OK',
        'response': gdf_csv
    }
    hits = gdf.shape[0]

    return data, hits


def format_reach_and_nodes(reach_items, node_items, fields, node_fields, output):  # pylint: disable=too-many-locals
    """Format reach rows then node rows into one GeoJSON FeatureCollection or CSV.

    Each feature type is filled for its own fields (real missing -> fill value). CSV: all rows are
    reindexed to one union of columns, so columns that don't apply to a row's feature type are blank.
    GeoJSON: each Feature carries only its own type's columns (no node_id on reaches, no node-only
    fields on reaches, no reach-only fields on nodes). Column order: feature_type, reach_id, node_id,
    requested fields (fields first, then new node_fields), then units.

    :param reach_items: Reach rows
    :type reach_items: list of dict
    :param node_items: Node rows, in node_id then time order
    :type node_items: list of dict
    :param fields: List of requested reach columns
    :type fields: str
    :param node_fields: List of requested node columns
    :type node_fields: str
    :param output: 'geojson' or 'csv'
    :type output: str

    :rtype: dict, integer
    """

    reach_columns = list(dict.fromkeys(fields.split(',')))
    node_columns = list(dict.fromkeys(node_fields.split(',')))
    frames = []
    unit_columns = []
    for feature_type, items, columns in (('Reach', reach_items, reach_columns), ('Node', node_items, node_columns)):
        if not items:
            continue
        gdf = convert_to_df(items)
        ids = {'feature_type': feature_type, 'reach_id': gdf['reach_id']}
        if feature_type == 'Node' or output == 'csv':   # GeoJSON reaches get no node_id
            ids['node_id'] = gdf['node_id'] if feature_type == 'Node' else None
        columns_with_units = add_units(gdf, columns)
        unit_columns.extend(columns_with_units[len(columns):])
        if output == 'geojson' and 'geometry' not in columns_with_units:
            columns_with_units.append('geometry')
        gdf = _fill_missing_columns(gdf, columns_with_units)
        frame = gdf[columns_with_units].assign(**ids)
        if output == 'csv':
            frame = pd.DataFrame(frame)
            if 'geometry' in frame.columns:
                frame['geometry'] = frame['geometry'].apply(lambda geometry: geometry.wkt)
        frames.append(frame)

    requested = [column for column in dict.fromkeys(reach_columns + node_columns) if column not in REACH_AND_NODE_ID_COLUMNS]
    if output == 'geojson':
        requested = [column for column in requested if column != 'geometry']
    union = REACH_AND_NODE_ID_COLUMNS + requested + list(dict.fromkeys(unit_columns))
    if output == 'geojson':
        union.append('geometry')

    if output == 'geojson':
        # Each type keeps only its own columns, in union order; Feature ids are assigned once
        features = []
        for frame in frames:
            own_columns = [column for column in union if column in frame.columns]
            features.extend(gpd.GeoDataFrame(frame[own_columns], geometry='geometry').to_geo_dict()['features'])
        for index, feature in enumerate(features):
            feature['id'] = str(index)
        response = {'type': 'FeatureCollection', 'features': features}
        hits = len(features)
    else:
        combined = pd.concat([frame.reindex(columns=union) for frame in frames], ignore_index=True)
        response = combined.to_csv(index=False)
        hits = combined.shape[0]

    data = {
        'http_code': '200 OK',
        'response': response
    }

    return data, hits


def add_units(gdf, columns):
    """Add units to list of columns to return in response

    :param gdf: DataFrame of results from query
    :type gdf: gpd.GeoDataFrame
    :param columns: List of columns to return in response
    :type columns: list of str
    """

    # Inject units for fields not carried in the source data (e.g. SoS discharge), served as
    # constants, without overwriting any units already present from ingest.
    for column in columns:
        unit = constants.FIELD_UNITS.get(column)
        if unit is not None and f"{column}_units" not in gdf.columns:
            gdf[f"{column}_units"] = unit

    gdf_columns = gdf.columns.values.tolist()
    unit_columns = [f"{column}_units" for column in columns if f"{column}_units" in gdf_columns]
    return columns + unit_columns


def get_response(results, hits, elapsed, return_type, output, compact, group_by_feature=False):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    """Create and return HTTP response based on results.

    :param results: Dictionary of SWOT timeseries results
    :type results: dict
    :param hits: Number of results returned from query
    :type hits: int
    :param elapsed: Number of seconds it took to query for results
    :type elapsed: float
    :param return_type: Accept request header
    :type return_type: str
    :param output: Output to return in request
    :type output: str
    :param compact: Whether to return compact GeoJSON response
    :type compact: str
    :param group_by_feature: Compact per reach / node (reach + node responses)
    :type group_by_feature: bool

    rtype: dict
    """

    if results['http_code'] == '200 OK':

        if return_type in ('text/csv', 'application/geo+json'):
            if compact == 'true' and return_type == 'application/geo+json':
                data = compact_results(results['response'], group_by_feature)
            else:
                data = results['response']

        else:  # 'application/json'
            data = {
                'status': results['http_code'],
                'time': elapsed,
                'hits': hits,
                'results': {
                    'csv': '',
                    'geojson': {}
                    }
                }
            if output == 'geojson' and compact == 'true':
                results['response'] = compact_results(results['response'], group_by_feature)
            data['results'][output] = results['response']

    else:
        raise RequestError(results['error_message'])

    return data


def build_csv_file_response(results, parameters):
    """Wrap a successful CSV result as a file download.

    Raises RequestError for non-200 results (matching get_response) so the caller's error handling
    stays uniform, and avoids building the JSON wrapper that a csv_file request would discard.

    :param results: Dictionary of SWOT timeseries results (must contain a CSV 'response')
    :type results: dict
    :param parameters: Request parameters (feature, feature_id, start_time, end_time, filename)
    :type parameters: dict

    :rtype: dict
    """

    if results['http_code'] != '200 OK':
        raise RequestError(results['error_message'])

    filename = parameters['filename']
    if filename:
        filename = sanitize_filename(filename)
    else:
        feature = f"{parameters['feature']}_nodes" if parameters.get('node_fields') else parameters['feature']
        filename = sanitize_filename(build_default_filename(
            feature, parameters['feature_id'],
            parameters['start_time'], parameters['end_time']
        ))

    return {
        '__hydrocron_download__': True,
        'csv_data': results['response'],
        'filename': filename
    }


def compact_results(results, group_by_feature=False):
    """Compact GeoJSON results to return a properties object with aggregated
    time series data.

    :param results: Dictionary of SWOT timeseries results
    :type results: dict
    :param group_by_feature: Compact each reach and each node separately (reach + node responses),
        keyed on feature_type and node_id (nodes) or reach_id (reaches), in first-seen order
    :type group_by_feature: bool

    rtype: dict
    """

    groups = {}
    for feature in results['features']:
        key = None
        if group_by_feature:
            properties = feature['properties']
            key = (properties['feature_type'], properties['node_id'] if properties['feature_type'] == 'Node' else properties['reach_id'])
        groups.setdefault(key, []).append(feature)

    response = {
        'type': 'FeatureCollection',
        'features': []
    }
    for index, features in enumerate(groups.values()):
        compact_feature = {
            'id': str(index),
            'type': 'Feature',
            'properties': {},
            'geometry': features[0]['geometry']   # Grab first geometry
        }
        for field in features[0]['properties'].keys():
            compact_feature['properties'][field] = [feature['properties'][field] for feature in features]
        response['features'].append(compact_feature)

    return response


def to_gateway_error(error):
    """Return the exception to raise to API Gateway for an error, its message JSON-escaped once.

    The integration response templates put errorMessage inside a JSON string without escaping, so a quote,
    backslash, or control character (e.g. %0A in echoed user input) would break the body, and a newline would
    break the status regex (-> HTTP 200). Escape here only; logs keep the plain text.
    Remove with the proxy switch (the Lambda then json.dumps the body), or text gets double-escaped.

    :param error: The error to return
    :type error: RequestError

    :rtype: RequestError
    """

    return RequestError(json.dumps(str(error))[1:-1], error.code)


def internal_error(context):
    """Return the generic 500 error: request ID only, no internal detail.

    :param context: Lambda context
    :type context: LambdaContext

    :rtype: RequestError
    """

    request_id = getattr(context, 'aws_request_id', 'unknown')
    return RequestError(f'500: Internal error (request ID {request_id}). Please report it at {ISSUES_URL}.')


def log_response(level, request_info, elapsed, http_code, code, **fields):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    """Log one structured line per response: success and error lines share the same keys.

    Success lines keep today's 'response: ' prefix and INFO level; error lines stay plain JSON at ERROR
    (the Kibana panel counts http_code from them).

    :param level: logging level
    :type level: int
    :param request_info: collection and feature of the request (None if not parsed yet)
    :type request_info: dict
    :param elapsed: milliseconds since the request started
    :type elapsed: float
    :param http_code: HTTP status
    :type http_code: int
    :param code: Short name for the outcome (OK, FEATURE_NOT_FOUND, INTERNAL_ERROR, ...)
    :type code: str
    :param fields: Extra keys (error_message, hits, response_size, status)
    """

    entry = json.dumps({'http_code': http_code, 'code': code, **request_info, 'time': elapsed, **fields})
    if level == logging.INFO:
        logging.info('response: %s', entry)
    else:
        logging.log(level, entry)


def lambda_handler(event, context):
    """
    This function queries the database for relevant results.

    Every error leaves as a RequestError whose message starts with the HTTP status: AWS throttling -> 503,
    any other exception -> 500 with the request ID only (full traceback in logs).
    """

    start = time.time()
    request_info = {'collection': None, 'feature': None}

    # API Gateway's mapping template always sends a body dict (users send query parameters, not a body), so a
    # missing one is an integration problem (bad template or direct invoke): log it; it becomes the usual 500.
    if not isinstance(event.get('body'), dict):
        logging.error('Event has no body dict: API Gateway integration problem')
    logging.info('headers: %s', json.dumps(event.get('headers')))
    logging.info('request: %s', json.dumps(event.get('body')))

    try:
        return handle_request(event, start, request_info)
    except RequestError as e:
        error = e
    except ClientError as e:
        aws_code = e.response.get('Error', {}).get('Code')
        if aws_code in RETRYABLE_AWS_ERROR_CODES:
            logging.warning('Retryable AWS error: %s', aws_code)
            error = RequestError('503: Service busy. Retry in a few seconds.')
        else:
            logging.exception('Unhandled AWS error')
            error = internal_error(context)
    except Exception:  # pylint: disable=broad-exception-caught
        logging.exception('Unhandled error')
        error = internal_error(context)

    log_response(logging.ERROR, request_info, round((time.time() - start) * 1000, 3), error.http_code, error.code,
                 error_message=str(error))
    raise to_gateway_error(error)


def handle_request(event, start, request_info):
    """Validate the request, query, and build the response. Errors propagate to lambda_handler.

    :param event: Request data dictionary
    :type event: dict
    :param start: Request start time (time.time())
    :type start: float
    :param request_info: Filled with the request's collection and feature, for the response log line
    :type request_info: dict

    :rtype: dict
    """

    headers = get_request_headers(event)
    # The cloud metrics Elastic Heartbeat is a Health check that occurs
    # every 15 seconds. The following statement checks if the current request is an Elastic Heartbeat
    # and if it is, simply return success immediately instead of further processing the request
    # More background: https://github.com/podaac/hydrocron/issues/89
    if event['body'] == {} and 'Elastic-Heartbeat' in headers['user_agent']:
        return {}
    logging.info('user_ip: %s', headers['user_ip'])
    # Raw values first, so a validation error's log line still names the collection and feature
    request_info['collection'] = event['body'].get('collection_name')
    request_info['feature'] = event['body'].get('feature')
    parameters = get_request_parameters(event, headers['accept'])
    request_info['collection'] = parameters['collection_name']
    request_info['feature'] = parameters['feature']
    logging.info('collection_name: %s', parameters['collection_name'])
    return_type, output = get_return_type(headers['accept'], parameters['output'])

    results, hits = timeseries_get(
        parameters['collection_name'],
        parameters['feature'],
        parameters['feature_id'],
        parameters['start_time'],
        parameters['end_time'],
        output,
        parameters['fields'],
        parameters['node_fields']
    )

    end = time.time()
    elapsed = round((end - start) * 1000, 3)

    if parameters['output'] == 'csv_file':
        data = build_csv_file_response(results, parameters)
    else:
        data = get_response(results, hits, elapsed, return_type, output, parameters['compact'],
                            parameters['node_fields'] is not None)

    # Size the final response (after compaction and any wrappers) as the Lambda Python 3.12+ runtime
    # serializes it: JSON with Unicode unescaped. A CSV string grows when JSON-encoded (quotes, \n escapes).
    response_size = len(json.dumps(data, default=str, ensure_ascii=False).encode('utf-8'))

    # Enforce Lambda's response payload limit.
    if response_size > MAX_RESPONSE_SIZE_BYTES:
        size_mb = response_size / (1024 * 1024)
        limit_mb = MAX_RESPONSE_SIZE_BYTES // (1024 * 1024)
        raise RequestError(f'413: Query response is {size_mb:.1f}MB ({hits} hits), exceeding the {limit_mb}MB '
                           f'limit. Reduce the time range or number of requested fields.')

    log_response(logging.INFO, request_info, elapsed, 200, 'OK',
                 status=results['http_code'], hits=hits, response_size=response_size)

    return data
