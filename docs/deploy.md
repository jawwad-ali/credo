# Deploy plan: AWS (Phase 7)

Status: **in progress**. Built and kept: $5/month budget alert, ECR repository `credo` (with
lifecycle policy), IAM roles `credo-github-deploy` and `credo-ec2-app`, GitHub OIDC provider,
Terraform state bucket, the Deploy workflow (image push to ECR on every merge to `main`), and
the `/credo/app` log group. Created per session, then destroyed: the EC2 server and RDS.
Auto-deploy to the server works, proven on AWS on 20 December (sections 6 and 9). Not built
yet: S3 reports bucket, Lambda.

Access: Terraform runs as the IAM user `credo-terraform` (AWS does not let the root user assume
roles). The console and the AWS MCP server still use the root login for now.

## 1. What gets deployed

```
GitHub (merge to main)
   │  GitHub Actions: tests → build image → push (OIDC, no stored AWS keys)
   ▼
ECR  (private image registry, eu-north-1)
   │  the server pulls the image by commit SHA
   ▼
EC2 t3.small  (Amazon Linux 2023, default VPC)  ── Docker Compose (infra/main/server/)
   ├── nginx            port 80, the only public port
   ├── app              FastAPI on :8000 (internal)
   ├── relay, ledger-worker, notification-service
   ├── kafka (single broker, heap capped), redis
   └── migrate          one-shot: alembic upgrade head
   │
   ├── RDS PostgreSQL 16  private; reachable only from the app's security group
   ├── SSM Parameter Store   /credo/stripe_secret_key, /credo/stripe_webhook_secret,
   │                         /credo/api_key_hash   (set by the owner, see section 5)
   ├── Secrets Manager       RDS password, created and managed by RDS
   └── CloudWatch Logs       /credo/app, one stream per container, kept 7 days

Later: S3 bucket (reconciliation reports), Lambda + EventBridge (daily reconciliation).
```

## 2. Decisions

| # | Decision | Chosen | Why |
|---|----------|--------|-----|
| 1 | Region | `eu-north-1` (Stockholm) | Where the owner's account is set up; one region keeps latency and cost simple |
| 2 | Server size | **t3.small** (2 GB) | The stack (Kafka, Redis, API, 3 workers, nginx) does not fit in t3.micro's 1 GB |
| 3 | Database | **RDS PostgreSQL** (db.t3.micro) | Managed backups and patches; matches spec section 11 |
| 4 | App secrets | **SSM Parameter Store, SecureString** | Encrypted; standard tier has no monthly charge; never in git, Terraform state or chat |
| 5 | DB password | **Managed by RDS in Secrets Manager** | AWS generates it; it never appears in code or Terraform state |
| 6 | Deploy trigger | **Every merge to `main`** | Owner's choice. The first deploys are run by hand to prove the path |
| 7 | GitHub → AWS access | **OIDC** (short-lived role) | No long-lived AWS keys stored in GitHub |
| 8 | Server login | **SSM Session Manager**, no SSH | No port 22, no key pair to lose; access is controlled by IAM and logged |
| 9 | Reconciliation | **Lambda + EventBridge** (daily), reports to S3 | Spec section 11; the local Docker job from Phase 5 stays as the fallback |
| 10 | Public access | Nginx on port 80 (HTTPS later, see open questions) | Spec: Nginx stands in for the ALB in the MVP |

## 3. Cost and free tier

The account is on the credit-based free plan ($120 credits at the time of writing, free
period ends 8 June 2027). Check the Billing → Free Tier page before each session.

| Service | Use | Watch for |
|---------|-----|-----------|
| EC2 t3.small | Runs all containers | Billed per hour while running; destroy after the session |
| RDS db.t3.micro | Postgres | Billed per hour and per GB; destroy after the session |
| Secrets Manager | RDS password | Small per-secret monthly charge while the DB exists; deleted with the DB |
| ECR | Images | Lifecycle policy keeps the last 10 tagged images |
| CloudWatch Logs | Container logs | Retention 7 days; log level INFO |
| SSM Parameter Store | App secrets | Standard tier is free; do not use the advanced tier |
| Data transfer out | Traffic | Keep load tests off the public URL |

**Budget:** $5/month, alerts at 80% and 100% (`credo-monthly-5usd`).

### Run only when needed (decided by the owner)

The EC2 server and RDS are **not** left running. Each session they are created, used, and
then destroyed:

