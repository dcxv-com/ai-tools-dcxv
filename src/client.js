// GraphQL over HTTP for the DCXV API (api-my): POST <base>/api/graphql, Authorization: Bearer <API key>.
export class DcxvError extends Error {}
// the request may or may not have reached api-my: a write's outcome is unknown
const transport = (msg) => Object.assign(new DcxvError(msg), { transport: true })

export const DEFAULT_BASE_URL = 'https://dcxv.com'
// plain http only to this machine (tests, a local proxy): the key goes in a header
const LOCAL = /^http:\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?$/i

export const baseUrlOf = (raw) => {
  const url = String(raw || DEFAULT_BASE_URL).trim().replace(/\/+$/, '')
  if (!/^https:\/\/[^/\s?#@]+$/i.test(url) && !LOCAL.test(url)) throw new DcxvError(`baseUrl must be https://<host>, got "${url}"`)
  return url
}

const SCOPE_HINT = ' (the API key lacks a scope: create one with read, write or billing as needed at https://dcxv.com/my/api)'

// -> gql(query, variables) resolving to `data`; throws DcxvError on any failure, never with the key in the text
export const makeClient = ({ apiKey = process.env.DCXV_API_KEY, baseUrl, fetch: doFetch = globalThis.fetch, timeoutMs = 30000 } = {}) => {
  if (!apiKey || typeof apiKey !== 'string') throw new DcxvError('No DCXV API key: pass apiKey or set DCXV_API_KEY (create one at https://dcxv.com/my/api)')
  const url = `${baseUrlOf(baseUrl)}/api/graphql`
  return async (query, variables) => {
    let res
    try {
      res = await doFetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${apiKey}` },
        body: JSON.stringify(variables ? { query, variables } : { query }),
        // the key is in a header: never follow a redirect to another host
        redirect: 'manual',
        signal: AbortSignal.timeout(timeoutMs),
      })
    } catch (e) {
      throw transport(`Network error contacting the DCXV API: ${e.message}`)
    }
    if (!res.ok) throw transport(`HTTP ${res.status} from the DCXV API`)
    let text
    try { text = await res.text() } catch (e) { throw transport(`Network error reading the DCXV API answer: ${e.name}`) }
    // api-my answers an empty 200 to some malformed requests (a variable of the wrong type)
    if (!text) throw transport('Empty response from the DCXV API (usually a variable of the wrong type)')
    let json
    try { json = JSON.parse(text) } catch { throw transport('Non-JSON response from the DCXV API') }
    if (json?.errors?.length) {
      const msg = json.errors.map(e => e?.message || 'unknown error').join('; ')
      throw new DcxvError('DCXV API error: ' + msg + (/API key scope:/.test(msg) ? SCOPE_HINT : ''))
    }
    if (!json?.data || typeof json.data !== 'object') throw new DcxvError('The DCXV API returned no data')
    return json.data
  }
}
