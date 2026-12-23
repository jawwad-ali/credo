# Deployment: AWS, three tiers

Status (23 December 2026): the three-tier layout ran on AWS, took a test payment through to the
ledger and was destroyed again (section 10). The daily reconciliation ran there the same night
(section 11). The earlier single-server layout ran on 14 and 20 December (section 9).

Kept between sessions (no hourly charge): the VPC, subnets, security groups, ECR repositories
`credo` and `credo-web`, IAM roles, SSM parameters, log groups, the budget alert and the
Terraform state bucket, the reconciliation reports bucket and the alerts topic. Created per
session, then destroyed: NAT gateway and its address, two EC2 servers, RDS, CloudFront, and the
reconciliation function with its schedule and alarms.

Terraform runs as the IAM user `credo-terraform`.

## 1. What gets deployed

```
Visitors and Stripe
   │  HTTPS
   ▼
CloudFront  (the only way in; free *.cloudfront.net address, HSTS)
   │  VPC origin: a private connection, no public address on any server
   ▼
web server  t3.micro   private subnet   nginx + Next.js dashboard
   │  port 80               Stripe's webhook path goes straight on to the app server
   ▼
app server  t3.small   private subnet   nginx, FastAPI, relay, ledger-worker, fee-sync,
   │  port 5432                          notification-service, Kafka, Redis
   ▼
RDS PostgreSQL 16      private subnets with no route out of the VPC

public subnet: NAT gateway only (the way out, to Stripe, ECR, SSM and CloudWatch)
```

| Firewall (security group) | Accepts | From |
|---|---|---|
| `credo-web` | port 80 | CloudFront's addresses |
| `credo-app` | port 80 | the web server |
| `credo-db` | port 5432 | the app server |

GitHub builds two images per commit, one for each tier, and pushes them to ECR with OIDC (no
AWS keys stored in GitHub).

## 2. Decisions

| Decision | Chosen | Why |
|---|---|---|
| Public entry | **CloudFront** | HTTPS without buying a domain |
| Web server placement | **private subnet + CloudFront VPC origin** | No public address to scan or to reach around CloudFront |
| Way out for private servers | **NAT gateway** | Stripe is outside AWS; VPC endpoints would not reach it and cost more |
| Database subnets | **no route out at all** | Nothing there needs one |
| One switch for cost | `run_servers` | Ending a session is one apply, not a list of targets to remember |
| Server sizes | web t3.micro, app t3.small | Kafka, Redis, API and four workers do not fit in 1 GB |
| Database password | managed by RDS in Secrets Manager | Never in code or Terraform state |
| Other secrets | SSM Parameter Store, SecureString | Encrypted, free tier; never in git, state or chat |
| Server login | SSM Session Manager | No SSH port, no key pair |
| GitHub to AWS | OIDC, short-lived role | No long-lived keys in GitHub |

## 3. Cost

On-demand prices in `eu-north-1`, from the AWS Pricing API on 22 December 2026:

| While a session runs | USD per hour |
|---|---:|
| app server (t3.small) | 0.0216 |
| web server (t3.micro) | 0.0108 |
| database (db.t3.micro) | 0.0190 |
| NAT gateway (plus data) | 0.0460 |
| NAT's public address | 0.0050 |
| **Total** | **0.1024** |

A three-hour session is about $0.31. **Forgotten, the same setup is about $75 a month**,
against a $5 budget (`credo-monthly-5usd`, alerts at 80% and 100%). CloudFront's and ECR's
free allowances cover this traffic. Always end a session (section 8) and check that nothing
is left.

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

- Stripe is **TEST mode only**. Both servers refuse a live key.
- No server and no database has a public address. No SSH.
- Each server has its own role and reads only its own SSM parameters. AWS's
  `AmazonSSMManagedInstanceCore` policy (needed for Session Manager) allows reading every
  parameter, so each role also carries an explicit **deny** for all the others.
- The dashboard server holds the API key, but no database password and no Stripe secret key.
- IMDSv2 with a hop limit of 1: containers cannot borrow the server's role.
- The dashboard needs a password (see `frontend/DESIGN.md`). The API serves no `/docs` in
  production, and from the internet only its webhook path is reachable.
- **Where secrets end up:** `credo-deploy` writes `/opt/credo/.env`, readable by root only,
  and the containers get them as environment variables.

### Known gaps (accepted for the MVP, fix before real use)

- **Plain HTTP inside the VPC**, CloudFront to web and web to app. HTTPS ends at CloudFront.
- **The default CloudFront certificate** allows old TLS versions; a custom domain would let us
  require TLS 1.2.