| Action | Compute charge | Disk charge | Data |
|--------|----------------|-------------|------|
| Stop | None while stopped | Yes, small (root volume) | Kept |
| Terminate | None | None (root volume deleted by default) | Deleted |

A terminated instance stays visible in the EC2 console for about an hour; it is not billed.
No Elastic IP is allocated (an unattached one is charged).

**RDS:** a stopped RDS instance restarts by itself after 7 days and still bills storage, so
it is deleted instead. `skip_final_snapshot = true` while it holds only test data; set it
back to `false` before it holds anything that matters.

### Image security gate

ECR scan results are checked before a deploy:

- Critical: must be 0.
- High: must be 0 where a fixed version exists. Bugs without a fix are recorded here.
- Image `c28ffb7` (digest `sha256:c8bc269f...`): Critical 0, High 4, Medium 2, Low 0. All 4
  High are in `util-linux` (a local-user bind-mount issue; the container has no shell user,
  so practical risk is low). Next step: check whether Debian has a fixed version.
- 20 December: image `d5d3811` had 2 Critical findings in Perl's `Module::Load`, with no Debian
  fix. The module was not even in the image, and nothing runs Perl, so `perl-base` was removed
  instead of relaxing the gate. Image `cfb58c0`: Critical 0, High 4 (`util-linux`, no fix
  offered by Debian), Medium 2.

## 4. Security

- The Stripe key is **TEST mode only**. The owner enters it at a hidden prompt (section 5).
  `render_env.py` refuses to deploy if the key does not start with `sk_test_`.
- Security groups: port 80 open to the internet, nothing else. No SSH. RDS accepts port 5432
  **only** from the app server's security group and has no public address.
- The EC2 role can read only `/credo/*` parameters, `rds!db-*` secrets, pull from the `credo`
  repository, and write to `/credo/*` log groups. IMDSv2 is required.
- **Where secrets end up on the server:** `credo-deploy` reads them at deploy time and writes
  `/opt/credo/.env`, readable by root only. The containers get them as environment
  variables. Anyone with root on the server can read them; that is true of any env-var setup.
  The server is short-lived and has no SSH.
- The containers run as the non-root user set in the Dockerfile.

### Known gaps (accepted for the MVP, fix before real use)

- **HTTP only.** Traffic, including the API key, is not encrypted until HTTPS is added.
- **RDS TLS without certificate check.** `ssl=require` encrypts the connection but does not
  verify the server's certificate. Fix: ship the RDS CA bundle and verify it.
- **The app uses the RDS master user.** Fix: a separate least-privilege database user.
- **Default VPC.** Its subnets have a route to the internet, and RDS sits in them. It is still
  unreachable from outside: no public address, and its security group accepts only the app
  server. Fix: our own VPC with private subnets for RDS (kept out for now because private
  subnets need a NAT gateway or VPC endpoints, which have a fixed monthly cost).
- **Kafka data lives in its container.** A restart keeps it; re-creating the container loses
  events that were relayed but not yet consumed. Production would use MSK.

## 5. Secrets: one-time setup (owner)

Run in PowerShell. Values are typed at a hidden prompt, so they do not appear on screen or
in the shell history.

```powershell
# Stripe TEST secret key, from the Stripe dashboard in test mode.
$s = Read-Host "Stripe test secret key (sk_test_...)" -AsSecureString
$v = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
aws ssm put-parameter --profile credo-terraform --region eu-north-1 `
  --name /credo/stripe_secret_key --type SecureString --value $v --overwrite
Remove-Variable s, v
```

API key: generate a random key, keep it on your machine, and store **only its SHA-256 hash**
in `/credo/api_key_hash`. The raw key is what you send as `Authorization: Bearer <key>`.

`/credo/stripe_webhook_secret` (`whsec_...`) comes from `stripe listen --print-secret`. Until
it is set, deploys work and webhooks are rejected. After setting it, run `credo-deploy` again
on the server so the app reads it.

**Stripe CLI runs in Docker** (`stripe/stripe-cli`), because Windows Application Control blocks
`stripe.exe` on the owner's machine. The test key goes in through the `STRIPE_API_KEY`
environment variable, read from SSM, so no `stripe login` is needed:

```powershell
$env:STRIPE_API_KEY = aws ssm get-parameter --name /credo/stripe_secret_key --with-decryption --query Parameter.Value --output text
docker run -d --name credo-stripe-listen -e STRIPE_API_KEY stripe/stripe-cli:latest listen `
  --events payment_intent.succeeded,payment_intent.payment_failed `
  --forward-to http://<server-ip>/api/v1/webhooks/stripe
