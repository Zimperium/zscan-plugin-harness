# zscan-plugin-harness

## Harness plugin for uploads to zScan

This plugin can be used to upload mobile applications to Zimperium (zScan) to be scanned for vulnerabilities. Using a plugin simplifies integrating mobile application security testing into CI/CD process and enables detection and remediation of vulnerabilities earlier in the application SDLC.

For more information on zScan, please see [Continuous Mobile Application Security Scanning](https://www.zimperium.com/zscan/).

## Prerequisites

1. Zimperium [MAPS](https://www.zimperium.com/mobile-app-protection/) license that includes zScan functionality.
2. A valid application binary (.ipa, .apk, etc.), either built by the current pipeline or otherwise accessible by the plugin.
3. API credentials with permissions to upload binaries. In your console, head over to the Authorizations tab in the Account Management section and generate a new API key. At a minimum, the following permissions are required:

- Common Section: Teams - Manage
- zScan Section: zScan Apps - Manage, zScan Assessments - View, zScan Builds - Upload

## Parameters

### Mandatory

These parameters are mandatory, unless a default value is available as described below.

- **server_url**: console base URL, e.g., `https://ziap.zimperium.com/`
- **client_id** and **client_secret**: API credentials that can be obtained from the console. We recommend using Harness [Text Secrets](https://developer.harness.io/docs/platform/secrets/add-use-text-secrets), as this is sensitive information that enables access to vulnerability reports
- **input_file**: the path or wildcard pattern for the binary or binaries relative to the current workspace. The script also accepts `PLUGIN_INPUT_PATTERN` for this value. A maximum of 5 files may match; narrow the pattern if it matches more.
- **team_name**: name of the team to which this application belongs.  This is required only if submitting the application for the first time; values are ignored if the application already exists in the console and assigned to a team.  If not supplied, the application will be assigned to the 'Default' team

### Optional

These settings are optional and grouped by purpose.

#### Report generation

- **report_format**: report format(s): `json` (default), `sarif`, `pdf`, comma/whitespace-separated combinations such as `sarif,pdf`, or `all`. One upload and assessment produces all requested formats. Unsupported values are ignored with a warning; if none are supported, the script falls back to `sarif`. For more information on SARIF, please see [OASIS Open](https://docs.oasis-open.org/sarif/sarif-v2.1.0/sarif-v2.1.0.html).
- **report_location**: destination folder for the vulnerability report. If not provided, the report is stored in the current workspace.
- **report_file_name**: filename of the report. If not provided, filenames use `zscan-results-<AssessmentID>.<format>`, e.g., `zscan-results-123456789.sarif`. For multiple formats, the configured name's extension is replaced for each format. With multiple input files and a fixed filename, the last report overwrites earlier ones.
- **drone_output**: output file path for the `ZSCAN_OUTPUT_FILE` report variable. Defaults to Harness's `$DRONE_OUTPUT` path when available, otherwise `DRONE_OUTPUT.env`.

#### Scan outcome

- **wait_for_report**: if set to "true" (default), the script will wait for the assessment report to be complete. Otherwise, the script will exit after uploading the binary to zScan. The assessment report can be obtained through the console. Report filename and location parameters are ignored.
- **fail_on_scan_findings**: set to `true` to fail the Harness step when findings match the selected evaluation mode and minimum severity. Defaults to `false`; requires `wait_for_report=true`.
- **scan_evaluation_mode**: `any_finding` (default) or `unaccepted_finding_only`. The latter gates only on findings whose `accepted_status` is `false`.
- **minimum_severity**: lowest severity that triggers gating: `informational`, `low` (default), `medium`, `high`, or `critical`. Best Practices and unknown severities are excluded.

#### Advanced timeout and retry controls

These settings are fine-grained controls and usually do not need to be changed.

- **polling_interval**: legacy wait time for polling the server in seconds. 30 seconds is the default.
- **status_timeout_minutes**: maximum assessment wait, from 1 to 360 minutes (default: 45). Overrides the legacy `report_timeout` setting.
- **report_timeout**: legacy maximum assessment wait in seconds. Use `status_timeout_minutes` for new configurations.
- **report_timeout_minutes**: maximum wait for each report, from 1 to 180 minutes (default: 20).
- **report_poll_interval_seconds**: interval between report download attempts, from 1 to 120 seconds (default: 6).
- **retry_attempts**: total attempts for each transiently failing request, from 1 to 10 (default: 3).
- **retry_delay_seconds**: initial delay between retries, from 0 to 60 seconds (default: 5).
- **retry_backoff_factor**: exponential retry delay multiplier, from 1 to 5 (default: 2; delays are capped at 60 seconds).

#### Build metadata

- **branch**: source code branch that the build is based on.
- **build_number**: application build number.
- **environment**: target environment, e.g., uat, dev, prod.

## Scan results

Requests retry network failures and transient HTTP responses (`408`, `429`, `500`, `502`, `503`, and `504`) using bounded exponential backoff. Status polling treats `404` as not ready; report downloads also treat `404` and `425` as not ready until the configured timeout.

When waiting for results, the plugin always downloads and validates the JSON report and prints total and unaccepted finding counts by severity. JSON is also saved alongside requested report formats when it was not explicitly requested. If `fail_on_scan_findings` is enabled, the JSON findings are evaluated using `scan_evaluation_mode` and `minimum_severity`.

The image uses `/harness` as its working directory, which Harness mounts as the shared workspace for the stage. The default report location (`.`) therefore saves reports there. If you override `report_location`, use a path under `/harness` for reports to remain available to other steps. The report path is also written as `ZSCAN_OUTPUT_FILE` to Harness's `$DRONE_OUTPUT` file when provided. Reference it in a later step with `<+steps.zscan.output.outputVariables.ZSCAN_OUTPUT_FILE>` (replace `zscan` with the Plugin step ID). For multiple input files, this output points to the final successfully generated report.

The workspace is destroyed at the end of the stage. To use a report in a different stage, upload it as an artifact in the producing stage and download it in the consuming stage.

## Container end-to-end tests

The end-to-end tests build the plugin image and run it against a local mock zScan API. They verify report downloads, Harness output variables, and findings-based failure behavior without zScan credentials or a live console.

Run them locally with Docker and Python 3:

```bash
python3 tests/e2e/run.py
```

The same tests run on pushes, pull requests, or manually through the **Container end-to-end tests** GitHub Actions workflow.

## Usage

Please refer to Harness [Drone Plugin Documentation](https://developer.harness.io/docs/continuous-integration/use-ci/use-drone-plugins/run-a-drone-plugin-in-ci) for instructions on using plugins as steps in your Harness pipelines.  You will need to provide the following information:

- A Docker v2 compatible Container Registry. Zimperium does not currently provide a public registry for this plugin, so you will need to build and push the image to your own registry.  Please refer to the Dockerfile in this repository for instructions on building the image.
- Image URL: Based on the registry you are using, this will be something like `myregistry.com/zscan-plugin-harness:latest`.
- "Optional Configuration" parameters, as described above.  Please note, that even though the plugin configuration step calls these 'optional', you need to provide the mandatory parameters, as described above, for the plugin to work correctly.

We strongly recommend using Harness [Text Secrets](https://developer.harness.io/docs/platform/secrets/add-use-text-secrets) for the `client_id` and `client_secret` parameters, as these are sensitive credentials that enable access to vulnerability reports.

## License

This plugin is licensed under the MIT License. By using this plugin, you agree to the following terms:

```text
MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Enhancements

Submitting improvements to the plugin is welcomed and all pull requests will be approved by Zimperium after review.