- **RDS TLS without certificate check.** `ssl=require` encrypts but does not verify.
- **The app uses the RDS master user.** Fix: a least-privilege database user.
- **No WAF or edge rate limit.** The sign-in lock is per server process.
- **One availability zone** for the servers and the NAT gateway.
- **Kafka data lives in its container.** Production would use MSK.

## 5. Secrets: one-time setup (owner)

| SSM parameter | Read by | How it is set |
|---|---|---|
| `/credo/stripe_secret_key` | app | owner, hidden prompt (below) |
| `/credo/stripe_webhook_secret` | app | the webhook's signing secret |
| `/credo/api_key_hash` | app | SHA-256 of the API key |
| `/credo/web/api_key` | web | the API key itself |
| `/credo/web/dashboard_password_hash`, `/credo/web/session_password` | web | from `set-password` |
| `/credo/web/stripe_publishable_key` | web | `pk_test_...` |

The Stripe webhook endpoint must send `payment_intent.succeeded`,
`payment_intent.payment_failed`, `refund.created`, `refund.updated`, `refund.failed` and
`charge.refund.updated`. Refunds were added after the last AWS run and have not been run on
AWS; migration `0011` applies at the next deploy.

The owner types the dashboard password into a hidden prompt, which stores only its hash:

```powershell
cd frontend
node scripts/set-password.ts --file $HOME\.credo\web-prod.env
```

The Stripe key, also at a hidden prompt:

```powershell
$s = Read-Host "Stripe test secret key (sk_test_...)" -AsSecureString
$v = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
aws ssm put-parameter --profile credo-terraform --region eu-north-1 `
  --name /credo/stripe_secret_key --type SecureString --value $v --overwrite
Remove-Variable s, v
```

The API key is random, kept outside the repository, and rotated by writing a new one to both
`/credo/api_key_hash` and `/credo/web/api_key`.

**Stripe CLI runs in Docker** (`stripe/stripe-cli`), because Windows Application Control blocks
`stripe.exe` on the owner's machine.

## 6. Deploy steps

1. **Free part** (once): `terraform apply -var run_servers=false`. It creates the network,
   roles and image repositories the pipeline needs.
2. **Images:** merge to `main`. The pipeline tests both halves and pushes two images.
3. **Session start:** `terraform apply -var run_servers=true -var image_tag=<sha>`. Each server
   installs Docker on first boot and runs `credo-deploy <sha>`. CloudFront takes some minutes
   more; its address is the output `site_url`.
4. **Smoke test:** open `site_url`, sign in, make a test payment.
5. **Session end** (section 8).

`credo-deploy` is the same script on both servers: ECR login, pull, read secrets, write `.env`,
migrate (app only), replace the containers, wait for the server to answer (`/healthz` and
`/readyz`, or `/login`), check every service stays up, and go back to the last good version if
not.

### Auto-deploy

GitHub runs one SSM document, `credo-deploy`, which accepts only a 40-character commit SHA. It
deploys the app server first, then the web server; if the first fails the second is left alone.
The GitHub role may send **only that document**, and **only to the instances named
`credo-app` and `credo-web`**: not shell commands, not a session, not the secrets. `.github/scripts/deploy-to-server.sh` waits for the result, prints the
server's output, and turns the job red if the deploy failed. An older run that finishes late
is skipped if `main` has newer code, so it cannot put old code back.

After the servers, `.github/scripts/deploy-reconciliation.sh` moves the reconciliation function to
the same image; while no function exists it does nothing. The GitHub role may update **only that
function**.

**What starts a deploy.** Every change, except to files that cannot change the running system:
docs, `tests/`, `perf/`, `infra/`, local Compose files and the like (the dashboard in `frontend/`
does deploy) (the `paths-ignore` list in
`deploy.yml`). Those run CI only. The list says what to skip, so a new folder deploys by
default: forgetting an entry costs a needless deploy, never code left behind. A comment edit
inside a code file does deploy: the filter sees a changed file, not what changed. A test fails
if anything either Dockerfile copies is on the skip list.

The permissions and the document come from the free part of Terraform (section 6, step 1).

| What goes wrong | What `credo-deploy` does | API downtime* |
|---|---|---|
| Image or secrets cannot be read | Stops; nothing changed | none |
| A migration fails | Stops; the old version keeps serving | none |
| The API or a worker does not stay up | Starts the last good version again | 10–30 s |
| The old version will not start either | Says so; the server needs a look | until fixed |
| Nothing (a normal deploy) | Replaces the containers | about 5 s |

\* Measured on a laptop stand-in (Docker inside Docker, fake AWS CLI, real images, Compose
v5.8.1). On the real t3.small a normal deploy was measured at 10 s and a rollback at 20 s
(section 9). It is not zero-downtime: there is one server and one container per service.

**Limits.** A worker that crashes only after its first 20 seconds, or hangs, is not noticed.
A deploy changes the image only: changes to the Compose files, Nginx settings or server scripts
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
# The newest image both repositories have (a docs commit builds no image).
$tag = aws ecr describe-images --repository-name credo-web --output text `
  --query "sort_by(imageDetails[?imageTags], &imagePushedAt)[-1].imageTags[0]"

