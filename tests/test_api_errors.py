"""
Tests for error handling in the timeseries lambda handler: status codes, JSON-safe messages, response log line
"""
import json
import logging

import pytest
from botocore.exceptions import ClientError


@pytest.fixture()
def timeseries(monkeypatch):
    """The timeseries controller, importable without the DynamoDB fixtures (test env: no SSM call at import)."""
    monkeypatch.setenv('HYDROCRON_ENV', 'test')
    monkeypatch.setenv('AWS_DEFAULT_REGION', 'us-west-2')
    monkeypatch.setenv('DEFAULT_RIVER_COLLECTION', 'SWOT_L2_HR_RiverSP')
    monkeypatch.setenv('DEFAULT_LAKE_COLLECTION', 'SWOT_L2_HR_LakeSP')
    monkeypatch.setenv('DEFAULT_COLLECTION_VERSION', 'D')
    import hydrocron.api.controllers.timeseries  # pylint: disable=import-outside-toplevel
    return hydrocron.api.controllers.timeseries


class _Context:  # pylint: disable=too-few-public-methods
    aws_request_id = 'req-1234'


def _event(**body):
    return {
        'body': {
            'feature': 'Reach',
            'feature_id': '71224100223',
            'start_time': '2023-06-04T00:00:00Z',
            'end_time': '2023-06-23T00:00:00Z',
            'output': 'csv',
            'fields': 'reach_id,time_str,wse',
            **body
        },
        'headers': {'User-Agent': 'pytest', 'X-Forwarded-For': '127.0.0.1'}
    }


def _render(error_message):
    """Render the API Gateway error template ("error" : "$input.path('$.errorMessage')") and parse it."""
    return json.loads('{\n  "error" : "' + error_message + '"\n}')['error']


def _raise_from_query(timeseries, monkeypatch, exception):
    def fail(*args, **kwargs):
        raise exception
    monkeypatch.setattr(timeseries, 'timeseries_get', fail)


def _response_logs(caplog):
    """Parsed response log lines: error lines are plain JSON, success lines are 'response: <json>'."""
    lines = []
    for record in caplog.records:
        message = record.getMessage()
        if message.startswith('response: '):
            lines.append(json.loads(message[len('response: '):]))
        elif message.startswith('{"http_code"'):
            lines.append(json.loads(message))
    return lines


@pytest.mark.parametrize('value', ['Re"ach', 'back\\slash', 'line\nbreak', 'tab\there', 'ctrl\x01', 'snow❄', 'x' * 500])
def test_gateway_error_is_valid_json(timeseries, value):
    """Odd characters in an error message still render as valid JSON, and parse back to the original text."""
    message = f'400: feature {value} is not valid.'
    gateway_message = str(timeseries.to_gateway_error(timeseries.RequestError(message)))

    assert '\n' not in gateway_message and '\t' not in gateway_message
    assert _render(gateway_message) == message


def test_gateway_error_escapes_once(timeseries, monkeypatch, caplog):
    """The raised message is escaped once; the log line keeps the plain text."""
    message = '400: bad "value"\n'
    _raise_from_query(timeseries, monkeypatch, timeseries.RequestError(message))

    with caplog.at_level(logging.INFO), pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(), _Context())

    assert str(exc_info.value) == '400: bad \\"value\\"\\n'
    assert _render(str(exc_info.value)) == message
    assert _response_logs(caplog)[-1]['error_message'] == message


def test_unhandled_exception_returns_500(timeseries, monkeypatch, caplog):
    """Any unhandled exception -> 500 with the request ID only; the traceback stays in the logs."""
    _raise_from_query(timeseries, monkeypatch, KeyError('geometry'))

    with caplog.at_level(logging.INFO), pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(), _Context())

    assert str(exc_info.value) == ('500: Internal error (request ID req-1234). '
                                   'Please report it at https://github.com/podaac/hydrocron/issues.')
    assert exc_info.value.http_code == 500
    assert 'Traceback' in caplog.text and "KeyError: 'geometry'" in caplog.text
    log = _response_logs(caplog)[-1]
    assert (log['http_code'], log['code'], log['collection'], log['feature']) == (500, 'INTERNAL_ERROR', 'SWOT_L2_HR_RiverSP_D', 'Reach')


