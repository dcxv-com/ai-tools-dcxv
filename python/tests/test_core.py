import json
import os
import re

import pytest
from conftest import KEY, OS
from dcxv_tools import DcxvClient, DcxvError, get_tools
from dcxv_tools.client import _transport

READ = {'list_servers', 'get_server', 'list_os', 'list_clusters', 'quote_cloud_price', 'get_balance', 'list_dns_zones', 'get_dns_zone'}
SPEC = {'cluster': 16, 'cores': 2, 'ram_gb': 4, 'disk_gb': 40, 'os_id': 26}
OSPEC = {**SPEC, 'idem': 'agent-run-0001'}


def tools(api, **kw):
    return {t.name: t for t in get_tools(api_key=KEY, base_url=api.base, **kw)}


# --- gating

def test_default_read_only(api):
    assert set(tools(api)) == READ


def test_write_adds_power_and_dns_only(api):
    assert set(tools(api, allow_write=True)) == READ | {'power_server', 'set_dns_record'}


def test_billing_adds_order_only(api):
    assert set(tools(api, allow_billing=True)) == READ | {'order_cloud_server'}


@pytest.mark.parametrize('v', ['true', 1, 'yes', [True], {'a': 1}])
def test_truthy_non_true_does_not_enable(api, v):
    assert set(tools(api, allow_write=v, allow_billing=v)) == READ


# --- client setup

def test_missing_key(api, monkeypatch):
    monkeypatch.delenv('DCXV_API_KEY', raising=False)
    for k in (None, ''):
        with pytest.raises(DcxvError, match='No DCXV API key'):
            get_tools(api_key=k, base_url=api.base)
    assert api.calls == []


def test_key_from_env(api, monkeypatch):
    monkeypatch.setenv('DCXV_API_KEY', 'env-key')
    api.answers['productOS'] = OS
    {t.name: t for t in get_tools(base_url=api.base)}['list_os']()
    assert api.calls[0]['auth'] == 'Bearer env-key'


@pytest.mark.parametrize('bad', ['http://dcxv.com', 'http://evil.example:8080', 'https://dcxv.com/path', 'https://user@evil', 'ftp://dcxv.com', 'https://a b'])
def test_base_url_refused(bad):
    with pytest.raises(DcxvError, match='base_url must be'):
        DcxvClient(api_key=KEY, base_url=bad)


@pytest.mark.parametrize('ok', ['https://dcxv.com', 'https://dcxv.com/', 'http://127.0.0.1:8080', 'http://localhost', None])
def test_base_url_ok(ok):
    DcxvClient(api_key=KEY, base_url=ok)


def test_repr_hides_key():
    assert KEY not in repr(DcxvClient(api_key=KEY))


# --- reads

def test_list_servers_bearer_no_secrets(api):
    api.answers['productMy'] = [{'id': 1, 'hostname': 'web'}]
    assert tools(api)['list_servers']() == [{'id': 1, 'hostname': 'web'}]
    assert api.calls[0]['auth'] == f'Bearer {KEY}'
    assert not re.search(r'\b(pass|ipmi|k8sKubeconfig)\b', api.calls[0]['body']['query'])


def test_get_server_and_null(api):
    api.answers['productId'] = lambda v: {'id': v['id']}
    assert tools(api)['get_server'](id=42) == {'id': 42}
    assert api.calls[0]['body']['variables'] == {'id': 42}
    api.answers['productId'] = None
    with pytest.raises(DcxvError, match='no result'):
        tools(api)['get_server'](id=42)


def test_list_os_drops_eol(api):
    api.answers['productOS'] = OS
    assert tools(api)['list_os']() == [OS[0], OS[2]]


def test_list_clusters(api):
    api.answers['calcPrice'] = json.dumps([{'type': 'cloud', 'sell': 1, 'vid': 16, 'cpu': 'CZ Ryzen'}, {'type': 'cloud', 'sell': 0, 'vid': 17, 'cpu': 'old'}, {'type': 'dedi', 'sell': 1, 'vid': 3, 'cpu': 'd'}])
    assert tools(api)['list_clusters']() == [{'id': 16, 'name': 'CZ Ryzen'}]
    api.answers['calcPrice'] = 'not json'
    with pytest.raises(DcxvError, match='unreadable'):
        tools(api)['list_clusters']()


def test_quote_input_shape(api):
    api.answers['productOS'] = OS
    api.answers['productCalcPrice'] = {'price': 12.5, 'ok': True}
    assert tools(api)['quote_cloud_price'](**SPEC)['price'] == 12.5
    inp = api.calls[-1]['body']['variables']['inp']
    assert inp == {'type': 'cloud', 'vid': 16, 'cores': 2, 'ram': '4', 'hdd': '40', 'ip': 1, 'backup': 0, 'oid': 26, 'os': 'Ubuntu 26.04'}
    assert 'productOrder' not in api.names()


