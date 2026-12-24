"""Framework-neutral DCXV tools: reads always; power and DNS writes only with allow_write=True, a cloud
order only with allow_billing=True (absent otherwise, not just refused). The API key's own scopes
(read / write / billing) still gate every call server-side. Same behaviour as ../src/index.js."""
import json
import re
from dataclasses import dataclass
from dataclasses import field as dc_field

from . import queries as Q
from .client import DcxvClient, DcxvError

_REJECTED = 'the DCXV API returned no result: not found, not permitted (API key scope) or invalid'
_HOST = r'^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$'
_MISSING = object()


@dataclass
class Param:
    name: str
    type: type  # int or str
    description: str
    required: bool = True
    default: object = None
    min: int = None
    max: int = None
    pattern: str = None
    max_len: int = None
    choices: tuple = None


@dataclass
class Tool:
    name: str
    description: str
    params: list
    fn: object = dc_field(repr=False)

    def __call__(self, **kwargs):
        return self.fn(**validate(self, kwargs))


def _bad(tool, p, why):
    return DcxvError(f'{tool.name}: invalid {p.name} ({why}). Nothing was sent.')


def validate(tool, args):
    """The tool's declared params enforced before any request (each framework validates differently)."""
    known = {p.name: p for p in tool.params}
    extra = set(args) - set(known)
    if extra:
        raise DcxvError(f'{tool.name}: unknown argument(s) {", ".join(sorted(extra))}. Nothing was sent.')
    out = {}
    for p in tool.params:
        v = args.get(p.name, _MISSING)
        if v is _MISSING or v is None:
            if p.required:
                raise DcxvError(f'{tool.name}: missing argument {p.name}. Nothing was sent.')
            out[p.name] = p.default
            continue
        if p.type is int:
            if isinstance(v, bool) or not isinstance(v, int):
                raise _bad(tool, p, 'must be a whole number')
            if (p.min is not None and v < p.min) or (p.max is not None and v > p.max):
                raise _bad(tool, p, f'must be {p.min}..{p.max}')
        else:
            if not isinstance(v, str):
                raise _bad(tool, p, 'must be a string')
            if p.max_len is not None and len(v) > p.max_len:
                raise _bad(tool, p, f'longer than {p.max_len}')
            if p.choices and v not in p.choices:
                raise _bad(tool, p, f'one of {", ".join(p.choices)}')
            if p.pattern and not re.fullmatch(p.pattern, v):
                raise _bad(tool, p, 'wrong format')
        out[p.name] = v
    return out


# prod masks resolver errors (auth, scope, not yours, locked) as a null field: never success
def _field(data, name):
    v = data.get(name)
    if v is None:
        raise DcxvError(f'{name}: {_REJECTED}')
    return v


# DNS answers are a JSON scalar: the data or {err}
def _dns(data, name):
    v = _field(data, name)
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise DcxvError(f'{name}: unreadable answer') from None
    if not isinstance(v, dict) or not v:
        raise DcxvError(f'{name}: {_REJECTED}')
    if v.get('err'):
        raise DcxvError(f'{name}: {v["err"]}')
    return v


def _os_list(c):
    return [o for o in (_field(c.request(Q.Q_PRODUCT_OS), 'productOS') or []) if o and not re.search('EOL', str(o.get('name')), re.IGNORECASE)]


def _os_by_id(c, oid):
    for o in _os_list(c):
        if str(o.get('id')) == str(oid):
            return o
    raise DcxvError(f'Unknown OS id {oid}: see list_os')


def _clusters(c):
    raw = _field(c.request(Q.Q_CALC_PRICE_TABLE), 'calcPrice')
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise DcxvError('calcPrice: unreadable answer') from None
    if not isinstance(raw, list):
        raise DcxvError(f'calcPrice: {_REJECTED}')
    return [{'id': int(r['vid']), 'name': str(r.get('cpu'))} for r in raw if isinstance(r, dict) and r.get('type') == 'cloud' and r.get('sell')]


# inpProdOrder: ram and hdd are Strings in the schema, cores / ip / backup / vid / oid Ints
def _order_input(a, os=None):
    inp = {'type': 'cloud', 'vid': a['cluster'], 'cores': a['cores'], 'ram': str(a['ram_gb']), 'hdd': str(a['disk_gb']),
           'ip': a['ips'], 'backup': a['backup']}
    if os:
        inp.update(oid=int(os['id']), os=str(os['name']))
    return inp


def _quote(c, inp):
    calc = _field(c.request(Q.Q_CALC_PRICE, {'inp': inp}), 'productCalcPrice')
    if not calc.get('ok'):
        raise DcxvError(f'Price check refused: {calc.get("reason") or "unknown reason"}')
    try:
        ok = float(calc.get('price')) > 0
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise DcxvError('Price check returned no valid price')
    return calc


def _paid(next_pay):
    # as api-my lib/mcp.js unpaid(): null, 0 or no date = unpaid; epoch seconds or a date string = paid until
    if isinstance(next_pay, bool) or next_pay is None:
        return False
    if isinstance(next_pay, (int, float)):
        return next_pay > 0
    s = str(next_pay).strip()
    if re.fullmatch(r'\d+(\.\d+)?', s):
        return float(s) > 0
    return bool(re.match(r'[1-9]\d{3}-\d\d-\d\d', s))


