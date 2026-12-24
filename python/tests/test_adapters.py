"""Each adapter against the real framework (skipped when it is not installed: pip install -e '.[langchain,crewai,llamaindex,test]')."""
import pytest
from conftest import KEY, OS
from dcxv_tools import DcxvError

READ = {'list_servers', 'get_server', 'list_os', 'list_clusters', 'quote_cloud_price', 'get_balance', 'list_dns_zones', 'get_dns_zone'}


def kw(api, **extra):
    return dict(api_key=KEY, base_url=api.base, **extra)


def check_schema(schema):
    props = schema['properties']
    assert props['cores']['maximum'] == 96 and props['cores']['minimum'] == 1
    assert 'cluster' in schema['required'] and 'ips' not in schema.get('required', [])


def test_langchain(api):
    pytest.importorskip('langchain_core')
    from dcxv_tools.langchain import get_tools
    assert {t.name for t in get_tools(**kw(api))} == READ
    t = {t.name: t for t in get_tools(**kw(api, allow_write=True, allow_billing=True))}
    assert len(t) == 11
    api.answers['productId'] = lambda v: {'id': v['id']}
    assert t['get_server'].invoke({'id': 5}) == {'id': 5}
    check_schema(t['quote_cloud_price'].args_schema.model_json_schema())
    # defaults reach the API (ips 1, backup 0), not None
    api.answers.update(productOS=OS, productCalcPrice={'price': 3, 'ok': True})
    t['quote_cloud_price'].invoke({'cluster': 16, 'cores': 1, 'ram_gb': 1, 'disk_gb': 10})
    assert api.calls[-1]['body']['variables']['inp']['ip'] == 1
    n = len(api.calls)
    with pytest.raises(ValueError):  # pydantic ValidationError
        t['get_server'].invoke({'id': 0})
    assert len(api.calls) == n
    # strict: no coercion of True / '7' / 7.0 into an id
    for bad in (True, '7', 7.0):
        with pytest.raises(ValueError):
            t['power_server'].invoke({'id': bad, 'action': 'stop'})
    assert len(api.calls) == n
    # a refusal goes back to the model as the tool's answer (ToolMessage status error), not out of the run
    api.answers['productSet'] = {'id': 1, 'err': 'rate limit 5'}
    msg = t['power_server'].invoke({'type': 'tool_call', 'id': 'c1', 'name': 'power_server', 'args': {'id': 1, 'action': 'stop'}})
    assert msg.status == 'error' and 'rate limit 5' in msg.content


def test_llamaindex(api):
    pytest.importorskip('llama_index.core')
    from dcxv_tools.llamaindex import get_tools
    assert {t.metadata.name for t in get_tools(**kw(api))} == READ
    t = {t.metadata.name: t for t in get_tools(**kw(api, allow_billing=True))}
    assert 'order_cloud_server' in t and 'power_server' not in t
    api.answers['productOS'] = OS
    out = t['list_os'].call()
    assert out.raw_output == [OS[0], OS[2]]
    check_schema(t['quote_cloud_price'].metadata.fn_schema.model_json_schema())
    api.answers.update(productCalcPrice={'price': 0, 'ok': False, 'reason': 'unknown_vid'})
    n = len(api.calls)
    with pytest.raises(DcxvError, match='unknown_vid'):
        t['order_cloud_server'].call(cluster=99, cores=1, ram_gb=1, disk_gb=10, os_id=26, idem='agent-run-0001')
    assert 'productOrder' not in [c['name'] for c in api.calls[n:]]


def test_crewai(api):
    pytest.importorskip('crewai')
    from dcxv_tools.crewai import get_tools
    assert {t.name for t in get_tools(**kw(api))} == READ
    t = {t.name: t for t in get_tools(**kw(api, allow_write=True))}
    assert 'power_server' in t and 'order_cloud_server' not in t
    api.answers['productSet'] = lambda v: {'id': v['inp']['id'], 'ret': 'STARTED'}
    assert t['power_server'].run(id=3, action='start') == {'id': 3, 'ret': 'STARTED'}
    assert api.calls[-1]['body']['variables']['inp'] == {'id': 3, 'cmd': 'START'}
    check_schema(t['quote_cloud_price'].args_schema.model_json_schema())
    n = len(api.calls)
    for bad in ({'id': 3, 'action': 'reinstall'}, {'id': True, 'action': 'stop'}, {'id': '3', 'action': 'stop'}):
        with pytest.raises(ValueError, match='validation'):
            t['power_server'].run(**bad)
    assert len(api.calls) == n