```

`--events` is required by current CLI versions. Remove the container before the server is
destroyed, so events never go to an IP that AWS has given to someone else.

## 6. Deploy steps

1. **Session start:** `terraform apply` creates RDS, then the server. The server's first boot
   installs Docker and Compose, writes the stack files, and runs `credo-deploy <tag>`.
2. **`credo-deploy <tag>`** (on the server): ECR login → pull the image → read secrets → write
   `.env` → `migrate` (alembic, while the old version still serves) → replace the containers →
   wait for `/healthz` and `/readyz` through nginx → check every service stays up.
3. **Smoke test** from outside: `/healthz`, `/readyz`, then one payment with the API key.
4. **Automatic:** on merge to `main`, the Deploy workflow runs the tests, pushes the image,
   then tells a running server to `credo-deploy` that commit (details below). With no server
   running, the job just says so and succeeds.
5. **Session end:** destroy the server and RDS (see the targets in section 8).

### Auto-deploy

GitHub runs one SSM document, `credo-deploy`, which accepts only a 40-character commit SHA.
The GitHub role may send **only that document**, and **only to the instance tagged
`Name=credo-app`**: not shell commands, not a session, not the secrets (checked with the IAM
policy simulator). `.github/scripts/deploy-to-server.sh` waits for the result, prints the
server's output, and turns the job red if the deploy failed. An older run that finishes late
is skipped if `main` has newer code, so it cannot put old code back.

**What starts a deploy.** Every change, except to files that cannot change the running system:
docs, `tests/`, `perf/`, `infra/`, local Compose files and the like (the `paths-ignore` list in
`deploy.yml`). Those run CI only. The list says what to skip, so a new folder deploys by
default: forgetting an entry costs a needless deploy, never code left behind. A comment edit
inside a code file does deploy: the filter sees a changed file, not what changed. A test fails
if anything the Dockerfile copies is on the skip list.

One-time setup, free (run before the first merge that should deploy):

```powershell
cd infra/main
terraform apply -target aws_ssm_document.deploy `
  -target aws_iam_role_policy.github_deploy_to_server -target aws_iam_role.github_deploy
```

Without it, the deploy job fails with `AccessDenied`, even when no server is running.

| What goes wrong | What `credo-deploy` does | API downtime* |
|---|---|---|
| Image or secrets cannot be read | Stops; nothing changed | none |
| A migration fails | Stops; the old version keeps serving | none |
| The API or a worker does not stay up | Starts the last good version again | 10–30 s |
| The old version will not start either | Says so; the server needs a look | until fixed |
| Nothing (a normal deploy) | Replaces the containers | about 5 s |

\* Measured on a laptop stand-in (Docker inside Docker, fake AWS CLI, real images, Compose
v5.8.1). On the real t3.small a normal deploy was measured at 10 s and a rollback at 20 s
(section 9). It is not zero-downtime: there is one server and one app container.

**Limits.** A worker that crashes only after its first 20 seconds, or hangs, is not noticed.
A deploy changes the image only: changes to `compose.yml`, `nginx.conf` or the server scripts
reach a server when it is next created.

## 7. Rollback

- Every image is tagged with the git commit SHA. A deploy that fails goes back by itself to
  the last version that passed (recorded in `/opt/credo/last-good-tag`).
- Rollback by hand (on the server): `credo-deploy <previous-sha> --no-migrate`. The flag is
  needed when a migration was added since: an older image does not know the newer revision.
- Migrations are forward-only and **must only add** (new tables, new columns with defaults),
  because the previous code keeps running on the new schema. Remove or rename in a later
  release, once nothing uses the old shape. Never delete an applied migration from the repo.
- The ledger is append-only, so a rollback never rewrites money history.

## 8. Commands

```powershell
$env:AWS_PROFILE = "credo-terraform"
cd infra/main
# Boot with the newest image. (Not the newest commit: a docs commit builds no image.)
$tag = aws ecr describe-images --repository-name credo --output text `
  --query "sort_by(imageDetails[?imageTags], &imagePushedAt)[-1].imageTags[0]"
terraform plan -var "image_tag=$tag" -out tfplan   # review: RDS, server, security groups
terraform apply tfplan          # session start

