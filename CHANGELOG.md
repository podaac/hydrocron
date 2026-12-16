# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
    - Test suite: `restore_items` fixture so tests that must modify the shared seeded tables can put them back
### Changed
    - Test suite performance: the API test DynamoDB tables are created and seeded once per session instead of once per test (~10s per test of setup), and seeded with `batch_writer` instead of one `put_item` per item
    - Test suite: `hydrocron_dynamo_table` and the track-ingest fixture now only drop their own tables
    - Issue 345 - Clearer 400 errors and time fixes:
        - New 400 text: each lists every problem and how to fix it
        - Empty request: example request + docs link; misspelled parameters: "did you mean" hint
        - `start_time` after `end_time`: 400 (was 500)
        - A row exactly at `end_time` is now returned (was always missed)
        - UTC offsets (e.g. `-07:00`) are converted to UTC (were ignored)
        - Authorizer logs a warning (masked key) for an unknown `x-hydrocron-key`
### Deprecated
### Removed
### Fixed
### Security

## [1.12.0]

### Added
    - Issue 281 - Hydrocron listed as a CMR service for `SWOT_L2_HR_LakeSP_D`
### Changed
    - Issue 255 - Updated `node_fields` docs with production examples and tips
    - Issue 281 - Docs: Version 2.0 retirement notice, reach fields list, and 410 / 503 / 500 response codes
    - Issue 281 - Docs: Version 2.0 wording after release (intro SoS Discharge note, consistent terms), example request with all Version 2.0 reach fields
    - Issue 281 - Collection / feature mismatch returns a clear 400 instead of "Feature ID not found"
    - Issue 345 - Unexpected errors return 500 with a request ID, without internal detail
    - Issue 345 - DynamoDB throttling returns 503
    - Issue 345 - Error messages are JSON-escaped; one log line per response with `http_code` and `code`
### Deprecated
### Removed
    - Issue 281 - Version 2.0 node and lake data retired (HTTP 410); Version 2.0 reaches serve only SoS, ID, time and SWORD fields
### Fixed
    - Issue 281 - Local Docker healthcheck uses a Version D reach
    - Issue 345 - Lambda runtime errors could return HTTP 200; they now return 500
### Security
    - Removed the AWS base image's unused pip (#418)

## [1.11.0]

### Added
    - Issue 255 - Added `node_fields` parameter to return a reach and all of its nodes in one request (new `ReachIdIndex` GSI on the node tables)
### Changed
### Deprecated
### Removed
### Fixed
    - Issue 399 - Fixed "Float types are not supported" ingest error - discovered with DLQ
    - Fixed the 6 MB response size check to measure responses as Lambda returns them (CSV JSON-encoded, Unicode unescaped)
### Security
    - Docker image: apply latest Amazon Linux 2023 OS security updates (glibc, rpm, and others) and stop shipping pip in the Lambda package (its vendored setuptools/urllib3/msgpack were flagged as High CVEs)

## [1.10.1]

### Added
### Changed
### Deprecated
### Removed
### Fixed
    - Fixed false 413 errors by measuring the actual response payload against the size limit
### Security

## [1.10.0]

### Added
    - Issue 384 - Add units (m^3/s) to the SoS discharge fields, served as constants in the API response
    - Issue 317 - Ability to download CSV file
### Changed
    - Issue 220 - Update terraform aws provider to 6.0 
    - Issue 389 - Added SQS queues after SNS for CNM responses to enable retries and a dead-letter queue
### Deprecated
### Removed
### Fixed
    - Issue 252 - Get skeleton local Docker install working again and update readme instructions
    - Issue 382 - Large timeseries queries failed with an out-of-memory error shown to clients as "Endpoint request timed out"; resolved by increasing the Lambda memory from 128 MB to 1024 MB, which also improved response time (~9x faster)
    - Fixed the 6 MB response-size guard, which used `sys.getsizeof()` on the results container (~200 bytes) and never fired; it now measures the real result size and returns a fast 413
### Security

## [1.9.0]

### Added
    - Issue 371 - Hydrocron ingest migration with consolidated cumulus - Add Account IDs 
    - Issue 358 - Add requester-pays support to S3 `download_file` calls
    - Issue 308 - Add SOS Hydrology V3 products to SWOT_L2_HR_RiverSP_2.0 collection 
