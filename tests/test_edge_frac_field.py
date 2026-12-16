"""Tests that the edge_frac field is exposed for reaches and nodes."""
import os
import re

from hydrocron.utils import constants

FIELDS_MD = os.path.join(os.path.dirname(__file__), '..', 'docs', 'user-guide', 'fields.md')


def test_reach_columns_include_edge_frac():
    assert 'edge_frac' in constants.REACH_DATA_COLUMNS
    assert 'edge_frac' in constants.REACH_ALL_COLUMNS


def test_node_columns_include_edge_frac():
    assert 'edge_frac' in constants.NODE_DATA_COLUMNS
    assert 'edge_frac' in constants.NODE_ALL_COLUMNS


def test_edge_frac_not_in_lake_or_v2_fields():
    assert 'edge_frac' not in constants.PRIOR_LAKE_ALL_COLUMNS
    assert 'edge_frac' not in constants.REACH_2_0_FIELDS


def test_edge_frac_documented():
    with open(FIELDS_MD, encoding='utf-8') as f:
        text = f.read()
    assert len(re.findall(r'edge_frac', text)) >= 2