# Session end: only the per-session resources.
terraform destroy -target aws_instance.app -target aws_db_instance.credo `
  -target aws_db_subnet_group.credo -target aws_security_group.db -target aws_security_group.app
```

Server logs: CloudWatch → Log groups → `/credo/app`. Shell on the server: EC2 → the instance →
Connect → Session Manager.

## 9. First end-to-end run on AWS (14 December 2026)

Image `1b260a3`, t3.small + db.t3.micro in eu-north-1.

| Step | Result |
|------|--------|
| `terraform apply` | 6 added, 1 changed; RDS took 7m45s, EC2 16s |
| Boot to `/readyz` ready | 107 s after the instance was created |
| `POST /api/v1/payments` ($15.00) | 201 in 0.86 s; PaymentIntent created in Stripe |
| Same request without the API key | 401 |
| Confirm with `pm_card_visa` | Stripe: succeeded |
| Webhook via `stripe listen` | 200; payment status → `succeeded` |
| Ledger (via outbox → Kafka → ledger-worker) | Cash +1500, merchant −1457, fees −43; sums to 0 |
| Targeted destroy | 5 destroyed; no instance, DB, RDS secret, volume or Elastic IP left |

The first `stripe listen` exited (missing `--events`), so the webhook for this payment was
delivered with `stripe events resend`. Screenshots: `docs/screenshots/04` to `10`.

Found during the run, not fixed yet:

- **Stripe's processing fee was not in the ledger** (fixed 20 December, seen working on AWS).
  Stripe charged $0.74 (2.9% + 30¢) and pays out $14.26, while the ledger showed $15.00 cash.
  The `fee-sync` worker now books the fee from the charge's balance transaction. That showed
  the platform fee of the time (2.9%, $0.43) lost money on every payment; it is now
  3.9% + 30¢. The table above is what the run recorded, at the old rate. See the README.
- **Kafka errors at startup.** notification-service logged `ERROR` lines about topic
  `payments.events` in its first second, then joined its group normally. Likely it started
  before the topic existed. To check.
- **Flaky CI test.** `test_caught_up_replica_serves_the_report` failed once on CI and passed on
  rerun. The log does not say why the replica was "not usable"; add the reason to the log.

### Second run: the Stripe fee on AWS (20 December 2026)

Image `cfb58c0`. One $15.00 test payment, webhook forwarded by `stripe listen`:

| Account | Change (cents, debit positive) |
|---|---:|
| Cash | +1426 |
| Stripe processing fees | +74 |
| Merchant | −1412 |
| Platform fee | −88 |

The changes sum to 0, and cash equals what Stripe pays out.

### Auto-deploy on the real server (same session)

| Test | Result | API downtime |
|---|---|---|
| Push to `main` | Deploy job updated the server to the new commit (93 s job) | 10.2 s |
| A deliberately crashing image | Command `Failed`; the previous version started again | 20.3 s |
| Tag `latest`, `$(id)`, a SHA plus `;id` | Rejected by the SSM document (`InvalidParameters`) | none |

Downtime was measured on the server, probing `/healthz` through nginx about every 0.2 s. The
crashing image was pushed to ECR under a made-up tag (not through `main`) and then deleted.
Screenshots: `docs/screenshots/11` (the deploy run) and `12` (the SSM command history).

## 10. Open questions (to decide later)

- **Domain and HTTPS:** optional (spec section 19). Needs a domain and a certificate.
- **Stripe webhooks on a public URL:** HTTP is enough for `stripe listen` forwarding; the
  Stripe dashboard may require HTTPS (to be checked).
- **Unused IAM role `credo-terraform`:** created before we learned root cannot assume roles.
  Delete it, or keep it for the IAM user to assume later.

## 11. Order of work

1. Plan (this file). ✅
2. ECR repository and first image push. ✅
3. IAM roles for EC2 and GitHub OIDC. ✅
4. Terraform: state bucket, existing resources imported. ✅
5. EC2 and RDS in Terraform, created and destroyed once. ✅
6. Production stack: compose, nginx, `credo-deploy`, boot script. ✅
7. SSM parameters: Stripe test key, API key hash, webhook secret. ✅
8. Session: apply → smoke test → one test payment → screenshots → destroy. ✅ (section 9)
9. Auto-deploy on merge to `main` (SSM Run Command), with rollback. ✅ (section 9)
10. S3 bucket, Lambda, EventBridge for reconciliation. ⏳
11. Check Debian fix for `util-linux` and rebuild the image. ⏳
