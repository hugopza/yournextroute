# Recorded public job-board samples

Recorded on 2026-12-08 with one HTTPS GET per board. Both returned HTTP 200 and 11 jobs.

| File | Request |
| --- | --- |
| `greenhouse_flipdish.json` | [Flipdish, Greenhouse](https://boards-api.greenhouse.io/v1/boards/flipdish/jobs?content=true) |
| `ashby_wayflyer.json` | [Wayflyer, Ashby](https://api.ashbyhq.com/posting-api/job-board/wayflyer?includeCompensation=true) |

Each sample retains two public listings and the fields needed for normalization tests.
Greenhouse's `meta.total` reflects the trimmed array. Long descriptions, unused metadata
and compensation were omitted. Synthetic cases in the Python tests are fictional and
exercise description sanitization, missing values and failure handling.
