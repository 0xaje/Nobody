# Both SDKs read a PDF as JSON

**Where:** Nobody, the SDKs for Python and TypeScript\
**Version:** Nobody, commits up to 2 January\
**Server:** seen while reading the code for a live test, before it ran\
**How serious:** middle: `job_pdf` and `records` always ended in an error

**What we ran:** nothing yet: `tests/live/sdk.py` was being written, which asks for a job's PDF through the SDKs.

**What we expected:** the bytes of the PDF.

**What happened:** both methods give the answer to a JSON parser, which a PDF and a page are not for.

**How often:** always.

**Cause:** the methods are written by `sdk/generate.py` from the service's list of routes, where a route that answers a file has to say so. Four did not: `proof`, `report`, `pdf` and `records`. The first two have methods written by hand, which were right.

**Our fix:** the four say so, and the API's description (OpenAPI) is right about them with that.

**Test that proves it is solved:** `test_a_route_that_answers_a_file_says_so` in `tests/unit/test_sdk.py` looks at what every route answers; `tests/live/sdk.py` reads a real job's PDF in both languages.