def test_quote_without_os_and_refused(api):
    api.answers['productCalcPrice'] = {'price': 0, 'ok': False, 'reason': 'out_of_range:cores'}
    with pytest.raises(DcxvError, match='out_of_range:cores'):
        tools(api)['quote_cloud_price'](cluster=16, cores=2, ram_gb=4, disk_gb=40)
    assert 'oid' not in api.calls[0]['body']['variables']['inp']


def test_quote_eol_os_not_priced(api):
    api.answers['productOS'] = OS
    with pytest.raises(DcxvError, match='Unknown OS id 7'):
        tools(api)['quote_cloud_price'](**{**SPEC, 'os_id': 7})
    assert api.names() == ['productOS']


def test_balance_money_only(api):
    api.answers['userMy'] = {'id': 5, 'email': 'a@b.c', 'rest': 10.5, 'curr': 'EUR', 'sign': 'E', 'need_pay': 0, 'overdraft': 0, 'can_pay': ['card']}
    assert tools(api)['get_balance']() == {'rest': 10.5, 'curr': 'EUR', 'sign': 'E', 'need_pay': 0, 'overdraft': 0, 'can_pay': ['card']}


def test_dns_reads(api):
    api.answers['dnsZones'] = json.dumps({'zones': [{'domain': 'example.com'}]})
    assert tools(api)['list_dns_zones']()['zones'][0]['domain'] == 'example.com'
    api.answers['dnsRecs'] = json.dumps({'err': 'not your zone'})
    with pytest.raises(DcxvError, match='not your zone'):
        tools(api)['get_dns_zone'](domain='other.com')
    api.answers['dnsZones'] = None
    with pytest.raises(DcxvError, match='no result'):
        tools(api)['list_dns_zones']()


# --- transport

@pytest.mark.parametrize('path,msg', [('/http500', 'HTTP 500'), ('/empty', 'Empty response'), ('/redirect', 'HTTP 302')])
def test_transport_errors(api, path, msg):
    c = DcxvClient(api_key=KEY, base_url=api.base)
    c.url = c.url.replace('/api/', f'{path}/api/')
    with pytest.raises(DcxvError, match=msg):
        c.request('query { productOS { id } }')
    assert api.calls == []  # the redirect was not followed


