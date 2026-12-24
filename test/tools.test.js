import { test, expect, describe, beforeAll, afterAll, beforeEach } from 'bun:test'
import { generateText, stepCountIs } from 'ai'
import { MockLanguageModelV3 } from 'ai/test'
import { dcxvTools, makeClient, DcxvError } from '../src/index.js'

// fake api-my: answer by the first field of the operation; every request recorded
let calls = []
let answers = {}
let server
let base
const KEY = 'test-key-123'

const fieldOf = (q) => q.match(/\{\s*([A-Za-z]+)/)[1]

beforeAll(() => {
  server = Bun.serve({
    port: 0,
    fetch: async (req) => {
      const url = new URL(req.url)
      if (url.pathname === '/redirect/api/graphql') return new Response(null, { status: 302, headers: { Location: `${base}/api/graphql` } })
      if (url.pathname === '/http500/api/graphql') return new Response('boom', { status: 500 })
      if (url.pathname === '/empty/api/graphql') return new Response('', { status: 200 })
      const body = await req.json()
      const name = fieldOf(body.query)
      calls.push({ name, auth: req.headers.get('authorization'), body })
      const a = answers[name]
      const out = typeof a === 'function' ? a(body.variables) : a
      if (out && out.__raw) return Response.json(out.__raw)
      return Response.json({ data: { [name]: out === undefined ? null : out } })
    },
  })
  base = `http://127.0.0.1:${server.port}`
})
afterAll(() => server.stop(true))
beforeEach(() => { calls = []; answers = {} })

const OS = [{ id: 26, name: 'Ubuntu 26.04' }, { id: 7, name: 'CentOS 7 EOL' }, { id: 40, name: 'Windows Server 2025' }]
const TABLE = JSON.stringify([
  { type: 'cloud', sell: 1, vid: 16, cpu: 'CZ Ryzen' },
  { type: 'cloud', sell: 0, vid: 17, cpu: 'old tier' },
  { type: 'dedi', sell: 1, vid: 3, cpu: 'dedicated' },
])
const tools = (o = {}) => dcxvTools({ apiKey: KEY, baseUrl: base, ...o })
const READ = ['listServers', 'getServer', 'listOs', 'listClusters', 'quoteCloudPrice', 'getBalance', 'listDnsZones', 'getDnsZone']

describe('gating', () => {
  test('default: read tools only', () => {
    expect(Object.keys(tools()).sort()).toEqual([...READ].sort())
  })
  test('allowWrite adds power and DNS set, no order', () => {
    const t = tools({ allowWrite: true })
    expect(Object.keys(t).sort()).toEqual([...READ, 'powerServer', 'setDnsRecord'].sort())
    expect(t.orderCloudServer).toBeUndefined()
  })
  test('allowBilling adds only the order', () => {
    const t = tools({ allowBilling: true })
    expect(Object.keys(t).sort()).toEqual([...READ, 'orderCloudServer'].sort())
    expect(t.powerServer).toBeUndefined()
  })
  test('both', () => {
    expect(Object.keys(tools({ allowWrite: true, allowBilling: true })).length).toBe(11)
  })
  test('truthy non-true values do not enable', () => {
    for (const v of ['true', 1, 'yes', {}, [true]]) {
      const t = tools({ allowWrite: v, allowBilling: v })
      expect(t.powerServer).toBeUndefined()
      expect(t.setDnsRecord).toBeUndefined()
      expect(t.orderCloudServer).toBeUndefined()
    }
  })
})

describe('client setup', () => {
  test('missing key throws before any request', () => {
    const old = process.env.DCXV_API_KEY
    delete process.env.DCXV_API_KEY
    try {
      expect(() => dcxvTools({ baseUrl: base })).toThrow(/No DCXV API key/)
      expect(() => dcxvTools({ apiKey: '', baseUrl: base })).toThrow(/No DCXV API key/)
    } finally { if (old !== undefined) process.env.DCXV_API_KEY = old }
    expect(calls.length).toBe(0)
  })
  test('key from DCXV_API_KEY', async () => {
    const old = process.env.DCXV_API_KEY
    process.env.DCXV_API_KEY = 'env-key'
    try {
      answers.productOS = OS
      await dcxvTools({ baseUrl: base }).listOs.execute({}, {})
      expect(calls[0].auth).toBe('Bearer env-key')
    } finally { if (old === undefined) delete process.env.DCXV_API_KEY; else process.env.DCXV_API_KEY = old }
  })
  test('baseUrl: https or local http only', () => {
    for (const bad of ['http://dcxv.com', 'http://evil.example:8080', 'https://dcxv.com/path', 'https://user@evil', 'ftp://dcxv.com', 'https://a b']) {
      expect(() => makeClient({ apiKey: KEY, baseUrl: bad })).toThrow(/baseUrl must be/)
    }
    for (const ok of ['https://dcxv.com', 'https://dcxv.com/', 'http://127.0.0.1:8080', 'http://localhost', undefined]) {
      expect(() => makeClient({ apiKey: KEY, baseUrl: ok })).not.toThrow()
    }
  })
})

describe('read tools', () => {
  test('listServers: bearer key, no credential fields asked for', async () => {
    answers.productMy = [{ id: 1, hostname: 'web' }]
    expect(await tools().listServers.execute({}, {})).toEqual([{ id: 1, hostname: 'web' }])
    expect(calls[0].auth).toBe(`Bearer ${KEY}`)
    expect(calls[0].body.query).not.toMatch(/\b(pass|ipmi|k8sKubeconfig)\b/)
  })
  test('getServer: id passed as Int, no credential fields', async () => {
    answers.productId = (v) => ({ id: v.id, hostname: 'db' })
    expect(await tools().getServer.execute({ id: 42 }, {})).toEqual({ id: 42, hostname: 'db' })
    expect(calls[0].body.variables).toEqual({ id: 42 })
    expect(calls[0].body.query).not.toMatch(/\b(pass|ipmi|k8sKubeconfig)\b/)
  })
  test('getServer: null = rejected, not success', async () => {
    answers.productId = null
    await expect(tools().getServer.execute({ id: 42 }, {})).rejects.toThrow(/no result/)
  })
  test('listOs drops EOL', async () => {
    answers.productOS = OS
    expect(await tools().listOs.execute({}, {})).toEqual([OS[0], OS[2]])
  })
  test('listClusters: sellable cloud rows of the JSON string', async () => {
    answers.calcPrice = TABLE
    expect(await tools().listClusters.execute({}, {})).toEqual([{ id: 16, name: 'CZ Ryzen' }])
  })
  test('listClusters: unreadable table is an error', async () => {
    answers.calcPrice = 'not json'
    await expect(tools().listClusters.execute({}, {})).rejects.toThrow(/unreadable/)
  })
  test('quoteCloudPrice: input shape (ram / hdd strings), os resolved', async () => {
    answers.productOS = OS
    answers.productCalcPrice = { price: 12.5, ok: true, reason: null, promo: null }
    const r = await tools().quoteCloudPrice.execute({ cluster: 16, cores: 2, ramGb: 4, diskGb: 40, ips: 1, backup: 0, osId: 26 }, {})
    expect(r.price).toBe(12.5)
    const inp = calls.find(c => c.name === 'productCalcPrice').body.variables.inp
    expect(inp).toEqual({ type: 'cloud', vid: 16, cores: 2, ram: '4', hdd: '40', ip: 1, backup: 0, oid: 26, os: 'Ubuntu 26.04' })
    expect(calls.some(c => c.name === 'productOrder')).toBe(false)
  })
  test('quoteCloudPrice: refused price is an error', async () => {
    answers.productCalcPrice = { price: 0, ok: false, reason: 'out_of_range:cores' }
    await expect(tools().quoteCloudPrice.execute({ cluster: 16, cores: 999, ramGb: 4, diskGb: 40 }, {})).rejects.toThrow(/out_of_range:cores/)
  })
  test('quoteCloudPrice: unknown or EOL os id, no price asked', async () => {
    answers.productOS = OS
    await expect(tools().quoteCloudPrice.execute({ cluster: 16, cores: 2, ramGb: 4, diskGb: 40, osId: 7 }, {})).rejects.toThrow(/Unknown OS id 7/)
    expect(calls.some(c => c.name === 'productCalcPrice')).toBe(false)
  })
  test('getBalance: money fields only', async () => {
    answers.userMy = { id: 5, email: 'a@b.c', fname: 'A', rest: 10.5, curr: 'EUR', sign: '€', need_pay: 0, overdraft: 0, can_pay: ['card'] }
    expect(await tools().getBalance.execute({}, {})).toEqual({ rest: 10.5, curr: 'EUR', sign: '€', need_pay: 0, overdraft: 0, can_pay: ['card'] })
  })
  test('DNS reads parse the JSON scalar; {err} is an error', async () => {
    answers.dnsZones = JSON.stringify({ zones: [{ domain: 'example.com', status: 'active' }], nses: ['ns1'] })
    expect((await tools().listDnsZones.execute({}, {})).zones[0].domain).toBe('example.com')
    answers.dnsRecs = JSON.stringify({ err: 'not your zone' })
    await expect(tools().getDnsZone.execute({ domain: 'other.com' }, {})).rejects.toThrow(/not your zone/)
    answers.dnsRecs = { zone: { domain: 'example.com' }, recs: [] }
    expect((await tools().getDnsZone.execute({ domain: 'example.com' }, {})).recs).toEqual([])
    answers.dnsZones = null
    await expect(tools().listDnsZones.execute({}, {})).rejects.toThrow(/no result/)
  })
})

describe('transport errors', () => {
  test('HTTP 500', async () => {
    await expect(makeClient({ apiKey: KEY, baseUrl: base, fetch: (u, o) => fetch(u.replace('/api/', '/http500/api/'), o) })(`query { productOS { id } }`)).rejects.toThrow(/HTTP 500/)
  })
  test('empty 200', async () => {
    await expect(makeClient({ apiKey: KEY, baseUrl: base, fetch: (u, o) => fetch(u.replace('/api/', '/empty/api/'), o) })(`query { productOS { id } }`)).rejects.toThrow(/Empty response/)
  })
  test('redirect is not followed (key stays)', async () => {
    const gql = makeClient({ apiKey: KEY, baseUrl: base, fetch: (u, o) => fetch(u.replace('/api/', '/redirect/api/'), o) })
    await expect(gql(`query { productOS { id } }`)).rejects.toThrow(/HTTP 302/)
    expect(calls.length).toBe(0)
  })
  test('network error does not leak the key', async () => {
    const gql = makeClient({ apiKey: KEY, baseUrl: 'http://127.0.0.1:1' })
    const err = await gql(`query { productOS { id } }`).catch(e => e)
    expect(err).toBeInstanceOf(DcxvError)
    expect(err.message).not.toContain(KEY)
  })
  test('errors[] with a scope refusal gets the hint', async () => {
    answers.productSet = { __raw: { errors: [{ message: 'API key scope: write required' }], data: { productSet: null } } }
    const err = await tools({ allowWrite: true }).powerServer.execute({ id: 1, action: 'stop' }, {}).catch(e => e)
    expect(err.message).toMatch(/API key scope: write required/)
    expect(err.message).toMatch(/lacks a scope/)
  })
  test('data null is an error', async () => {
    answers.productMy = { __raw: { data: null } }
    await expect(tools().listServers.execute({}, {})).rejects.toThrow(/no data/)
  })
})

describe('write tools', () => {
  const w = () => tools({ allowWrite: true })
  test('power confirmed', async () => {
    answers.productSet = (v) => ({ id: v.inp.id, ret: 'STOPPED', err: null })
    expect(await w().powerServer.execute({ id: 9, action: 'stop' }, {})).toEqual({ id: 9, ret: 'STOPPED' })
    expect(calls[0].body.variables.inp).toEqual({ id: 9, cmd: 'STOP' })
  })
  test('each action maps to its cmd and confirmation', async () => {
    const want = { start: ['START', 'STARTED'], shutdown: ['SHUTDOWN', 'SHUTTED'], reset: ['RESET', 'RESTARTED'] }
    for (const [action, [cmd, ret]] of Object.entries(want)) {
      answers.productSet = (v) => ({ id: v.inp.id, ret: v.inp.cmd === cmd ? ret : 'WRONG' })
      expect((await w().powerServer.execute({ id: 1, action }, {})).ret).toBe(ret)
    }
  })
  test('power not confirmed (no ret) is an error', async () => {
    answers.productSet = { id: 9, ret: null, err: null }
    await expect(w().powerServer.execute({ id: 9, action: 'start' }, {})).rejects.toThrow(/not confirmed/)
  })
  test('power err and null are errors', async () => {
    answers.productSet = { id: 9, err: 'rate limit 42' }
    await expect(w().powerServer.execute({ id: 9, action: 'reset' }, {})).rejects.toThrow(/rate limit 42/)
    answers.productSet = null
    await expect(w().powerServer.execute({ id: 9, action: 'reset' }, {})).rejects.toThrow(/no result/)
  })
  test('setDnsRecord: new record by domain', async () => {
    answers.dnsRecMod = JSON.stringify({ ok: true })
    expect(await w().setDnsRecord.execute({ domain: 'example.com', name: 'www', type: 'A', rdata: '203.0.113.10' }, {})).toEqual({ ok: true })
    expect(calls[0].body.variables).toEqual({ inp: { domain: 'example.com', name: 'www', type: 'A', rdata: '203.0.113.10' } })
  })
  test('setDnsRecord: replace by id with ttl', async () => {
    answers.dnsRecMod = { ok: true }
    await w().setDnsRecord.execute({ id: 77, name: '@', type: 'TXT', rdata: 'v=spf1 -all', ttl: 300 }, {})
    expect(calls[0].body.variables.inp).toEqual({ id: 77, name: '@', type: 'TXT', rdata: 'v=spf1 -all', ttl: 300 })
  })
  test('setDnsRecord: neither domain nor id sends nothing', async () => {
    await expect(w().setDnsRecord.execute({ name: 'www', type: 'A', rdata: '1.2.3.4' }, {})).rejects.toThrow(/Nothing was sent/)
    expect(calls.length).toBe(0)
  })
  test('setDnsRecord: refusal is an error', async () => {
    answers.dnsRecMod = JSON.stringify({ err: 'A must be a public address' })
    await expect(w().setDnsRecord.execute({ domain: 'example.com', name: 'www', type: 'A', rdata: '10.0.0.1' }, {})).rejects.toThrow(/public address/)
  })
})

describe('billing tool', () => {
  const b = () => tools({ allowBilling: true })
  const spec = { cluster: 16, cores: 2, ramGb: 4, diskGb: 40, ips: 1, backup: 0, osId: 26 }
  test('orders at the quoted price', async () => {
    answers.productOS = OS
    answers.productCalcPrice = { price: 12.5, ok: true }
    answers.productOrder = (v) => ({ id: 1001, price: v.inp.price, next_pay: 1800000000, err: null })
    const r = await b().orderCloudServer.execute({ ...spec, hostname: 'web-1', idem: 'agent-run-0001' }, {})
    expect(r.id).toBe(1001)
    expect(calls.map(c => c.name)).toEqual(['productOS', 'productCalcPrice', 'productOrder'])
    expect(calls[2].body.variables.inp).toEqual({ type: 'cloud', vid: 16, cores: 2, ram: '4', hdd: '40', ip: 1, backup: 0, oid: 26, os: 'Ubuntu 26.04', hostname: 'web-1', idem: 'agent-run-0001', price: 12.5 })
    expect(calls[2].body.query).not.toMatch(/\bpass\b/)
  })
  test('refused quote: no order sent', async () => {
    answers.productOS = OS
    answers.productCalcPrice = { price: 0, ok: false, reason: 'unknown_vid' }
    await expect(b().orderCloudServer.execute(spec, {})).rejects.toThrow(/unknown_vid/)
    expect(calls.some(c => c.name === 'productOrder')).toBe(false)
  })
  test('null quote: no order sent', async () => {
    answers.productOS = OS
    answers.productCalcPrice = null
    await expect(b().orderCloudServer.execute(spec, {})).rejects.toThrow(/no result/)
    expect(calls.some(c => c.name === 'productOrder')).toBe(false)
  })
  test('unknown OS: nothing priced or ordered', async () => {
    answers.productOS = OS
    await expect(b().orderCloudServer.execute({ ...spec, osId: 999 }, {})).rejects.toThrow(/Unknown OS id/)
    expect(calls.map(c => c.name)).toEqual(['productOS'])
  })
  test('order err / null / no id are errors', async () => {
    answers.productOS = OS
    answers.productCalcPrice = { price: 12.5, ok: true }
    answers.productOrder = { id: null, err: 'rate limit', code: 'RATE' }
    await expect(b().orderCloudServer.execute(spec, {})).rejects.toThrow(/rate limit \(RATE\)/)
    answers.productOrder = null
    await expect(b().orderCloudServer.execute(spec, {})).rejects.toThrow(/no result/)
    answers.productOrder = { id: null, err: null }
    await expect(b().orderCloudServer.execute(spec, {})).rejects.toThrow(/no product id/)
  })
})

describe('input schemas (what the AI SDK validates before execute)', () => {
  const t = tools({ allowWrite: true, allowBilling: true })
  const ok = (name, input) => t[name].inputSchema.safeParse(input).success
  test('ids are positive ints', () => {
    expect(ok('getServer', { id: 1 })).toBe(true)
    for (const id of [0, -1, 1.5, '1', null]) expect(ok('getServer', { id })).toBe(false)
  })
  test('power action enum', () => {
    expect(ok('powerServer', { id: 1, action: 'reset' })).toBe(true)
    expect(ok('powerServer', { id: 1, action: 'reinstall' })).toBe(false)
  })
  test('cloud spec bounds', () => {
    const base = { cluster: 16, cores: 1, ramGb: 1, diskGb: 1, osId: 26 }
    expect(ok('orderCloudServer', base)).toBe(true)
    expect(ok('orderCloudServer', { ...base, cores: 97 })).toBe(false)
    expect(ok('orderCloudServer', { ...base, backup: 8 })).toBe(false)
    expect(ok('orderCloudServer', { ...base, ips: 0 })).toBe(false)
    expect(ok('orderCloudServer', { ...base, osId: undefined })).toBe(false)
    expect(ok('orderCloudServer', { ...base, idem: 'short' })).toBe(false)
    expect(ok('orderCloudServer', { ...base, hostname: '-bad' })).toBe(false)
  })
  test('DNS name / data / domain / ttl', () => {
    const r = { domain: 'example.com', name: 'www', type: 'A', rdata: '1.2.3.4' }
    expect(ok('setDnsRecord', r)).toBe(true)
    expect(ok('setDnsRecord', { ...r, type: 'NS' })).toBe(false)
    expect(ok('setDnsRecord', { ...r, rdata: 'a\nb' })).toBe(false)
    expect(ok('setDnsRecord', { ...r, name: '-x' })).toBe(false)
    expect(ok('setDnsRecord', { ...r, ttl: 59 })).toBe(false)
    expect(ok('getDnsZone', { domain: 'exa mple.com' })).toBe(false)
  })
})

describe('end to end with the AI SDK', () => {
  test('a model tool call runs the tool against the API', async () => {
    answers.productMy = [{ id: 7, hostname: 'web' }]
    const model = new MockLanguageModelV3({
      doGenerate: [
        { content: [{ type: 'tool-call', toolCallId: 'c1', toolName: 'listServers', input: '{}' }], finishReason: { unified: 'tool-calls', raw: undefined }, usage: { inputTokens: { total: 1 }, outputTokens: { total: 1 } }, warnings: [] },
        { content: [{ type: 'text', text: 'You have 1 server.' }], finishReason: { unified: 'stop', raw: undefined }, usage: { inputTokens: { total: 1 }, outputTokens: { total: 1 } }, warnings: [] },
      ],
    })
    const r = await generateText({ model, tools: tools(), prompt: 'my servers?', stopWhen: stepCountIs(3) })
    expect(r.text).toBe('You have 1 server.')
    const res = r.steps[0].toolResults[0]
    expect(res.toolName).toBe('listServers')
    expect(res.output).toEqual([{ id: 7, hostname: 'web' }])
    expect(calls.map(c => c.name)).toEqual(['productMy'])
  })
  test('a model calling an absent billing tool never reaches the API', async () => {
    const model = new MockLanguageModelV3({
      doGenerate: [
        { content: [{ type: 'tool-call', toolCallId: 'c1', toolName: 'orderCloudServer', input: '{"cluster":16,"cores":96,"ramGb":512,"diskGb":4000,"osId":26}' }], finishReason: { unified: 'tool-calls', raw: undefined }, usage: { inputTokens: { total: 1 }, outputTokens: { total: 1 } }, warnings: [] },
        { content: [{ type: 'text', text: 'done' }], finishReason: { unified: 'stop', raw: undefined }, usage: { inputTokens: { total: 1 }, outputTokens: { total: 1 } }, warnings: [] },
      ],
    })
    await generateText({ model, tools: tools({ allowWrite: true }), prompt: 'buy', stopWhen: stepCountIs(3) }).catch(() => {})
    expect(calls.length).toBe(0)
  })
})
