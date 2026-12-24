"""GraphQL over HTTP for the DCXV API: POST <base>/api/graphql, Authorization: Bearer <API key>. Stdlib only."""
import json
import os
import re
import urllib.error
import urllib.request

DEFAULT_BASE_URL = 'https://dcxv.com'
_HTTPS = re.compile(r'^https://[^/\s?#@]+$', re.IGNORECASE)
# plain http only to this machine (tests, a local proxy): the key goes in a header
_LOCAL = re.compile(r'^http://(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?$', re.IGNORECASE)
_SCOPE_HINT = ' (the API key lacks a scope: create one with read, write or billing as needed at https://dcxv.com/my/api)'


class DcxvError(Exception):
    transport = False


_BAD = object()


def _transport(msg):
    # the request may or may not have reached api-my: a write's outcome is unknown
    e = DcxvError(msg)
    e.transport = True
    return e


def base_url_of(raw):
    url = str(raw or DEFAULT_BASE_URL).strip().rstrip('/')
    if not _HTTPS.match(url) and not _LOCAL.match(url):
        raise DcxvError(f'base_url must be https://<host>, got "{url}"')
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # the key is in a header: never follow a redirect to another host
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


class DcxvClient:
    def __init__(self, api_key=None, base_url=None, timeout=30):
        api_key = api_key if api_key is not None else os.environ.get('DCXV_API_KEY')
        if not api_key or not isinstance(api_key, str):
            raise DcxvError('No DCXV API key: pass api_key or set DCXV_API_KEY (create one at https://dcxv.com/my/api)')
        self._key = api_key
        self.url = base_url_of(base_url) + '/api/graphql'
        self.timeout = timeout

    def __repr__(self):
        return f'DcxvClient(url={self.url!r})'

    def request(self, query, variables=None):
        """-> the `data` object; DcxvError on any failure, never with the key in the text."""
        body = {'query': query, 'variables': variables} if variables else {'query': query}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), method='POST', headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self._key}',
        })
        # the message is built inside except and raised outside it: no __context__ / traceback holding req (the key)
        fail = None
        try:
            with _opener.open(req, timeout=self.timeout) as res:
                text = res.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            fail = f'HTTP {e.code} from the DCXV API'
        except Exception as e:  # noqa: BLE001 - URLError, OSError, timeouts, http.client.HTTPException (IncompleteRead, BadStatusLine)
            reason = getattr(e, 'reason', '')
            fail = f'Network error contacting the DCXV API: {type(e).__name__}' + (f' ({reason})' if isinstance(reason, (str, OSError)) and reason else '')
        del req
        if fail:
            raise _transport(fail)
        # api-my answers an empty 200 to some malformed requests (a variable of the wrong type)
        if not text:
            raise _transport('Empty response from the DCXV API (usually a variable of the wrong type)')
        try:
            data = json.loads(text)
        except ValueError:
            data = _BAD
        if data is _BAD:
            raise _transport('Non-JSON response from the DCXV API')
        errors = data.get('errors') if isinstance(data, dict) else None
        if errors:
            msg = '; '.join(str((e or {}).get('message') or 'unknown error') for e in errors)
            raise DcxvError('DCXV API error: ' + msg + (_SCOPE_HINT if 'API key scope:' in msg else ''))
        if not isinstance(data, dict) or not isinstance(data.get('data'), dict):
            raise DcxvError('The DCXV API returned no data')
        return data['data']