terraform plan -var run_servers=true -var "image_tag=$tag" -out tfplan   # read it
terraform apply tfplan                                                    # billing starts

terraform apply -var run_servers=false                                    # billing stops

# Nothing should be left:
aws ec2 describe-instances --filters Name=instance-state-name,Values=pending,running --query "length(Reservations)"
aws rds describe-db-instances --query "length(DBInstances)"
aws ec2 describe-nat-gateways --filter Name=state,Values=pending,available --query "length(NatGateways)"
aws ec2 describe-addresses --query "length(Addresses)"
```

Server logs: CloudWatch, log groups `/credo/app` and `/credo/web`. Shell on a server: EC2,
Connect, Session Manager.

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

## 10. First run of the three-tier layout (23 December 2026)

Image `71bf2da`, built and pushed by the Deploy workflow. Web t3.micro, app t3.small,
db.t3.micro in eu-north-1.

| Step | Result |
|------|--------|
| `terraform apply -var run_servers=true` | 8 added in 13 min 41 s (RDS 7m45s, VPC origin 9m6s, distribution 2m59s) |
| First boot of both servers | Each ended `up and ready` without a manual step; 2 containers on web, 8 on app |
| Memory after boot | web 327 of 913 MB used; app 967 of 1909 MB |
| Stripe webhook | A real test-mode endpoint pointing at the CloudFront address; secret put in SSM, app server redeployed with `credo-deploy` (64 s) |
| Sign-in and a $78.89 test payment in the browser | All four steps done: accepted, webhook received, ledger posted, Stripe fee booked |
| Webhook path | 200 in the logs of web Nginx, app Nginx and the API |
| `terraform apply -var run_servers=false` | 8 destroyed in 12 min. No instance, database, snapshot, NAT gateway, Elastic IP, volume, distribution, VPC origin or RDS secret left |
| Time running, cost | About 80 minutes; about $0.14 at list prices (not yet checked against the bill) |
| Stripe | The test webhook was deleted and the previous signing secret put back in SSM |

The ledger for that payment:

| Account | Change (cents, debit positive) |
|---|---:|
| Cash | +7889 |
| Merchant | −7552 |
| Platform fee | −337 |
| Stripe processing fees | +259 |
| Cash (Stripe's fee) | −259 |

The changes sum to 0. The platform keeps $0.78 of its $3.37 fee.

**From the public internet:**

| Request | Answer |
|---|---|
| `http://` | 301 to HTTPS |
| `/login` | 200, with HSTS, `X-Frame-Options: DENY`, `nosniff` |
| `/`, `/payments`, `/docs`, `/redoc`, `/openapi.json`, `/healthz`, `/readyz`, `/metrics` | 307 to the sign-in page |
| `/api/v1/payments`, `/api/v1/accounts` without a session | 401 |
| Webhook with a bad signature | 400 |

**In AWS:** neither server had a public address; RDS was `PubliclyAccessible: false` and
encrypted; the only inbound rules were CloudFront → web:80, web → app:80 and app → db:5432;
the database subnets' route table had no route out of the VPC.

Screenshots: `docs/screenshots/13` to `18`. The RDS setting has no screenshot (the new console
page does not show it); it was read from the API.

**Not checked in this run:** an automatic deploy from a push while these servers were up, a
rollback on the web server, load, and downtime during the redeploy.

## 11. Daily reconciliation on AWS (23 December 2026)

```
EventBridge Scheduler ──► Lambda (the API's own image, inside the VPC)
   once a day                │  reads the ledger from RDS and the payments from Stripe
                             ├─► reconciliation_breaks in the database
                             └─► one JSON report per day in S3
CloudWatch alarms ──► SNS ──► email
```

Each run checks the three days before it was due, so a missed run or a late settlement is picked
up by the next one. The function reads the database password and the Stripe test key on every
run and refuses a live key. The S3 bucket is private, encrypted and versioned.

**What was seen:**

- EventBridge started the function itself; it was not started by hand.
- One report per day landed in S3.
- The reports listed differences. That was expected: the database was new, while the Stripe test
  account still held older payments.
- The "no run in 24 hours" alarm emailed as soon as it was created, because the job had not run
  yet, and went back to OK after the first run.

The other two alarms (a run failed, a run took over 10 minutes) were created but not triggered.

Screenshots: `docs/screenshots/19` to `24`.

## 12. Not built

- Comparing refunds with Stripe in the daily check. Refunds have run only on the local stack.
- A Debian fix for `util-linux` is still to be checked.
