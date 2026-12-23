# Credo operator dashboard

The design is decided in [DESIGN.md](DESIGN.md).

```bash
cp .env.example .env.local   # set the API's address and key
npm ci
npm run set-password         # asks for a dashboard password twice (nothing is shown)
npm run dev                  # http://localhost:3000
```

The key is read only by the Next.js server, never by the browser. Every page is behind a
password: `npm run set-password` needs 16 characters or more and writes its hash and a fresh
session secret into `.env.local`. Without them nobody can sign in. Run it again to change the
password; that also signs everyone out. How sign-in works, and what it does not do, is in
[DESIGN.md](DESIGN.md#sign-in).

Checks CI runs: `npm run lint`, `npm test` and `npm run build`.

## Making a test payment

The "New test" screen takes a real Stripe test-mode card payment, so the whole stack has to be
running, plus the Stripe CLI to deliver webhooks to it. From the repository root, with your test
secret key in `.env` (`STRIPE_SECRET_KEY`):

```bash
export STRIPE_API_KEY=sk_test_...   # the same test key
docker run --rm -e STRIPE_API_KEY stripe/stripe-cli listen --print-secret   # put it in .env as STRIPE_WEBHOOK_SECRET
docker compose up -d app relay ledger-worker fee-sync
docker run --rm -e STRIPE_API_KEY stripe/stripe-cli listen \
  --forward-to http://host.docker.internal:8000/api/v1/webhooks/stripe \
  --events payment_intent.succeeded,payment_intent.payment_failed,refund.created,refund.updated,refund.failed,charge.refund.updated
```

The dashboard also needs `STRIPE_PUBLISHABLE_KEY` (`pk_test_...`) in `.env.local`.
`npm run dev` and `npm start` listen on 127.0.0.1 only, so only this machine can open them.