@pytest.mark.parametrize('aws_code', ['ProvisionedThroughputExceededException', 'ThrottlingException', 'RequestLimitExceeded',
                                      'InternalServerError', 'ServiceUnavailable'])
def test_aws_throttling_returns_503(timeseries, monkeypatch, caplog, aws_code):
    """DynamoDB throttling / transient errors -> 503, no boto text."""
    _raise_from_query(timeseries, monkeypatch, ClientError({'Error': {'Code': aws_code, 'Message': 'boto detail'}}, 'Query'))

    with caplog.at_level(logging.INFO), pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(), _Context())

    assert str(exc_info.value) == '503: Service busy. Retry in a few seconds.'
    assert _response_logs(caplog)[-1]['code'] == 'SERVICE_BUSY'


def test_other_aws_error_returns_500(timeseries, monkeypatch):
    """Any other AWS error -> the generic 500, no boto text."""
    _raise_from_query(timeseries, monkeypatch, ClientError({'Error': {'Code': 'ResourceNotFoundException', 'Message': 'boto detail'}}, 'Query'))

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(), _Context())

    assert str(exc_info.value).startswith('500: Internal error (request ID req-1234).')
    assert 'boto detail' not in str(exc_info.value)


def test_request_error_log_line(timeseries, caplog):
    """A validation 400 logs one error line with http_code and code, and the raw collection + feature (None if not sent)."""
    with caplog.at_level(logging.INFO), pytest.raises(timeseries.RequestError):
        timeseries.lambda_handler(_event(output='xml'), _Context())

    logs = _response_logs(caplog)
    assert len(logs) == 1
    assert (logs[0]['http_code'], logs[0]['code'], logs[0]['collection'], logs[0]['feature']) == (400, 'BAD_REQUEST', None, 'Reach')
    assert logs[0]['error_message'].startswith('400: output')


def test_success_log_line(hydrocron_api, caplog):  # pylint: disable=unused-argument
    """A 200 logs one 'response:' line with the same keys as errors, plus today's status/hits/response_size."""
    import hydrocron.api.controllers.timeseries  # pylint: disable=import-outside-toplevel

    event = _event(collection_name='SWOT_L2_HR_RiverSP_D', feature_id='57203000041',
                   start_time='2026-04-01T00:00:00Z', end_time='2026-04-30T00:00:00Z')
    with caplog.at_level(logging.INFO):
        result = hydrocron.api.controllers.timeseries.lambda_handler(event, _Context())

    logs = _response_logs(caplog)
    assert len(logs) == 1
    assert logs[0]['http_code'] == 200 and logs[0]['code'] == 'OK' and logs[0]['status'] == '200 OK'
    assert (logs[0]['collection'], logs[0]['feature'], logs[0]['hits']) == ('SWOT_L2_HR_RiverSP_D', 'Reach', result['hits'])
    assert {'time', 'response_size'} <= set(logs[0])


RIVER_2_0 = 'SWOT_L2_HR_RiverSP_2.0'
FIELDS_URL = 'https://podaac.github.io/hydrocron/user-guide/fields'
RETIRED_FIELDS_MESSAGE = ('Version 2.0 reaches serve only SoS discharge, ID, time and SWORD fields. '
                          'Use collection_name=SWOT_L2_HR_RiverSP_D')


def _no_db(timeseries, monkeypatch):
    """Record any DynamoDB repository use (a raise would be caught by lambda_handler as a 500)."""
    calls = []
    monkeypatch.setattr(timeseries, 'DynamoDataRepository', lambda *args: calls.append(args))
    return calls