# api-my's ret when Proxmox / the BMC confirmed the command; a failed one answers no ret and no err
_POWER = {'start': ('START', 'STARTED'), 'stop': ('STOP', 'STOPPED'), 'shutdown': ('SHUTDOWN', 'SHUTTED'), 'reset': ('RESET', 'RESTARTED')}

_ID = {'type': int, 'min': 1, 'max': 2**31 - 1}
_SPEC = [
    Param('cluster', description='Cluster id from list_clusters', **_ID),
    Param('cores', int, 'vCPU cores', min=1, max=96),
    Param('ram_gb', int, 'RAM in GB', min=1, max=1024),
    Param('disk_gb', int, 'Disk in GB', min=1, max=65536),
    Param('ips', int, 'Public IPv4 addresses, at least 1', required=False, default=1, min=1, max=64),
    Param('backup', int, 'Backup copies kept, 0..30', required=False, default=0, min=0, max=30),
]
_DOMAIN = {'type': str, 'pattern': _HOST, 'max_len': 253}


def _read_tools(c):
    def list_servers():
        return _field(c.request(Q.Q_PRODUCTS), 'productMy')

    def get_server(id):
        return _field(c.request(Q.Q_PRODUCT_DETAIL, {'id': id}), 'productId')

    def quote_cloud_price(os_id=None, **a):
        return _quote(c, _order_input(a, _os_by_id(c, os_id) if os_id else None))

    def get_balance():
        u = _field(c.request(Q.Q_ACCOUNT), 'userMy')
        return {k: u.get(k) for k in ('rest', 'curr', 'sign', 'need_pay', 'overdraft', 'can_pay')}

    return [
        Tool('list_servers', 'List the servers and products of the DCXV account: id, type, hostname, os, ip, ips, active, next_pay (epoch seconds), price, cores, ram, hdd, blocked. Read-only.', [], list_servers),
        Tool('get_server', 'One server or product of the DCXV account in full (specs, IPs, OS, next_pay, backup, notes; no passwords). The id comes from list_servers. Read-only.',
             [Param('id', description='Product id from list_servers', **_ID)], get_server),
        Tool('list_os', 'OS images a new cloud server can be ordered with: [{id, name}] (end-of-life images left out). Read-only.', [], lambda: _os_list(c)),
        Tool('list_clusters', 'Cloud clusters (location and CPU tier) open for new orders: [{id, name}]. id is the cluster of quote_cloud_price. Read-only.', [], lambda: _clusters(c)),
        Tool('quote_cloud_price', 'Authoritative monthly price of a cloud server, from the DCXV API: {price, ok, reason, promo}. No order, no charge.',
             _SPEC + [Param('os_id', description='OS id from list_os', required=False, **_ID)], quote_cloud_price),
        Tool('get_balance', 'Balance of the DCXV account: rest (balance), curr, sign, need_pay (top-up that covers upcoming renewals), overdraft, can_pay. Read-only.', [], get_balance),
        Tool('list_dns_zones', 'DNS zones of the DCXV account: {zones, nses, limits, price}; each zone has domain, status (active, pending, suspended, lapsed), recs, nses, verify. Read-only.', [],
             lambda: _dns(c.request(Q.Q_DNS_ZONES), 'dnsZones')),
        Tool('get_dns_zone', 'One DNS zone with its records: {zone, recs: [{id, name, ttl, type, rdata}]}; name @ = the domain itself. Read-only.',
             [Param('domain', description='The zone\'s domain, e.g. "example.com"', **_DOMAIN)],
             lambda domain: _dns(c.request(Q.Q_DNS_RECS, {'domain': domain}), 'dnsRecs')),
    ]