def test_truncated_body_is_dcxv_error_without_key(api):
    import socket
    import threading
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)

    def serve():
        conn, _ = srv.accept()
        conn.recv(65536)
        conn.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{"da')
        conn.close()
    threading.Thread(target=serve, daemon=True).start()
    c = DcxvClient(api_key=KEY, base_url=f'http://127.0.0.1:{srv.getsockname()[1]}', timeout=5)
    with pytest.raises(DcxvError) as e:
        c.request('query { productOS { id } }')
    srv.close()
    assert e.value.transport and e.value.__context__ is None
    tb = e.value.__traceback__
    while tb:
        assert KEY not in repr({k: v for k, v in tb.tb_frame.f_locals.items() if k != 'self'})
        tb = tb.tb_next


def test_network_error_hides_key():
    with pytest.raises(DcxvError) as e:
        DcxvClient(api_key=KEY, base_url='http://127.0.0.1:1', timeout=5).request('query { productOS { id } }')
    assert KEY not in str(e.value)


def test_scope_hint_and_no_data(api):
    api.answers['productSet'] = {'__raw': {'errors': [{'message': 'API key scope: write required'}], 'data': {'productSet': None}}}
    with pytest.raises(DcxvError, match='lacks a scope'):
        tools(api, allow_write=True)['power_server'](id=1, action='stop')
    api.answers['productMy'] = {'__raw': {'data': None}}
    with pytest.raises(DcxvError, match='no data'):
        tools(api)['list_servers']()


# --- validation: nothing sent

@pytest.mark.parametrize('name,args', [
    ('get_server', {'id': 0}), ('get_server', {'id': True}), ('get_server', {'id': '1'}), ('get_server', {}),
    ('get_server', {'id': 1, 'url': 'x'}), ('get_dns_zone', {'domain': 'exa mple.com'}),
    ('power_server', {'id': 1, 'action': 'reinstall'}),
    ('set_dns_record', {'domain': 'example.com', 'name': 'www', 'type': 'NS', 'rdata': 'x'}),
    ('set_dns_record', {'domain': 'example.com', 'name': 'www', 'type': 'A', 'rdata': 'a\nb'}),
    ('set_dns_record', {'domain': 'example.com', 'name': '-x', 'type': 'A', 'rdata': '1.2.3.4'}),
    ('set_dns_record', {'domain': 'example.com', 'name': 'www', 'type': 'A', 'rdata': '1.2.3.4', 'ttl': 59}),
    ('order_cloud_server', {**OSPEC, 'cores': 97}), ('order_cloud_server', {**OSPEC, 'backup': 31}),
    ('order_cloud_server', SPEC), ('get_server', {'id': 2**31}),
    ('order_cloud_server', {**OSPEC, 'ips': 0}), ('order_cloud_server', {**OSPEC, 'idem': 'short'}),
    ('order_cloud_server', {**OSPEC, 'hostname': '-bad'}), ('order_cloud_server', {k: v for k, v in OSPEC.items() if k != 'os_id'}),
])
def test_invalid_args_send_nothing(api, name, args):
    with pytest.raises(DcxvError, match='Nothing was sent'):
        tools(api, allow_write=True, allow_billing=True)[name](**args)
    assert api.calls == []


# --- writes

def test_power(api):
    t = tools(api, allow_write=True)['power_server']
    for action, (cmd, ret) in {'start': ('START', 'STARTED'), 'stop': ('STOP', 'STOPPED'), 'shutdown': ('SHUTDOWN', 'SHUTTED'), 'reset': ('RESET', 'RESTARTED')}.items():
        api.answers['productSet'] = lambda v, cmd=cmd, ret=ret: {'id': v['inp']['id'], 'ret': ret if v['inp']['cmd'] == cmd else 'WRONG'}
        assert t(id=9, action=action) == {'id': 9, 'ret': ret}
    api.answers['productSet'] = {'id': 9, 'ret': None}
    with pytest.raises(DcxvError, match='not confirmed'):
        t(id=9, action='start')
    api.answers['productSet'] = {'id': 9, 'err': 'rate limit 42'}
    with pytest.raises(DcxvError, match='rate limit 42'):
        t(id=9, action='reset')


def test_set_dns_record(api):
    t = tools(api, allow_write=True)['set_dns_record']
    api.answers['dnsRecMod'] = json.dumps({'ok': True})
    assert t(domain='example.com', name='www', type='A', rdata='203.0.113.10') == {'ok': True}
    assert api.calls[-1]['body']['variables'] == {'inp': {'domain': 'example.com', 'name': 'www', 'type': 'A', 'rdata': '203.0.113.10'}}
    t(id=77, name='@', type='TXT', rdata='v=spf1 -all', ttl=300)
    assert api.calls[-1]['body']['variables']['inp'] == {'id': 77, 'name': '@', 'type': 'TXT', 'rdata': 'v=spf1 -all', 'ttl': 300}
    n = len(api.calls)
    with pytest.raises(DcxvError, match='Nothing was sent'):
        t(name='www', type='A', rdata='1.2.3.4')
    assert len(api.calls) == n
    api.answers['dnsRecMod'] = json.dumps({'err': 'A must be a public address'})
    with pytest.raises(DcxvError, match='public address'):
        t(domain='example.com', name='www', type='A', rdata='10.0.0.1')


# --- billing

RICH = {'rest': 100, 'overdraft': False, 'curr': 'EUR'}


def ready(api, order=None):
    api.answers.update(productOS=OS, productCalcPrice={'price': 12.5, 'ok': True}, userMy=RICH,
                       productOrder=order or (lambda v: {'id': 1001, 'price': v['inp']['price'], 'next_pay': 1800000000, 'err': None}))


def order(api, **kw):
    return tools(api, allow_billing=True)['order_cloud_server'](**{**OSPEC, **kw})


def test_order_at_quoted_price(api):
    ready(api)
    assert order(api, hostname='web-1')['id'] == 1001
    assert api.names() == ['productOS', 'productCalcPrice', 'userMy', 'productOrder']
    assert api.calls[3]['body']['variables']['inp'] == {'type': 'cloud', 'vid': 16, 'cores': 2, 'ram': '4', 'hdd': '40', 'ip': 1, 'backup': 0,
                                                        'oid': 26, 'os': 'Ubuntu 26.04', 'hostname': 'web-1', 'idem': 'agent-run-0001', 'price': 12.5}
    assert not re.search(r'\bpass\b', api.calls[3]['body']['query'])


@pytest.mark.parametrize('next_pay', ['2027-01-24T00:00:00.000Z', '1800000000', 1800000000.5])
def test_order_paid_forms(api, next_pay):
    ready(api, lambda v: {'id': 1002, 'next_pay': next_pay})
    assert order(api)['id'] == 1002


@pytest.mark.parametrize('calc', [{'price': 0, 'ok': False, 'reason': 'unknown_vid'}, None, {'price': 0, 'ok': True},
                                  {'price': None, 'ok': True}, {'price': -5, 'ok': True}, {'price': 'x', 'ok': True}])
def test_order_bad_quote_no_order(api, calc):
    ready(api)
    api.answers['productCalcPrice'] = calc
    with pytest.raises(DcxvError):
        order(api)
    assert 'productOrder' not in api.names()


def test_order_balance_too_low(api):
    ready(api)
    api.answers['userMy'] = {'rest': 12.49, 'overdraft': False}
    with pytest.raises(DcxvError, match='Balance too low.*This call ordered nothing'):
        order(api)
    assert 'productOrder' not in api.names()


@pytest.mark.parametrize('u', [{'rest': 12.5, 'overdraft': False}, {'rest': -20, 'overdraft': True}, {'rest': 0, 'overdraft': False, 'parent_pays': True}])
def test_order_exact_balance_or_overdraft(api, u):
    ready(api)
    api.answers['userMy'] = u
    assert order(api)['id'] == 1001


@pytest.mark.parametrize('next_pay', [None, 0, '0', '0000-00-00', False])
def test_order_created_unpaid(api, next_pay):
    ready(api, lambda v: {'id': 1003, 'next_pay': next_pay})
    with pytest.raises(DcxvError, match='Order 1003 was created but not paid.*Do not order again'):
        order(api)


@pytest.mark.parametrize('ans,msg', [({'id': None, 'err': 'rate limit', 'code': 'RATE'}, r'rate limit \(RATE\)\. Nothing was ordered'),
                                     ({'id': None}, 'no product id'), (None, 'outcome unknown.*same idem agent-run-0001'),
                                     ({'__raw': {'errors': [{'message': 'API key scope: billing required'}]}}, 'billing required')])
def test_order_errors(api, ans, msg):
    ready(api, ans if ans is not None else (lambda v: None))
    with pytest.raises(DcxvError, match=msg):
        order(api)


def test_retry_of_unanswered_idem_skips_balance_check(api):
    ready(api)
    c = DcxvClient(api_key=KEY, base_url=api.base)
    real = c.request
    state = {'drop': True}

    def flaky(q, v=None):
        if 'productOrder' in q and state.pop('drop', False):
            raise _transport('Network error contacting the DCXV API: socket hang up')
        return real(q, v)
    c.request = flaky
    t = {x.name: x for x in get_tools(client=c, allow_billing=True)}['order_cloud_server']
    with pytest.raises(DcxvError, match='outcome unknown'):
        t(**OSPEC)
    api.answers['userMy'] = {'rest': 2.5, 'overdraft': False}
    api.calls.clear()
    assert t(**OSPEC)['id'] == 1001
    assert api.calls[-1]['body']['variables']['inp']['idem'] == 'agent-run-0001'
    api.calls.clear()
    with pytest.raises(DcxvError, match='Balance too low'):
        t(**{**OSPEC, 'idem': 'agent-run-0002'})
    assert 'productOrder' not in api.names()


def test_null_answer_marks_idem_and_refused_repeat_is_not_nothing(api):
    ready(api, lambda v: None)
    t = tools(api, allow_billing=True)['order_cloud_server']
    with pytest.raises(DcxvError, match='outcome unknown'):
        t(**OSPEC)
    api.answers['userMy'] = {'rest': 2.5, 'overdraft': False}
    api.answers['productOrder'] = {'id': None, 'err': 'rate limit', 'code': 'RATE_LIMIT'}
    api.calls.clear()
    with pytest.raises(DcxvError) as e:
        t(**OSPEC)
    assert 'productOrder' in api.names()
    assert 'Nothing was ordered' not in str(e.value) and 'may have ordered: check list_servers' in str(e.value)
    api.answers['productOrder'] = {'id': 1001, 'next_pay': 1800000000}
    assert t(**OSPEC)['id'] == 1001


def test_order_lost_answer_is_unknown(api):
    ready(api)
    c = DcxvClient(api_key=KEY, base_url=api.base)
    real = c.request

    def flaky(q, v=None):
        if 'productOrder' in q:
            c.url = c.url.replace('/api/', '/http500/api/')
        return real(q, v)
    c.request = flaky
    with pytest.raises(DcxvError, match='outcome unknown'):
        {t.name: t for t in get_tools(client=c, allow_billing=True)}['order_cloud_server'](**OSPEC)


# --- the operations are the JS ones (which test/schema-sync.test.js checks against api-my SDL)

def test_queries_match_js():
    from dcxv_tools import queries as Q
    with open(os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'queries.js')) as f:
        js = f.read()
    ops = dict(re.findall(r'export const (\w+) = `([^`]*)`', js))
    py = {k: v for k, v in vars(Q).items() if k.isupper()}
    assert len(ops) == 11
    assert py == ops