@pytest.mark.parametrize('body, message', [
    ({'collection_name': 'SWOT_L2_HR_LakeSP_2.0', 'feature': 'PriorLake'},
     '410: PriorLake data for SWOT_L2_HR_LakeSP_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_LakeSP_D'),
    ({'collection_name': 'SWOT_L2_HR_LakeSP_prior_2.0', 'feature': 'PriorLake'},
     '410: PriorLake data for SWOT_L2_HR_LakeSP_prior_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_LakeSP_D'),
    ({'collection_name': 'SWOT_L2_HR_RiverSP_node_2.0', 'feature': 'Node'},
     '410: Node data for SWOT_L2_HR_RiverSP_node_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_RiverSP_D'),
    ({'collection_name': RIVER_2_0, 'feature': 'Node'},
     '410: Node data for SWOT_L2_HR_RiverSP_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_RiverSP_D'),
    ({'collection_name': 'SWOT_L2_HR_RiverSP_reach_2.0', 'fields': 'reach_id', 'node_fields': 'node_id,wse'},
     '410: Node data for SWOT_L2_HR_RiverSP_reach_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_RiverSP_D'),
    ({'collection_name': RIVER_2_0, 'fields': 'reach_id', 'node_fields': 'node_id,wse'},
     '410: Node data for SWOT_L2_HR_RiverSP_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_RiverSP_D'),
    ({'collection_name': RIVER_2_0, 'fields': 'reach_id', 'node_fields': ''},
     '410: Node data for SWOT_L2_HR_RiverSP_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_RiverSP_D'),
], ids=['lake', 'lake_prior', 'node_sub_collection', 'node_feature', 'node_fields_reach_sub_collection', 'node_fields',
        'empty_node_fields'])
def test_retired_collection_returns_410(timeseries, monkeypatch, caplog, body, message):
    """Retired 2.0 lake / node data -> 410 naming the collection to use, before any DB call; logged with collection + feature."""
    db_calls = _no_db(timeseries, monkeypatch)

    with caplog.at_level(logging.INFO), pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(**body), _Context())

    assert _render(str(exc_info.value)) == message
    assert (exc_info.value.http_code, exc_info.value.code) == (410, 'RETIRED_COLLECTION')
    assert not db_calls
    log = _response_logs(caplog)[-1]
    assert (log['http_code'], log['code'], log['collection'], log['feature']) == (410, 'RETIRED_COLLECTION', body['collection_name'],
                                                                                  body.get('feature', 'Reach'))


@pytest.mark.parametrize('collection_name', [RIVER_2_0, 'SWOT_L2_HR_RiverSP_reach_2.0'])
def test_retired_reach_fields_return_410(timeseries, monkeypatch, caplog, collection_name):
    """Known 2.0 reach fields not in REACH_2_0_FIELDS -> 410 listing each once, before any DB call."""
    db_calls = _no_db(timeseries, monkeypatch)

    with caplog.at_level(logging.INFO), pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(collection_name=collection_name, fields='reach_id,wse,sos_consensus_q,dschg_c,wse'), _Context())

    assert _render(str(exc_info.value)) == (f'410: These fields are no longer served for {collection_name}: wse, dschg_c. '
                                            + RETIRED_FIELDS_MESSAGE)
    assert (exc_info.value.http_code, exc_info.value.code) == (410, 'RETIRED_FIELD')
    assert not db_calls
    assert _response_logs(caplog)[-1]['code'] == 'RETIRED_FIELD'


def test_unknown_and_retired_fields_return_400(timeseries, monkeypatch):
    """An unknown field mixed with retired ones -> a 400 that marks both (no 410 while a field is unknown)."""
    _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(collection_name=RIVER_2_0, fields='reach_id,wse,not_a_field'), _Context())

    assert str(exc_info.value) == (f'400: Invalid fields for Reach in {RIVER_2_0}: wse (not served for Version 2.0; use '
                                   f'SWOT_L2_HR_RiverSP_D), not_a_field (unknown). Valid fields: {FIELDS_URL}')


@pytest.mark.parametrize('feature', ['Foo', 'node'])
def test_retired_collection_invalid_feature_returns_400(timeseries, monkeypatch, feature):
    """An invalid feature on a retired collection -> the usual feature 400 (collection + feature are checked first)."""
    _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(collection_name='SWOT_L2_HR_LakeSP_2.0', feature=feature), _Context())

    assert str(exc_info.value) == f"400: feature '{feature}' is not valid. Use Reach, Node, or PriorLake (case-sensitive)."