def _write_tools(c):
    def power_server(id, action):
        cmd, done = _POWER[action]
        r = _field(c.request(Q.M_PRODUCT_SET, {'inp': {'id': id, 'cmd': cmd}}), 'productSet')
        if r.get('err'):
            raise DcxvError(f'{cmd} of server {id} failed: {r["err"]}')
        if r.get('ret') != done:
            raise DcxvError(f'{cmd} of server {id} was not confirmed' + (f': {r["ret"]}' if r.get('ret') else ' (the server did not answer)'))
        return {'id': r.get('id'), 'ret': r['ret']}

    def set_dns_record(name, type, rdata, domain=None, id=None, ttl=None):
        if not id and not domain:
            raise DcxvError('set_dns_record needs domain (new record) or id (replace). Nothing was sent.')
        inp = {'id': id} if id else {'domain': domain}
        inp.update(name=name, type=type, rdata=rdata)
        if ttl:
            inp['ttl'] = ttl
        return _dns(c.request(Q.M_DNS_REC_MOD, {'inp': inp}), 'dnsRecMod')

    return [
        Tool('power_server', 'Power action on one server: start, stop (hard power off), shutdown (graceful), reset (hard reset). stop and reset can lose unsaved data in the guest. Returns {id, ret} once the server confirmed it; nothing is charged or deleted.',
             [Param('id', description='Product id from list_servers', **_ID),
              Param('action', str, 'start, stop, shutdown or reset', choices=tuple(_POWER))], power_server),
        Tool('set_dns_record', 'Add a DNS record to a zone of the account (domain, no id) or replace a record (id from get_dns_zone). Types A, AAAA, CNAME, MX, TXT, SRV, CAA. An active zone serves it within seconds. No charge.',
             [Param('name', str, 'Owner name: "@", "www", "*", "_sip._tcp"', pattern=r'^(@|[A-Za-z0-9_*][A-Za-z0-9_*.-]{0,252})$'),
              Param('type', str, 'Record type', choices=('A', 'AAAA', 'CNAME', 'MX', 'TXT', 'SRV', 'CAA')),
              Param('rdata', str, 'Record data, e.g. "203.0.113.10", "10 mail.example.com."', pattern=r'[^\x00-\x1f]+', max_len=2048),
              Param('domain', description='Zone of a new record; omit with id', required=False, **_DOMAIN),
              Param('id', description='Record id from get_dns_zone: replaces that record', required=False, **_ID),
              Param('ttl', int, 'TTL seconds; omitted = zone default (new) or unchanged (replace)', required=False, min=60, max=86400)], set_dns_record),
    ]


# unanswered: idems whose order went unanswered; a repeat must reach productOrder (it answers the first order), never the
# balance check, which reads the balance the first order may already have taken
def _billing_tools(c, unanswered=None):
    unanswered = set() if unanswered is None else unanswered

    def order_cloud_server(os_id, idem, hostname=None, sshkey=None, **a):
        inp = _order_input(a, _os_by_id(c, os_id))
        for k, v in (('hostname', hostname), ('sshkey', sshkey)):
            if v:
                inp[k] = v
        inp['idem'] = idem
        price = float(_quote(c, inp)['price'])
        # an order the balance does not cover is still created, unpaid, and charged on the next top-up: refuse it here
        u = _field(c.request(Q.Q_ACCOUNT), 'userMy')
        # overdraft (bill_on_negative) and a sub-account its reseller funds (parent_pays) are charged below zero, as api-my does
        if idem not in unanswered and not u.get('overdraft') and not u.get('parent_pays') and round(float(u.get('rest') or 0) * 100) < round(price * 100):
            raise DcxvError(f'Balance too low: the first month costs {price} {u.get("curr") or "EUR"}, the balance is {u.get("rest")}. '
                            f'This call ordered nothing (if an earlier call with idem {idem} ended "outcome unknown", check list_servers first); '
                            'top up at https://dcxv.com/my')
        unknown = f'Order outcome unknown: check list_servers before ordering again (repeating with the same idem {idem} is safe)'
        try:
            r = c.request(Q.M_PRODUCT_ORDER, {'inp': {**inp, 'price': price}}).get('productOrder')
        except DcxvError as e:
            if not e.transport:
                raise
            unanswered.add(idem)
            raise DcxvError(unknown) from None
        if not r:
            unanswered.add(idem)
            raise DcxvError(unknown)
        if r.get('err') or not r.get('id'):
            why = (r.get('err') or 'no product id') + (f' ({r["code"]})' if r.get('code') else '')
            # a refused repeat says nothing about the unanswered first call, which may have ordered
            if idem in unanswered:
                raise DcxvError(f'This call was refused: {why}. The earlier call with idem {idem} may have ordered: check list_servers before using a new idem')
            raise DcxvError(f'Order refused: {why}. Nothing was ordered')
        if not _paid(r.get('next_pay')):
            raise DcxvError(f'Order {r["id"]} was created but not paid (balance too low): it is charged automatically on a top-up within 7 days, '
                            'or remove it in the portal. Do not order again')
        return r

    return [
        Tool('order_cloud_server', 'Order a new cloud server and pay the first month from the account balance at once (no undo). Checks the price (as quote_cloud_price) and the balance first: too little balance = refused. idem: a key unique to this order; repeat a failed call with the same idem, a repeat answers the first order instead of buying a second. Returns the new product (id, price, next_pay, login, ...; the password is in the DCXV portal).',
             _SPEC + [Param('os_id', description='OS id from list_os', **_ID),
                      Param('hostname', str, 'Optional hostname', required=False, pattern=_HOST, max_len=253),
                      Param('sshkey', str, 'Optional public SSH key for root', required=False, pattern=r'[^\x00-\x1f]+', max_len=16384),
                      Param('idem', str, 'Idempotency key unique to this order, 8-64 of A-Z a-z 0-9 _ -', pattern=r'[A-Za-z0-9_-]{8,64}')],
             order_cloud_server),
    ]


def get_tools(api_key=None, base_url=None, allow_write=False, allow_billing=False, client=None, timeout=30):
    """allow_write / allow_billing must be literally True; api_key defaults to env DCXV_API_KEY."""
    c = client or DcxvClient(api_key=api_key, base_url=base_url, timeout=timeout)
    return _read_tools(c) + (_write_tools(c) if allow_write is True else []) + (_billing_tools(c) if allow_billing is True else [])
