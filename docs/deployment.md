# Deployment on free resources

Use the [local Compose instructions](../README.md#run-the-stack) for development. This runbook covers the separate public environment.

## Phase 10 status

The OpenShift image build completed. The deployment was scaled to zero and the public route was removed before end-to-end verification. The Vercel Hobby workspace was accessible. No frontend was published. Public ingestion, model scoring and dashboard updates remain unverified.

## Backend on Red Hat Developer Sandbox

Use the free [Developer Sandbox](https://sandbox.redhat.com/) and its assigned OpenShift project. The [sandbox FAQ](https://developers.redhat.com/developer-sandbox/FAQ) describes a 30-day trial and a 12-hour pod lifetime. Export any state you need before expiry. Check its expiration, pod lifetime, quota, storage and any outbound network restrictions in the signed-in console. This deployment keeps eight containers in one pod. PostgreSQL, Kafka and MLflow listen on loopback. The public HTTPS route exposes only the aggregate API. Four separate directories on one persistent claim hold the database, broker, collector checkpoint and MLflow files. Replacing the pod interrupts ingestion and the API. Losing the claim loses all four directories.

From the repository root, use the OpenShift CLI with a separate local configuration and the API address for the sandbox cluster. Verify the account and project and check that the resource names are unused before the first deployment. Stop if the free quota or permissions are insufficient.

```sh
umask 077
mkdir -p .state/openshift
export KUBECONFIG="$PWD/.state/openshift/config"
oc login "$SANDBOX_API" --web
oc project "$SANDBOX_PROJECT"
oc whoami
oc project -q
oc get resourcequota,limitrange
oc get deployment,svc,route,pvc,bc,is -l app.kubernetes.io/name=current-bsky
oc auth can-i create builds.build.openshift.io
oc auth can-i create routes.route.openshift.io
```

Build from the reviewed local commit. The archive contains only image inputs. No Git provider access is needed for this step. Generate the secret once on first installation. Keep the same secret while reusing the claim.

```sh
python3 deploy/openshift/manifest.py build | oc apply -f -
git archive --format=tar -o .state/openshift/source.tar HEAD Dockerfile .dockerignore requirements.txt pulse migrations
oc start-build current-bsky --from-archive=.state/openshift/source.tar --follow --wait
image=$(oc get istag current-bsky:latest -o jsonpath='{.image.dockerImageReference}')
openssl rand -hex 32 | tr -d '\n' | oc create secret generic current-bsky --from-file=POSTGRES_PASSWORD=/dev/stdin
python3 deploy/openshift/manifest.py backend --image "$image" | oc apply -f -
oc rollout status deployment/current-bsky --timeout=10m
export VITE_API_URL="https://$(oc get route current-bsky -o jsonpath='{.spec.host}')"
curl -fsS "$VITE_API_URL/api/health"
curl -fsS "$VITE_API_URL/api/overview"
```

The default storage request is 24 GiB. Browser access from other origins is initially disabled. After uploading the frontend below, export `TEST_WEB` with the assigned production HTTPS origin, without a trailing slash. Apply the updated allowlist and verify that the new pod resumes ingestion from its persisted state. Include the same origin on subsequent updates.

```sh
python3 deploy/openshift/manifest.py backend --image "$image" --origin "$TEST_WEB" | oc apply -f -
oc rollout status deployment/current-bsky --timeout=10m
oc logs deployment/current-bsky -c collector --tail=15
curl -fsS -H "Origin: $TEST_WEB" -D - "$VITE_API_URL/api/health"
```

If the sandbox stops a running deployment, check the selected project, quota, claim and secret first. To resume an existing deployment with the same image and storage, run `oc scale deployment/current-bsky --replicas=1`. If the route has been removed, reapply the backend manifest with the original image digest and frontend origin. Repeat the health and public dashboard checks after recovery.

## Alternative Compose backend for a Linux VM

1. Check the free allocation on the chosen host, including memory, disk, transfer, public IP and uptime. The stack used about 2.3 GiB of container memory in one local snapshot, with higher peaks during training. Leave room for the OS, builds and database growth. [Azure for Students](https://azure.microsoft.com/en-in/pricing/offers/ms-azr-0170p/) provides eligible students with limited credits. Check the remaining balance, expiration, spending protection and VM cost before deployment. Keep the spending limit enabled. The Compose override works on Linux hosts with Docker and does not call any provider APIs.
2. Use a host with Docker Compose 2.24.4 or newer, a DNS name, an existing valid certificate and HTTPS ingress. The certificate directory must contain readable `fullchain.pem` and `privkey.pem` files for the non-root API process. Keep the directory outside the repository. Do not make the private key world-readable. The API binds TLS directly. The database, Kafka and MLflow host ports stay on loopback.
3. On the approved host, extract the tracked source from a local `git archive` or check out the private source. Generate a new host-local `.env` as in the README. Set `WEB_ORIGINS` to the exact HTTPS origin of the Vercel production domain without a trailing slash, and `TLS_DIR` to the absolute certificate directory. Keep workstation credentials and database volumes private.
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

For deployment before the source is pushed, [Vercel Drop](https://vercel.com/docs/drop) accepts a prebuilt static ZIP. From the project root, set `VITE_API_URL` to the live API origin. Build the public assets and upload only `.state/dashboard.zip` to the signed-in Hobby workspace.

```sh
npm ci --prefix web
python3 scripts/package_dashboard.py
```

After configuring the final frontend origin in the API, set `TEST_WEB` to the public dashboard origin. Run the following from the project root with the Python and browser test dependencies installed. Verify the reported timestamps and model status before publishing the source.

```sh
.venv/bin/python scripts/check_dashboard.py "$TEST_WEB" "$VITE_API_URL"
TEST_WEB="$TEST_WEB" npm test --prefix web
```

## Operations

After an extended outage, check `docker compose logs collector` for `coverage_gap`. The collector saves the previous cursor as a dated gap marker on the checkpoint volume when Jetstream rejects it or the first replay batch falls entirely outside the database retention period. A new live window then begins. Treat the intervening period as unobserved. The analytics worker resumes from retained event IDs. Its checkpoint stays put when no new events arrive.

Use `docker compose logs --tail 50 SERVICE` for diagnostics. Monitor Kafka consumer lag, broker retention, processor errors, free storage, API response times and MLflow artifact growth. Run a single collector, processor, analytics worker and trainer. This single-node deployment lacks failover. Stop or reduce retention before storage exhaustion. A cursor outside the Jetstream live lookback records a coverage gap. Do not silently infer observations for that interval. If maintenance exceeds Kafka retention, downstream completeness cannot be guaranteed. Restrict public network access to the dashboard and HTTPS API. Keep monitoring and administrative consoles private.