@pytest.mark.parametrize('collection_name, feature, use', [
    ('SWOT_L2_HR_LakeSP_2.0', 'Reach', 'SWOT_L2_HR_RiverSP_D'),
    ('SWOT_L2_HR_LakeSP_2.0', 'Node', 'SWOT_L2_HR_RiverSP_D'),
    ('SWOT_L2_HR_LakeSP_D', 'Reach', 'SWOT_L2_HR_RiverSP_D'),
    ('SWOT_L2_HR_LakeSP_prior_2.0', 'Node', 'SWOT_L2_HR_RiverSP_D'),
    ('SWOT_L2_HR_RiverSP_node_2.0', 'Reach', 'SWOT_L2_HR_RiverSP_D'),
    ('SWOT_L2_HR_RiverSP_reach_2.0', 'Node', 'SWOT_L2_HR_RiverSP_D'),
    (RIVER_2_0, 'PriorLake', 'SWOT_L2_HR_LakeSP_D'),
    ('SWOT_L2_HR_RiverSP_D', 'PriorLake', 'SWOT_L2_HR_LakeSP_D'),
])
def test_collection_feature_mismatch_returns_400(timeseries, monkeypatch, collection_name, feature, use):
    """A collection / feature mismatch -> 400 naming the collection to use, before any 2.0 retirement 410 or DB call."""
    db_calls = _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(collection_name=collection_name, feature=feature, node_fields='node_id'), _Context())

    assert str(exc_info.value) == f'400: {collection_name} has no {feature} data. Use collection_name={use}'
    assert not db_calls


def test_alias_of_retired_field_returns_410(timeseries, monkeypatch):
    """An alias is checked by its own name: an alias of a dropped field is retired too."""
    monkeypatch.setattr(timeseries.constants, 'REACH_ALL_COLUMNS', timeseries.constants.REACH_ALL_COLUMNS + ['wse_alias'])
    monkeypatch.setitem(timeseries.constants.FIELD_ALIASES, 'wse_alias', 'wse')

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.check_retired(RIVER_2_0, 'Reach', 'reach_id,wse_alias', None)

    assert str(exc_info.value).startswith(f'410: These fields are no longer served for {RIVER_2_0}: wse_alias. ')


def test_reach_2_0_fields_allowed(timeseries):
    """All 34 kept fields (incl. the swot_discharge_reanalysis alias) pass on 2.0 reaches; all are known reach fields."""
    fields = timeseries.constants.REACH_2_0_FIELDS
    assert len(fields) == len(set(fields)) == 34
    assert set(fields) <= set(timeseries.constants.REACH_ALL_COLUMNS)
    assert 'swot_discharge_reanalysis' in fields

    timeseries.check_retired(RIVER_2_0, 'Reach', ','.join(fields), None)
    timeseries.check_retired('SWOT_L2_HR_RiverSP_reach_2.0', 'Reach', 'reach_id,swot_discharge_reanalysis', None)


@pytest.mark.parametrize('collection_name, feature, fields, node_fields', [
    ('SWOT_L2_HR_RiverSP_D', 'Reach', 'reach_id,wse,dschg_c', 'node_id,wse'),
    ('SWOT_L2_HR_RiverSP_D', 'Node', 'node_id,wse', None),
    ('SWOT_L2_HR_RiverSP_node_D', 'Node', 'node_id,wse', None),
    ('SWOT_L2_HR_LakeSP_D', 'PriorLake', 'lake_id,wse', None),
    ('SWOT_L2_HR_LakeSP_prior_D', 'PriorLake', 'lake_id,wse', None),
    (RIVER_2_0, 'Reach', '', None),   # empty fields: left to the usual 400
])
def test_version_d_not_retired(timeseries, collection_name, feature, fields, node_fields):
    """Version D requests (and an empty 2.0 fields list) pass check_retired unchanged."""
    timeseries.check_retired(collection_name, feature, fields, node_fields)


def _event_without(*names, **body):
    """A request event with the named parameters removed."""
    event = _event(**body)
    for name in names:
        del event['body'][name]
    return event


def _capture_query(timeseries, monkeypatch):
    """Record timeseries_get's arguments and return an empty 200 (no DB)."""
    calls = []

    def capture(*args):
        calls.append(args)
        return {'http_code': '200 OK', 'response': 'reach_id\n'}, 0
    monkeypatch.setattr(timeseries, 'timeseries_get', capture)
    return calls


