# Deployment on existing free resources

Use the [local Compose instructions](../README.md#run-the-stack) for development. This runbook covers the separate public environment.

## Phase 10 status

The latest check confirmed access to a Vercel Hobby workspace. No existing Oracle Always Free VM was available to host the collector, Kafka, database, analytics, MLflow and API. Without the backend, there is no production API origin to configure in Vercel. Neither service was deployed. Public availability and continuous end-to-end delivery on the hosted stack remain unverified.

## Backend

1. In the existing Oracle Cloud tenancy, verify that the intended VM and storage are inside the [Always Free allocation](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm). Check the home region, current account usage, available memory, free disk, transfer allowance and authorization. Stop if a new paid resource, plan, billing change or additional authorization is required.
2. Use a host with Docker Compose 2.24.4 or newer, a DNS name, an existing valid certificate and HTTPS ingress. The certificate directory must contain readable `fullchain.pem` and `privkey.pem` files for the non-root API process. Keep the directory outside the repository. Do not make the private key world-readable. The API binds TLS directly. The database, Kafka and MLflow host ports stay on loopback.
3. On the approved host, check out the private source. Generate a new host-local `.env` as in the README. Set `WEB_ORIGINS` to the exact HTTPS origin of the Vercel production domain without a trailing slash, and `TLS_DIR` to the absolute certificate directory. Do not copy a workstation database, key, credential file or test capture into the deployment.
4. Start the backend in the project directory.

```sh
docker compose -f compose.yaml -f compose.oracle.yaml config --quiet
docker compose -f compose.yaml -f compose.oracle.yaml up -d --build --wait \
  kafka postgres migrate collector processor analytics mlflow training api
docker compose -f compose.yaml -f compose.oracle.yaml ps
```

5. Verify the HTTPS certificate and the JSON at `/api/health` and `/api/overview` externally. The TLS override checks the listening socket inside the container. That check alone does not verify the public certificate, DNS or data. Check checkpoint persistence across restarts. Ensure the training worker has accumulated 120 complete intervals and that the model version and scores are advancing. Restart the API after authorized certificate renewal.

## Frontend

Use the approved existing [Vercel Hobby workspace](https://vercel.com/docs/plans/hobby) only for eligible use. Verify that its usage and project fit Hobby. Do not activate a trial, create a new account or enable paid features. The static build root is `web/`. Set the production variable `VITE_API_URL` to the public HTTPS API origin, without a trailing slash or `/api`. This origin will be public in the bundle. Do not put any secrets in Vite variables.

Use the workspace's existing Git integration, or run `vercel link` from `web/` and select the authorized workspace and project. Check the linked target and production variable before running `vercel --prod`. If the production origin changes, update `WEB_ORIGINS` on the server and recreate the API. Verify the exact public production URL from an external browser. Check CORS, two distinct snapshots with advancing watermarks, the graph and all filters. Do not publish a disconnected frontend as a working deployment.

## Operations

After an extended outage, check `docker compose logs collector` for `coverage_gap`. The collector saves the previous cursor as a dated gap marker on the checkpoint volume when Jetstream rejects it or the first replay batch falls entirely outside the database retention period. A new live window then begins. Treat the intervening period as unobserved. The analytics worker resumes from retained event IDs. Its checkpoint stays put when no new events arrive.

Use `docker compose logs --tail 50 SERVICE` for diagnostics. Monitor Kafka consumer lag, broker retention, processor errors, free storage, API response times and MLflow artifact growth. Run a single collector, processor, analytics worker and trainer. This single-node deployment lacks failover. Stop or reduce retention before storage exhaustion. A cursor outside the Jetstream live lookback records a coverage gap. Do not silently infer observations for that interval. If maintenance exceeds Kafka retention, downstream completeness cannot be guaranteed. Restrict public network access to the dashboard and HTTPS API. Keep monitoring and administrative consoles private.
