# ai-tools-dcxv

One thin DCXV toolkit for AI agent frameworks, over the same GraphQL API as `cli/` (api-my, `POST https://dcxv.com/api/graphql`, `Authorization: Bearer <API key>`). Two packages, one tool set: npm `dcxv-ai-tools` (Vercel AI SDK `tool()` + zod) and PyPI `dcxv-tools` in `python/` (core without deps + LangChain / CrewAI / LlamaIndex adapters as extras). MIT. Nested repo (own git, no remote). Laxy tsk_01MA2HRS5JTMBS54ZNS59ZCH5G. `README.md` (npm) and `python/README.md` (PyPI) are the user docs.

## Layout

- `src/queries.js`: the 11 operations, copied from `cli/src/queries.js` / n8n-nodes-dcxv minus credential fields (`pass`, `ipmi`, `k8sKubeconfig` never selected: a tool result lands in the model's context). The source for both packages.
- `src/client.js`: `makeClient({apiKey, baseUrl, fetch, timeoutMs})` -> `gql(query, vars)`; `DcxvError`. `src/index.js`: `dcxvTools({apiKey, baseUrl, allowWrite, allowBilling, fetch})` -> `{name: tool}`.
- `python/src/dcxv_tools/`: `client.py` (urllib), `queries.py` (copy of `src/queries.js`), `tools.py` (`Param`, `Tool`, `validate`, `get_tools`), `_schema.py` (params -> pydantic model, adapters only), `langchain.py` (`StructuredTool`), `crewai.py` (`BaseTool` subclass `DcxvCrewTool`), `llamaindex.py` (`FunctionTool`).

## Behaviour

- Tools (JS camelCase / Python snake_case): read = listServers, getServer, listOs (no EOL), listClusters (sellable cloud rows of the `calcPrice` JSON string), quoteCloudPrice, getBalance (money fields only), listDnsZones, getDnsZone; `allowWrite === true` adds powerServer, setDnsRecord; `allowBilling === true` adds orderCloudServer. Absent, not refused: a model cannot call what is not in the set. `'true'`, 1 etc. enable nothing. allowBilling does not need allowWrite client-side; the key needs `write` + `billing` server-side (api-my `lib/api-scopes.js`).
- Null field = failure (prod masks resolver / scope errors as null); `errors[]` -> error, `API key scope:` gets a hint; empty 200, non-JSON, HTTP != 2xx, redirect (not followed: the key is in a header), network / truncated body -> error marked `transport` (the request may have landed). Messages never carry the key; Python raises outside the `except` (no `__context__` holding the request).
- baseUrl: `https://<host>` only, or `http://127.0.0.1|localhost|[::1][:port]` (tests).
- Power: START / STOP / SHUTDOWN / RESET; success only with ret STARTED / STOPPED / SHUTTED / RESTARTED (as n8n-nodes-dcxv). No `pass`, `reinstall`, `rm`: never defined.
- DNS: `dnsRecs` / `dnsZones` / `dnsRecMod` answer a JSON scalar (string or object); `{err}` -> error. setDnsRecord: domain = add, id = replace; neither = error before any request. No record / zone removal, no verify (billed).
- Order (as api-my `lib/mcp.js` orderCloud, minus its spend limit): `idem` required (8-64 `[A-Za-z0-9_-]`; api-my dedups by client + key, so a retry with it answers the first order). OS id via `productOS` (unknown / EOL = error, nothing priced) -> `productCalcPrice` (`ok` false, null, price not > 0 = error) -> `userMy`: `rest` < price without `overdraft` or `parent_pays` (reseller funds it) = refused (api-my would create it unpaid and charge it on the next top-up, `lib/order-pay.js`) -> `productOrder` at that price. Transport error (also a body that stalls / breaks after the headers) or null answer = "outcome unknown, check listServers, same idem is safe", and that idem skips the balance check from then on in this tool set instance (the first order may already have taken the balance; productOrder answers it by idem); `err` / no id = refused, "nothing ordered" (for an unanswered idem: "the earlier call may have ordered, check listServers": api-my's rate limit / price checks run before its idem lookup, and its 10-min idem memory dies on restart); `next_pay` unpaid (null, 0, `0000-00-00`; else epoch seconds or a date = paid) = error "created but not paid, do not order again". `inpProdOrder`: ram / hdd are Strings. Optional hostname, sshkey. No price cap.
- Bounds: ids positive Int32; cores 1..96, ram 1..1024, disk 1..65536, ips 1..64, backup 0..30 (api-my calcPrice), TTL 60..86400. JS: zod (the AI SDK validates before execute; a throw in execute reaches the model as a `tool-error`). Python: `validate()` in the core (unknown arg, bool as int, bounds, regex fullmatch -> `DcxvError ... Nothing was sent.`) plus strict pydantic in the adapters (no `'7'` / `True` -> int). LangChain: `DcxvError` -> `ToolException`, `handle_tool_error=True` (the refusal goes back to the model, as in the AI SDK); CrewAI / LlamaIndex raise and their agent loops report it.

## Commands

- JS: `bun install`; `bun test test` (68: tools.test.js with a `Bun.serve` fake api-my + AI SDK `MockLanguageModelV3` end to end; schema-sync.test.js validates every operation and the variables the tools really send against `../api-my/SDL` with api-my's `graphql`, skipped without api-my: a standalone clone proves only the count); `bun run lint`.
- Python: `cd python && uv venv -p 3.12 .venv && uv pip install -p .venv -e '.[langchain,crewai,llamaindex,test]' && .venv/bin/python -m pytest -q` (88; stdlib `http.server` fake; `test_queries_match_js` pins `queries.py` == `src/queries.js`; adapter tests skip when a framework is missing). crewai does not install on Python 3.14 (tiktoken build): use 3.12. Build: `uv build python`.

## Publish (not done: owner's yes first)

1. npm: name `dcxv-ai-tools` (unscoped like `dcxv-cli`; a `@dcxv/` scope needs an npm org). Public repo (e.g. `dcxv-com/ai-tools-dcxv`), GitHub Actions `npm publish --provenance` via OIDC as cli / n8n.
2. PyPI: `dcxv-tools`, trusted publisher from the same repo, `uv build python && uv publish`.
3. Listings: Vercel AI SDK tools registry (PR to `vercel/ai`, steps unverified); LangChain docs integration page (issue / PR to langchain docs; in-tree packages not accepted); LlamaIndex (llamahub package PR, acceptance in 2026 unverified); CrewAI: PyPI only.

## Gotchas

- Copies: `python/src/dcxv_tools/queries.py` = `src/queries.js` (test-enforced); edit the JS, regenerate the Python.
- A new field: add it to `src/queries.js` only if api-my's SDL has it (schema-sync) - an unknown field nulls the whole answer in prod.
- The Python module names `langchain.py` / `crewai.py` sit inside the package; absolute imports reach the real frameworks.

## Open

- Not run against the live API (fake server only); `ai` 5 / 6 and zod 3 peer ranges not tested (tested: ai 7.1, zod 4.6); frameworks tested: langchain-core 1.9, crewai 1.15, llama-index-core 0.14 on Python 3.12.
- orderCloudServer has no spend cap and no human approval (AI SDK `needsApproval`): allowBilling, the balance check and the key's scopes are the limits. The hosted MCP (api-my) has a monthly limit per connection.
- Account text (hostname, client_notes, notice_to_client, TXT rdata) reaches the model verbatim: a prompt-injection path once write / billing tools are on.
- listOs lists every active OS; one without a cloud template is accepted by productOrder and never deploys (same gap in cli / MCP).
- Python: the timeout is per socket operation, no total deadline, no response size cap (JS: AbortSignal total, no size cap). LlamaIndex `acall` runs the blocking urllib call in the loop; `DcxvCrewTool.arun` is not implemented (crews use `_run`).
- idem dedup is per account and permanent (`server.idem` UNIQUE): a reused idem answers the old server as if new (api-my MCP hashes it per key). The unanswered-idem memory is per instance: a retry from a new process meets the balance check.
- An unpaid order is reported, not removed (api-my MCP removes it): a retry of an unanswered idem whose first call never landed skips the balance check and can leave one such order; bank-transfer-agreement accounts get the "balance too low" wording.
- Power on a product that is neither cloud nor dedicated ends as "not confirmed" (api-my answers no ret).