VALIDATION_MESSAGES = [
    ('missing', _event_without('start_time', 'end_time'), '400: Missing required parameters: start_time, end_time'),
    ('missing_one', _event_without('fields'), '400: Missing required parameter: fields'),
    ('did_you_mean_spelling', _event_without('start_time', start_date='2023-06-04T00:00:00Z'),
     "400: Missing required parameter: start_time. Unknown parameter 'start_date': did you mean start_time?"),
    ('did_you_mean_alias', _event_without('feature_id', 'end_time', 'output', reach_id='71224100223', end_date='x', format='csv'),
     "400: Missing required parameters: feature_id, end_time. Unknown parameter 'reach_id': did you mean feature_id? "
     "Unknown parameter 'end_date': did you mean end_time? Unknown parameter 'format': did you mean output?"),
    ('feature', _event(feature='reach'), "400: feature 'reach' is not valid. Use Reach, Node, or PriorLake (case-sensitive)."),
    ('collection_name', _event(collection_name='SWOT_L2_HR_RiverSP_C'),
     "400: collection_name 'SWOT_L2_HR_RiverSP_C' is not valid. Valid: SWOT_L2_HR_RiverSP_D, SWOT_L2_HR_LakeSP_D, SWOT_L2_HR_RiverSP_2.0"),
    ('mismatch', _event(collection_name='SWOT_L2_HR_LakeSP_D'), '400: SWOT_L2_HR_LakeSP_D has no Reach data. Use collection_name=SWOT_L2_HR_RiverSP_D'),
    ('feature_id', _event(feature_id='7730001053 '), "400: feature_id '7730001053 ' must be digits only."),
    ('start_time', _event(start_time='2024-01-01'), "400: start_time '2024-01-01' is not valid. Use YYYY-MM-DDTHH:MM:SSZ"),
    ('end_time_plus', _event(end_time='2023-06-23T00:00:00 00:00'),
     "400: end_time '2023-06-23T00:00:00 00:00' is not valid. Use YYYY-MM-DDTHH:MM:SSZ ('+' in a URL becomes a space: use Z or %2B.)"),
    ('start_after_end', _event(start_time='2025-07-26T00:00:00Z', end_time='2025-07-20T00:00:00Z'),
     '400: start_time 2025-07-26T00:00:00Z is after end_time 2025-07-20T00:00:00Z'),
    ('output', _event(output='xml'), "400: output 'xml' is not valid. Use csv, geojson, or csv_file"),
    ('compact', _event(compact='yes'), "400: compact 'yes' is not valid. Use true or false"),
    ('fields', _event(fields='wse_x,node_id,sos_consensus_q,lake_id,wse_x'),
     '400: Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: wse_x (unknown), node_id (Node field; use node_fields), '
     f'sos_consensus_q (only in SWOT_L2_HR_RiverSP_2.0), lake_id (PriorLake field). Valid fields: {FIELDS_URL}'),
    ('fields_no_unknown', _event(fields='reach_id,node_id'),
     '400: Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: node_id (Node field; use node_fields).'),
    ('fields_empty', _event(fields=' , '), '400: fields is empty. List fields, e.g. fields=reach_id,time_str,wse'),
    ('node_fields', _event(node_fields='slope,wse_x'),
     f'400: Invalid node_fields in SWOT_L2_HR_RiverSP_D: slope (Reach field; use fields), wse_x (unknown). Valid fields: {FIELDS_URL}'),
    ('node_fields_sos', _event(node_fields='node_id,sos_consensus_q'),
     '400: Invalid node_fields in SWOT_L2_HR_RiverSP_D: sos_consensus_q (Reach field, only in SWOT_L2_HR_RiverSP_2.0).'),
    ('node_fields_empty', _event(node_fields=''), '400: node_fields is empty. List node fields, e.g. node_fields=node_id,time_str,wse'),
    ('node_fields_feature', _event(feature='Node', feature_id='71224100220011', fields='node_id', node_fields='wse'),
     '400: node_fields only works with feature=Reach (got feature=Node).'),
    ('long_value', _event(feature_id='1' * 99 + 'abc'), f"400: feature_id '{'1' * 99}a...' must be digits only."),
    ('long_field', _event(fields='x' * 120), f"400: Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: {'x' * 100}... (unknown). Valid fields: {FIELDS_URL}"),
    ('start_time_overflow', _event(start_time='0001-01-01T00:00:00+01:00'),
     "400: start_time '0001-01-01T00:00:00+01:00' is not valid. Use YYYY-MM-DDTHH:MM:SSZ"),
    ('fields_empty_2_0', _event(collection_name='SWOT_L2_HR_RiverSP_2.0', fields=' , '),
     '400: fields is empty. List fields, e.g. fields=reach_id,time_str,sos_consensus_q'),
    ('fields_node_2_0', _event(collection_name='SWOT_L2_HR_RiverSP_2.0', fields='reach_id,node_id'),
     '400: Invalid fields for Reach in SWOT_L2_HR_RiverSP_2.0: node_id (Node field; use node_fields with SWOT_L2_HR_RiverSP_D).'),
]