### Changed
### Deprecated
### Removed
### Fixed
    - Issue 346 - SWORD version incorrect for version D
    - Issue 288 - Ensure collection version is populated in Hydrocron DynamoDB table fields
### Security

## [1.8.0]

### Added
### Changed
    - Issue 329 - Fix docs so they deploy when we make a new release
    - Issue 321 - Make SWOT Version D the default collection, and update docs
    - Issue 292 - Ensure collection_name query parameter returns SWOT data for child collections
### Deprecated
### Removed
### Fixed
### Security

## [1.7.0]

### Added
    - Issue 304 - Add wse_sm, wse_sm_u, wse_sm_q, wse_sm_q_b (smoothed WSE) fields for Version D Node features
    - Issue 261 - Add qual_f_b for Version D Lake features
    - Added Regression Test Suite to test live API in UAT and OPS
    - Issue 306 - CORS header missing on responses with 4xx error results
### Changed
    - Updated Python to 3.12
    - Updated docs
### Deprecated
### Removed
### Fixed
### Security
    - Updated Actions versions, poetry version to 2.3.2, and dependency versions

## [1.6.4]

### Added
### Changed
### Deprecated
### Removed
### Fixed
    - Issue 254 - granuleUR field can only be returned for reaches, fails for nodes and prior lakes
    - Issue 208 - Using spaces in requested fields provides default fields instead of requested
### Security

## [1.6.3]

### Added
### Changed
### Deprecated
### Removed
### Fixed
    - Issue 279 Release SWOT River Version D, track ingest collection name validation
### Security

## [1.6.2]

### Added
    - Issue 289 - API key request for UMass 
### Changed
    - Issue 278 - Increase monthly request quota for Confluence global pull
### Deprecated
### Removed
### Fixed
### Security

## [1.6.1]

### Added
    - Issue 282 - API Key request for bulk download (Fathom API key)
### Changed
### Deprecated
### Removed
### Fixed
### Security

## [1.6.0]

### Added
    - Issue 229 - Create new database tables for version d collections
    - Issue 234 - Add documentation on collection versioning
    - Issue 233 - Create new API parameter for user to specify data version
    - Issue 273 - Modify the logging of the timeseries Lambda response object to reduce the log statement size
    - Issue 267 - Modify track ingest operations to support new collection versions
### Changed
### Deprecated
### Removed
### Fixed
### Security

## [1.5.0]

### Added
    - Issue 211 - Query track ingest table for granules with "to_ingest" status
    - Issue 212 - Update track ingest table with granule status
    - Issue 203 - Construct CNM to trigger load data operations and ingest granule
    - Issue 236 - Allow UAT query of CMR to support querying in different venues
    - Issue 250 - Handle overlapping times with unique CRIDS
### Changed
    - Issue 251 - Add note to readme to point to documentation
### Deprecated
### Removed
### Fixed
    - Issue 258 - Granules with very large feature counts cannot be added to hydrocron
    - Issue 235 - Track ingest table can be populated with granules that aren't loaded into Hydrocron
    - Issue 248 - Track ingest operations need to query UAT for granule files if track ingest is running in SIT or UAT
### Security

## [1.4.1]

### Added
### Changed
### Deprecated
### Removed
### Fixed
    - Issue 243 - Fix cases where not all time steps were returned for a feature id
### Security

## [1.4.0]

### Added
    - Issue 205 - Define a an API key for the Confluence workflow and usage plan limits
    - Issue 201- Create table for tracking granule ingest status
    - Issue 225 - Create one track ingest table per feature type
    - Issue 222 - Add operations to load granule Lambda to write granule record to track ingest database
    - Issue 198 - Implement track ingest lambda function CMR and Hydrocron queries
    - Issue 193 - Add new Dynamo table for prior lake data
    - Issue 196 - Add new feature type to query the API for lake data
### Changed
### Deprecated 
### Removed
### Fixed
    - Issue 210 - Features with large geometries cannot be loaded
### Security

## [1.3.0]

### Added
    - Issue 186 - Implement API keys to control usage
    - Issue 183 - Update documentation examples and provide a brief intro to the timeseries endpoint
    - Issue 100 - Add option to 'compact' GeoJSON result into single feature
    - Issue 101 - Add support for HTTP Accept header
    - Issue 102 - Enable compression for API Responses
