# dcxv-ai-tools

DCXV hosting tools for AI agents built with the [Vercel AI SDK](https://ai-sdk.dev): list your servers, OS images and cloud clusters, quote a cloud server, read the balance and your DNS zones. Power actions, DNS record changes and cloud orders are available only when you turn them on.

Python (LangChain, CrewAI, LlamaIndex): see [python/README.md](python/README.md) (`pip install dcxv-tools`).

## Install

```sh
npm install dcxv-ai-tools ai zod
```

Create an API key at https://dcxv.com/my/api. Give it only the scopes the agent needs: `read` for the read tools, `write` for power and DNS, `write` + `billing` for orders.

## Use

```js
import { generateText, stepCountIs } from 'ai'
import { dcxvTools } from 'dcxv-ai-tools'

const { text } = await generateText({
  model: 'openai/gpt-5',
  tools: dcxvTools({ apiKey: process.env.DCXV_API_KEY }),
  stopWhen: stepCountIs(5),
  prompt: 'Which of my servers renew this month, and is my balance enough?',
})
```

Options of `dcxvTools()`:

| Option | Default | |
|---|---|---|
| `apiKey` | `process.env.DCXV_API_KEY` | required |
| `allowWrite` | `false` | adds `powerServer`, `setDnsRecord` |
| `allowBilling` | `false` | adds `orderCloudServer` (charges the balance) |
| `baseUrl` | `https://dcxv.com` | https only |

`allowWrite` / `allowBilling` must be exactly `true`. Without them those tools are not in the tool set at all, so a model cannot call them. The key's scopes are checked again by the DCXV API.

## Tools

| Tool | Needs | What it does |
|---|---|---|
| `listServers` | read | servers and products: id, type, hostname, os, IPs, next_pay, price, specs |
| `getServer` | read | one server in full (no passwords) |
| `listOs` | read | OS images for a new cloud server |
| `listClusters` | read | cloud clusters open for orders |
| `quoteCloudPrice` | read | monthly price of a cloud server; no order |
| `getBalance` | read | balance, currency, recommended top-up |
| `listDnsZones` | read | DNS zones and their state |
| `getDnsZone` | read | records of one zone |
| `powerServer` | `allowWrite`, key `write` | start, stop, shutdown, reset; returns once the server confirmed |
| `setDnsRecord` | `allowWrite`, key `write` | add (domain) or replace (id) an A, AAAA, CNAME, MX, TXT, SRV or CAA record |
| `orderCloudServer` | `allowBilling`, key `write` + `billing` | checks price and balance, then orders a cloud server; the first month is charged at once, no undo; needs an idempotency key `idem` |

A failed call throws (the AI SDK hands the message to the model): a refusal by the API, a missing scope, a power command the server did not confirm, a price or balance check that failed (then nothing is ordered), an order whose outcome is unknown (retry with the same `idem`).

Passwords are never returned: get them in the DCXV portal.

## License

MIT