@pytest.mark.parametrize('event, message', [case[1:] for case in VALIDATION_MESSAGES], ids=[case[0] for case in VALIDATION_MESSAGES])
def test_validation_messages(timeseries, monkeypatch, event, message):
    """Each validation problem gets its own message, before any DB call."""
    db_calls = _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(event, _Context())

    assert str(exc_info.value) == message
    assert (exc_info.value.http_code, exc_info.value.code) == (400, 'BAD_REQUEST')
    assert not db_calls


def test_print_all_messages(timeseries):
    """Print every validation message for review: pytest tests/test_api_errors.py -k print_all -s"""
    events = [('empty', {'body': {}, 'headers': _event()['headers']})] + [case[:2] for case in VALIDATION_MESSAGES]
    for name, event in events:
        with pytest.raises(timeseries.RequestError) as exc_info:
            timeseries.get_request_parameters(event, '*/*')
        print(f'{name}: {exc_info.value}')


def test_empty_request_returns_example(timeseries, caplog):
    """No parameters at all -> a 400 with an example request and the docs link, logged as EMPTY_REQUEST."""
    with caplog.at_level(logging.INFO), pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler({'body': {}, 'headers': _event()['headers']}, _Context())

    assert str(exc_info.value) == ('400: No parameters given. Example: /timeseries?feature=Reach&feature_id=18180900091'
                                   '&start_time=2024-01-12T00:00:00Z&end_time=2024-02-03T00:00:00Z&fields=reach_id,time_str,wse '
                                   'Docs: https://podaac.github.io/hydrocron/')
    assert _response_logs(caplog)[-1]['code'] == 'EMPTY_REQUEST'


def test_several_problems_in_one_400(timeseries, monkeypatch):
    """Missing parameter + bad date + bad fields -> one 400 listing all, in parameter order."""
    _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event_without('end_time', start_time='2024-01-01', fields='reach_id,wse_x'), _Context())

    assert str(exc_info.value) == ("400: Missing required parameter: end_time | start_time '2024-01-01' is not valid. "
                                   "Use YYYY-MM-DDTHH:MM:SSZ | Invalid fields for Reach in SWOT_L2_HR_RiverSP_D: "
                                   f"wse_x (unknown). Valid fields: {FIELDS_URL}")


def test_dependent_checks_skipped(timeseries, monkeypatch):
    """A bad feature skips the fields check (fields depend on it); independent checks still run."""
    _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(feature='River', feature_id='12a', fields='wse_x'), _Context())

    assert str(exc_info.value) == ("400: feature 'River' is not valid. Use Reach, Node, or PriorLake (case-sensitive). | "
                                   "feature_id '12a' must be digits only.")


