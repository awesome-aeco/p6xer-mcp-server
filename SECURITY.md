# Security policy

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. Do not open a public issue for a security problem. Expect a first response within 7 days.

## Scope

This server reads XER files from the local disk and returns their contents to the connected MCP client. It never changes an XER file and makes no network requests. One tool, `write_schedule_report`, writes a new report file next to the XER file, only when asked; it refuses to replace an existing file unless told to. Relevant reports include path handling problems, parsing crashes triggered by crafted XER files, and dependency vulnerabilities.

## Supported versions

Only the latest release on PyPI receives fixes.
