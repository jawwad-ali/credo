# Credo operator dashboard

The design is decided in [DESIGN.md](DESIGN.md).

```bash
cp .env.example .env.local   # set the API's address and key
npm ci
npm run dev                  # http://localhost:3000
```

The key is read only by the Next.js server, never by the browser. The dashboard has no
login yet, so run it on your own machine only.

Checks CI runs: `npm run lint`, `npm test` and `npm run build`.