@pytest.mark.parametrize('event, message', [
    (_event_without('start_time', collection_name='SWOT_L2_HR_LakeSP_2.0', feature='PriorLake', feature_id='12a'),
     '410: PriorLake data for SWOT_L2_HR_LakeSP_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_LakeSP_D'),
    (_event_without('feature', 'fields', collection_name='SWOT_L2_HR_RiverSP_node_2.0'),
     '410: Node data for SWOT_L2_HR_RiverSP_node_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_RiverSP_D'),
    (_event_without('end_time', collection_name=RIVER_2_0, node_fields='node_id'),
     '410: Node data for SWOT_L2_HR_RiverSP_2.0 has been retired from Hydrocron. Use collection_name=SWOT_L2_HR_RiverSP_D'),
    (_event_without('end_time', collection_name=RIVER_2_0, fields='reach_id,wse'),
     f'410: These fields are no longer served for {RIVER_2_0}: wse. ' + RETIRED_FIELDS_MESSAGE),
], ids=['missing_and_bad_value', 'missing_feature_and_fields', 'node_fields', 'retired_field'])
def test_retired_410_before_other_problems(timeseries, monkeypatch, event, message):
    """Retired 2.0 data -> the 410 first, even with missing or bad parameters (they're checked again on Version D)."""
    _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(event, _Context())

    assert _render(str(exc_info.value)) == message


def test_retired_2_0_reach_without_retired_data_gets_400(timeseries, monkeypatch):
    """A 2.0 reach request asking for nothing retired -> the usual 400 for its other problems."""
    _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event_without('end_time', collection_name=RIVER_2_0, fields='reach_id,time_str'), _Context())

    assert str(exc_info.value) == '400: Missing required parameter: end_time'


def test_no_hint_for_parameter_already_sent(timeseries, monkeypatch):
    """An unknown name close to a parameter that was sent gets no hint."""
    _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event_without('end_time', start_date='x'), _Context())

    assert str(exc_info.value) == '400: Missing required parameter: end_time'


def test_unknown_parameter_ignored_on_valid_request(timeseries, monkeypatch):
    """An unknown parameter on an otherwise valid request is still ignored (no new 400s for working clients)."""
    calls = _capture_query(timeseries, monkeypatch)

    timeseries.lambda_handler(_event(format='csv'), _Context())

    assert len(calls) == 1


@pytest.mark.parametrize('start_time, end_time, expected', [
    ('2025-07-20T00:00:00-07:00', '2025-07-21T00:00:00-07:00', ('2025-07-20T07:00:00Z', '2025-07-21T07:00:00Z')),
    ('2025-07-20T00:00:00+00:00', '2025-07-21T00:00:00-00:00', ('2025-07-20T00:00:00Z', '2025-07-21T00:00:00Z')),
    ('2025-07-20T05:30:00+0530', '2025-07-21T00:00:00Z', ('2025-07-20T00:00:00Z', '2025-07-21T00:00:00Z')),
    ('2025-7-2T0:0:0Z', '2025-07-21T00:00:00Z', ('2025-07-02T00:00:00Z', '2025-07-21T00:00:00Z')),
])
def test_times_converted_to_utc(timeseries, monkeypatch, start_time, end_time, expected):
    """Times with an offset are queried in UTC as ...Z, the stored range_start_time format (string compare)."""
    calls = _capture_query(timeseries, monkeypatch)

    timeseries.lambda_handler(_event(start_time=start_time, end_time=end_time), _Context())

    assert calls[0][3:5] == expected


def test_start_after_end_compared_in_utc(timeseries, monkeypatch):
    """start_time after end_time is checked in UTC: 01:00-07:00 (08:00Z) is after 07:00Z."""
    _no_db(timeseries, monkeypatch)

    with pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(_event(start_time='2025-07-20T01:00:00-07:00', end_time='2025-07-20T07:00:00Z'), _Context())

    assert str(exc_info.value) == '400: start_time 2025-07-20T08:00:00Z is after end_time 2025-07-20T07:00:00Z'


def test_missing_body_logs_integration_problem(timeseries, caplog):
    """An event without a body dict (bad template / direct invoke) logs one clear line and returns the usual 500."""
    event = _event()
    del event['body']

    with caplog.at_level(logging.INFO), pytest.raises(timeseries.RequestError) as exc_info:
        timeseries.lambda_handler(event, _Context())

    assert exc_info.value.http_code == 500
    assert 'Event has no body dict: API Gateway integration problem' in caplog.text
    assert _response_logs(caplog)[-1]['code'] == 'INTERNAL_ERROR'
