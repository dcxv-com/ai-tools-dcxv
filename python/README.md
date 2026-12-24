# dcxv-tools

DCXV hosting tools for AI agents in Python: list your servers, OS images and cloud clusters, quote a cloud server, read the balance and your DNS zones. Power actions, DNS record changes and cloud orders are available only when you turn them on. Adapters for LangChain, CrewAI and LlamaIndex; the core has no dependencies.

## Install

```sh
pip install "dcxv-tools[langchain]"    # or [crewai], [llamaindex]
```

Create an API key at https://dcxv.com/my/api. Give it only the scopes the agent needs: `read` for the read tools, `write` for power and DNS, `write` + `billing` for orders.

## Use

```python
# LangChain
from dcxv_tools.langchain import get_tools
tools = get_tools(api_key='...')                   # read tools only

# CrewAI
from dcxv_tools.crewai import get_tools
tools = get_tools(api_key='...', allow_write=True)

# LlamaIndex
from dcxv_tools.llamaindex import get_tools
tools = get_tools(api_key='...')

# no framework
from dcxv_tools import get_tools
t = {x.name: x for x in get_tools()}               # key from DCXV_API_KEY
print(t['get_balance']())
```

Options of every `get_tools()`: `api_key` (default env `DCXV_API_KEY`), `allow_write` (adds `power_server`, `set_dns_record`), `allow_billing` (adds `order_cloud_server`, charges the balance), `base_url` (`https://dcxv.com`, https only), `timeout` (30 s). `allow_write` / `allow_billing` must be exactly `True`; without them those tools are not in the list at all. The key's scopes are checked again by the DCXV API.

## Tools

| Tool | Needs | What it does |
|---|---|---|
| `list_servers` | read | servers and products: id, type, hostname, os, IPs, next_pay, price, specs |
| `get_server` | read | one server in full (no passwords) |
| `list_os` | read | OS images for a new cloud server |
| `list_clusters` | read | cloud clusters open for orders |
| `quote_cloud_price` | read | monthly price of a cloud server; no order |
| `get_balance` | read | balance, currency, recommended top-up |
| `list_dns_zones` | read | DNS zones and their state |
| `get_dns_zone` | read | records of one zone |
| `power_server` | `allow_write`, key `write` | start, stop, shutdown, reset; returns once the server confirmed |
| `set_dns_record` | `allow_write`, key `write` | add (domain) or replace (id) an A, AAAA, CNAME, MX, TXT, SRV or CAA record |
| `order_cloud_server` | `allow_billing`, key `write` + `billing` | checks price and balance, then orders a cloud server; the first month is charged at once, no undo; needs an idempotency key `idem` |

A failed call raises `dcxv_tools.DcxvError`: a refusal by the API, a missing scope, invalid arguments (nothing is sent), a power command the server did not confirm, a price or balance check that failed (then nothing is ordered), an order whose outcome is unknown (retry with the same `idem`).

Passwords are never returned: get them in the DCXV portal.

## License

MIT
