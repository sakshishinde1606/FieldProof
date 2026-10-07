# FieldProof demo rehearsal

FieldProof ranks claims for analyst review; it does not prove fraud or decide indemnity. This script uses only seeded synthetic data and stored fixture observations.

## Start the demo

1. Copy `.env.example` to `.env` and change the demo secrets if the machine will be shared.
2. Start the stack and wait for the migration and MinIO initialization services to complete:

   ```text
   docker compose up --build
   ```

3. In a second terminal, seed the users, parcels, and claims, then ingest all deterministic fixture observations:

   ```text
   docker compose exec api python -m app.cli seed-demo
   docker compose exec api python -m app.cli ingest-all-synthetic-observations
   ```

4. Open `http://localhost:3000` and sign in with the values in `.env` (the defaults are `admin@example.test` and `change-me`).

## Rehearsal path

1. **Queue:** Show the Claim ranking queue. The seeded claims start unassessed, so their rows have no score or risk band until an assessment is run. Once present, assessments sort by score descending; the queue offers status and risk-band filters, including `insufficient_data`.
2. **Benchmark:** At the top of the queue, show the scenario benchmark card. Read the precision@K, recall@K, top-decile lift, missing-data rate, and component ablation. State that these are synthetic scenario results, not real-world fraud accuracy.
3. **Case to review:** Open a seeded claim. Since `seed-demo` does not precompute claim assessments, select **Run assessment** and wait for the job to finish. The claim detail page then displays its score and band; use those stored results to explain its review priority. The UI does not guarantee a seeded claim will be in the critical band.
4. **Map:** In Claim evidence, show the stored parcel location. Explain that the synthetic parcel geometry is illustrative.
5. **Chart:** Scroll to the NDVI timeline. Show the stored observation windows, coverage values, and loss-date marker. No live Earth Engine request is made by the dashboard.
6. **Assessment and flags:** If an assessment has not completed in the case step, select **Run assessment** and wait for the job to finish. Show the score, confidence, scoring version, component scores, Isolation Forest cohort percentile, and anomaly feature deviation explanations. Expand **Review flags** to show each flag's explanation, threshold, and feature values. If the evidence is sparse and the computed result is `insufficient_data`, point out that band and the missing-input message; this result depends on the selected claim's stored evidence.
7. **Field visit:** In **Review action**, select **Field visit required**, add a short note, and choose **Record review**. Show the saved decision in **Review history**. The review is tied to the displayed assessment and is recorded in the audit log.
8. **Evidence report:** Select **Download PDF** in the claim header and open the downloaded evidence report. It contains the stored claim, parcel, assessment, flags, and review history.
9. **Queue export:** Return to the queue and select **Download CSV**. Open the file to show the ranked claim rows and assessment fields.
10. **Audit:** The claim page shows review history, not the audit log. If API access is useful during the rehearsal, use the authenticated `GET /api/v1/claims/{claim_id}/audit-events` endpoint from the API docs to show the `assessment.created` and `review.recorded` events for the case.

## Known limitations

- Observations are deterministic fixtures instead of live Sentinel-2 data.
- Parcel geometries and claims are synthetic and contain no claimant PII.
- The benchmark uses synthetic scenario results, not real-world fraud accuracy.
- Neighborhood and Isolation Forest components become unavailable when their evidence or cohort is insufficient; missing data reduces confidence and is not treated as zero risk.
- Live Earth Engine ingestion, real PostGIS deployment, and a full Docker rehearsal depend on the local environment and credentials.