### Changed
### Deprecated 
### Removed
### Fixed
    - Issue 175 - Update all documentation to point to OPS instead of UAT
### Security

## [1.2.0]

### Added
    - Issue 124 - Log granule name on ingest
    - Issue 155 - Log feature ids on database write
    - Issue 21 - Create tutorial documentation
    - Issue 142 - Add fields to support OPS monitoring and set up indexes to query on them
### Changed
    - Issue 161 - Remove obscure_data option from load data lambdas before OPS loading, add environment variable.
### Deprecated 
### Removed
### Fixed
    - Issue 169 - 403 Error when accessing grnule through bulk load_data
    - Issue 158 - Use Lambda role instead of EDL for s3 connection
    - Issue 104 - Prevent nodes from being loaded into the reach table
### Security

## [1.1.0]

### Added 
    - Issue 77 - Create UMM-S record for hydrocron
    - Issue 89 - Pass headers to timeseries Lambda and test for 'Elastic-Heartbeat' in 'User-Agent' header
    - Issue 126 - Capture and log the client IP address
    - Issue 24 - Indicate which collection version the data belongs to
    - Issue 13 - Add SWORD version from shp.xml to DB entries
    - Issue 85 - Add variable units to API response
    - Issue 78 - Use a VPC endpoint and policies to access DynamoDB
    - Issue 70 - Enable notification of swot shapefile to tva
    - Issue 91 - Add CORS headers to API responses
    - Issue 79 - Generate data for use by benchmarks
    - Issue 88 - There are no CloudWatch logs for the API Gateway
    - Issue 13 - Add SWORD version from shp.xml to DB entries
### Changed
    - Issue 125 - Provide better time series Lambda function logging
    - Issue 132 - Update documentation for OPS release
    - Issue 127 - Return a 400 (not 404) response code and a better error message when there is no data in the start/end dates requested
    - Issue 108 - Update collection to 2.0, backload 2.0 data
    - Issue 59 - Using GeoDataFrame to work with data returned from db
    - Issue 75 - Update log messaging format
    - Issue 60 - Encapsulate DyanmoDB under a single shared module
    - Issue 60 - Improved error handling
### Deprecated 
### Removed
    - Issue 39 - Clean up code, removed comments and unused parameters
### Fixed
    - Issue 131 - Error message when incorrect time format entered suggests a time format that also fails
    - Issue 105 - Only benchmarking data is being loaded even when load_benchmarking_data flag is false
    - Issue 44 - Load data lambda only loads the first granule found in the time range
    - Issue 116 - CICD will not publish when build run as workflow dispatch
    - Issue 146 - Fixed value of URL and RelatedURLs in UMM-S record
### Security

## [1.0.0]

### Added
    - Issue 41 - Update API documentation with query response examples
    - Issue 27 - Create lambda function to execute database loading
    - Issue 9 - Create API Usage Documentation
    - Issue 4 - User guide for how to run database load script manually
    - Issue 12 - Move all constants to separate constants file
    - Issue 6 - Pylint and Flake8 configured
    - Issue 6 - Github Actions
    - Issue 8 - Hydrocron API implementation with mysql local database
    - Issue 23 - Added github actions with Snyk, pylint, flake8
    - Issue 7 - Added actions to build.yml to upload docker container to registry
    - Issue 7 - Fixed poetry.lock to account for new vulnerability detected in Synk, given that we are going to remove flask
### Changed
    - Issue 8 - Hydrocron API implementation with dynamodb local database
    - Issue 8 - Rearrange database code
    - Issue 8 - Rearrange tests
    - Issue 8 - Add script to load data
### Deprecated 
### Removed
    - Issue 18 - Remove Flask
    - Issue 52 - Remove partial_f from data columns to obscure
### Fixed
    - Issue 42 - Change database query to use time range
    - Issue 36 - Request mapping template was not transforming request parameters correctly resulting in 500 internal server errors
    - Issue 33 - Obscure data sometimes fails when 1 is chosen multiplier in randomization
    - Issue 45 - Fixed columns filtering bug
    - Issue 38 - Fix bug: specification does not match actual returned content (csv)
    - Issue 45 - Fixed columns filtering bug
    - Issue 54 - Fixed output format
    - Issue 55 - Fixed cvs with geometry bug
    - Issue 62 - Fix mismatch in specification and api 
    - Issue 64 - Fix bug by parsing just the request query params
### Security
