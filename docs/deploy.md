# Deploy plan: AWS (Phase 7)

Status: **in progress**. Built so far: $5/month budget alert, ECR repository `credo` (with
lifecycle policy), IAM roles `credo-github-deploy` and `credo-ec2-app`, GitHub OIDC provider,
and the Deploy workflow (image push to ECR on every merge to `main`). Not built yet: EC2, RDS,
SSM parameters, S3, Lambda.
Account: a root login for now (decided by the owner); a dedicated IAM admin user is the
recommended next step.

## 1. What gets deployed

```
GitHub (merge to main)
   │  GitHub Actions: tests → build image → push
   ▼
ECR  (private Docker image registry, eu-north-1)
   │  EC2 pulls the image on deploy
   ▼
EC2 t3.micro  (eu-north-1)  ── docker-compose
   ├── app (FastAPI, port 80 via Nginx)
   ├── relay, ledger-worker, notification-service
   ├── kafka (single broker), redis
   └── postgres ─or─ RDS (see decision 2)
   │
   ├── SSM Parameter Store   (Stripe test key, DB password)
   ├── S3 bucket             (reconciliation reports)
   └── Lambda + EventBridge  (daily reconciliation job, Phase 5 moved to AWS)
CloudWatch Logs             (container logs)
```

## 2. Decisions

| # | Decision | Chosen | Why |
|---|----------|--------|-----|
| 1 | Region | `eu-north-1` (Stockholm) | Where the owner's account is set up; one region keeps latency and cost simple |
| 2 | Database | **RDS PostgreSQL** (db.t3.micro) | Managed backups and patches; matches spec section 11. Postgres-in-container is the fallback if the free tier is not enough |
| 3 | Secrets | **SSM Parameter Store, SecureString** | Encrypted, and the standard tier has no per-secret monthly charge. Secrets never go in git, in `.env` on the server, or in chat |
| 4 | Deploy trigger | **Every merge to `main`** | Owner's choice. The first deploy is run by hand to prove the path |
| 5 | GitHub → AWS access | **OIDC** (short-lived role) | No long-lived AWS keys stored in GitHub |
| 6 | Reconciliation | **Lambda + EventBridge** (daily), reports to S3 | Spec section 11; the local Docker job from Phase 5 stays as the fallback |
| 7 | Public access | Nginx on port 80 (HTTPS later, see open questions) | Spec: Nginx stands in for the ALB in the MVP |

## 3. Cost and free tier

Figures must be checked in the AWS Pricing Calculator before each step. Nothing here is
a quoted price.

| Service | Use | Expected cost | Watch for |
|---------|-----|---------------|-----------|
| EC2 t3.micro | Runs all containers | Free tier hours (verify) | Running 24/7 uses all hours of one instance; a second instance is paid |
| RDS db.t3.micro | Postgres | Free tier hours and storage (verify) | Storage above the free allowance, and Multi-AZ, which is off |
| ECR | Images | Free within the storage limit (verify) | Old images pile up; keep the last few only |
| S3 | Reports | Free within the limit (verify) | Few objects, so negligible |
| Lambda + EventBridge | Daily job | Free within the limit (verify) | One invocation a day |
| CloudWatch Logs | Logs | Limited free (verify) | Verbose logs cost money; keep log level INFO |
| SSM Parameter Store | Secrets | Standard tier free (verify) | Advanced tier is paid; do not use it |
| Data transfer out | Traffic | Some free (verify) | Keep load tests off the public URL |

**Budget:** $5/month, alerts at 80% and 100% (already set, `credo-monthly-5usd`).

### Run only when needed (decided by the owner)

The EC2 server is **not** left running 24/7. Each session it is created, used, and then
**terminated**. Stop vs terminate:

| Action | Compute charge | Disk charge | Data |
|--------|----------------|-------------|------|
| Stop | None while stopped | Yes, small (root volume) | Kept |
| Terminate | None | None (root volume deleted by default) | Deleted |

Default: **terminate**. Setup is automated with a user-data script so a new instance comes up
the same way every time. No Elastic IP is allocated (an unattached one is charged).

**RDS:** a stopped RDS instance restarts by itself after 7 days and still bills storage.
Create it only for a test session and delete it when done (take a snapshot first if the
data matters). Deleting it loses its data, so this is the owner's call each time.

### Image security gate

ECR scan results are checked before a deploy:

- Critical: must be 0.
- High: must be 0 where a fixed version exists. Bugs without a fix are recorded here and
  tracked.
- Current image (`c28ffb7`, digest `sha256:c8bc269f...`): Critical 0, High 4, Medium 2, Low 0.
  All 4 High are in `util-linux` (a local-user bind-mount issue; the container has no shell
  user, so practical risk is low). Next step: check whether Debian has a fixed version.

## 4. Security

- Root user is in use for now. Move to an IAM admin user before the CI role is created.
- The Stripe key is **TEST mode only**. It is entered by the owner in a terminal; it is
  never pasted into chat or committed.
- Security group: port 80 (and 443 later) open to the internet; SSH only from the owner's IP;
  RDS reachable **only** from the EC2 security group.
- The containers run as the non-root user already set in the Dockerfile.

## 5. Deploy steps

1. **Manual first run:** build and push the image, start the stack on EC2, check `/healthz`
   and `/readyz`, and create one test payment (Stripe test mode).
2. **Automatic:** a GitHub Actions job runs on merge to `main`: tests → build → push to ECR →
   SSH to EC2 → `docker compose pull && up -d` → smoke test. If the smoke test fails, the
   job fails and the previous version keeps running.
3. Run database migrations (`migrate` service) before the app starts. Same as local.

## 6. Rollback

- Every image is tagged with the git commit SHA. Rollback = redeploy the previous SHA.
- Database migrations are forward-only in production. A bad migration is fixed with a new
  migration, not by editing the old one.
- The ledger is append-only, so a rollback never rewrites money history.

## 7. Open questions (to decide later)

- **Domain and HTTPS:** optional (spec section 19). Needs a domain and a certificate.
- **Stripe webhooks on a public URL:** Stripe needs a public address to call. Set this up in
  the Stripe test dashboard after the public URL exists.
- **Dedicated IAM user:** when to switch away from root.

## 8. Order of work

1. Plan (this file). ✅
2. ECR repository and first image push. ✅ (push done by the Deploy workflow)
3. IAM roles for EC2 (SSM read) and GitHub OIDC. ✅
3a. Check Debian fix for `util-linux` and rebuild the image. ⏳
4. SSM parameters (Stripe key, DB password) — entered by the owner. ⏳
5. RDS instance (private, no public access).
6. EC2 instance, security groups, Docker, compose stack.
7. Smoke test on the public address.
8. GitHub Actions auto-deploy on merge to `main`.
9. S3 bucket, Lambda, EventBridge for reconciliation.
