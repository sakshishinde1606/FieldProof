# Real data validation checklist

This checklist governs any move from recorded fixture observations to real Sentinel-2 data. It is a feasibility gate, not approval to use FieldProof for claims decisions. Keep the dashboard on stored observations; run the Earth Engine spike separately and record its output and review.

## 1. Authoritative parcel boundaries

- [ ] Obtain one parcel polygon from an authoritative source for the intended Ludhiana wheat evaluation. Record the provider, dataset/version, retrieval date, custodian, and contact or provenance record.
- [ ] Confirm the polygon represents the insured agricultural parcel, not a village, cadastral block, or illustrative demo shape. Confirm the parcel identifier can be linked to the relevant policy/claim under an approved data-handling process.
- [ ] Record the source CRS and coordinate order. Convert the one-feature GeoJSON supplied to the spike to EPSG:4326 longitude/latitude; do not relabel coordinates without transforming them.
- [ ] Confirm the geometry is valid, non-empty Polygon or MultiPolygon and is not self-intersecting. Keep holes and multipart geometry when they reflect the authoritative boundary. Record any repairs and have the data owner approve them.
- [ ] Calculate parcel area in an appropriate local projected CRS and compare it with the authoritative area. Resolve material differences before analysis. The current importer accepts GeoJSON in EPSG:4326; the spike consumes that geometry directly.
- [ ] Obtain written confirmation that the source permits this use, processing in Earth Engine, storage of derived parcel observations, and display/export to the intended analysts. Check redistribution, retention, attribution, and deletion terms. Do not put claimant PII into fixture or benchmark data.
- [ ] Keep a source record and approved one-feature GeoJSON outside the repository unless its license explicitly permits committing it.

**Boundary gate:** no-go if provenance, parcel identity, CRS conversion, geometry validity, area agreement, or usage rights are unresolved. A synthetic parcel is never an acceptable substitute for this gate.

## 2. Earth Engine project, authentication, and quota

- [ ] Choose a Google Cloud project controlled by the organization that will run the evaluation.
- [ ] Enable the Earth Engine API for that project and register the project for the applicable commercial or eligible noncommercial use. Confirm the account has the required project permissions.
- [ ] Check the project's current Earth Engine tier, request/concurrency quotas, billing requirements, and restrictions. Plan a one-parcel, one-window spike first; do not parallelize or retry around quota limits.
- [ ] Install the repository's Python dependencies in the intended local environment. Authenticate the operator using `earthengine authenticate` (or the supported `ee.Authenticate()` flow), then verify that credentials belong to the intended account. Do not commit credential files.
- [ ] Set `GEE_PROJECT` for later application ingestion. For the spike, pass the project explicitly with `--project`.
- [ ] Run a small authenticated initialization/read before the full reduction and record the project ID, account/identity, date, errors, and quota observations without recording secrets.

Earth Engine requires a registered Cloud project with the API enabled and valid access. Review the current [Earth Engine access](https://developers.google.com/earth-engine/guides/access), [authentication](https://developers.google.com/earth-engine/guides/auth), and [usage/quota](https://developers.google.com/earth-engine/guides/usage) guidance before the run; project registration and quotas can change.

## 3. Sentinel-2 coverage for Ludhiana wheat, rabi 2024–25

The target date window is **November 1, 2024 through April 30, 2025**. The spike reads `COPERNICUS/S2_SR_HARMONIZED`, filters by parcel and scene-level `CLOUDY_PIXEL_PERCENTAGE < 80`, masks SCL cloud-shadow, cloud, cirrus, and snow classes, computes a median NDVI composite, and reduces NDVI and valid-pixel coverage at 10 m by default.

- [ ] Verify the parcel intersects scenes in the full target window and inspect acquisition dates and scene count. A nonzero scene count alone is insufficient because scene-level cloud percentage does not show parcel-level usable coverage.
- [ ] Inspect the spike's `valid_pixel_fraction` result as a fraction from 0 to 1; convert it to percent for review. Confirm the mask and reduction produce plausible values for the parcel. Check for missing/null output, edge effects, mixed land cover, and small-polygon pixel limitations.
- [ ] Inspect temporal coverage across the crop season, not just the full-window median. Identify whether there are usable observations before and after the reported loss date and whether long cloudy gaps obscure the event. The spike is a single-window feasibility check, not a full time-series validation.
- [ ] Review NDVI and coverage against independent local agronomic/remote-sensing knowledge. Check that the parcel boundary and scale are suitable and that clouds, shadows, cirrus, and snow are excluded as intended.
- [ ] Compare against the configured scoring minimum of 50% valid pixels and the scoring minimum of two quality-qualified observations. Passing a single full-window coverage check does not establish that those scoring requirements are met across the baseline and post-loss windows.
- [ ] Record the date range, scene count, returned reduction properties, scale, project, script revision, parcel source reference, and reviewer decision. Keep raw output access-controlled and remove identifiers not required for analysis.

## 4. Run the one-parcel spike

Use an authoritative one-feature GeoJSON in EPSG:4326. Run from the repository root in the environment where Earth Engine credentials and backend dependencies are available:

```text
earthengine authenticate
python -m app.gee_spike --geojson <path-to-approved-one-parcel.geojson> --project <registered-cloud-project-id> --start 2024-11-01 --end 2025-04-30 --scale 10 --output gee-spike-result.json
```

The script is in `backend/app/gee_spike.py`. If the repository root is not on the Python import path, run it from `backend/` as `python -m app.gee_spike ...`. It requires exactly one Polygon or MultiPolygon feature. It exits with a feasibility failure when no scenes match. Review the JSON output rather than treating successful process exit as a pass. Do not use the synthetic seeded geometry for this test.

## 5. Go/no-go decision

### Go to a controlled ingestion pilot only when all are true

- [ ] Boundary source, identity, CRS, area, geometry, usage rights, retention, and analyst access have written approval.
- [ ] Earth Engine authentication, registered Cloud project, enabled API, eligible access tier, and available quota are confirmed by the project owner.
- [ ] The spike returns scenes and plausible parcel-level NDVI/coverage, with no unresolved errors or geometry/mask issues.
- [ ] The full-season coverage is adequate to investigate the intended claim window, including usable evidence on both sides of loss dates. The configured 50% valid-pixel and two-observation minimums can be assessed for the actual baseline/post-loss windows.
- [ ] A domain reviewer signs off on the coverage report, limitations, and a small controlled pilot plan. Derived observations remain labeled and traceable to source/version.

### No-go; stay on fixtures when any are true

- [ ] Boundary authority, rights, identity, or CRS is uncertain.
- [ ] There are no matching scenes, reduction output is null/implausible, valid pixels are below the configured minimum, or key pre/post-loss windows lack usable observations.
- [ ] Cloud gaps, mixed pixels, parcel size, or boundary quality prevent a reliable interpretation for the target use.
- [ ] Earth Engine access/quota, reproducibility, access control, retention, or data review is unresolved.

If no-go, record the failure and evidence, continue using recorded fixtures for software development only, and do not describe fixture results as real satellite evidence. A go decision permits only a controlled ingestion pilot; it does not validate the scoring model for operational ranking.
