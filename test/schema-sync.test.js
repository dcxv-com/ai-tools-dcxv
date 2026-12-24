import { test, expect, describe } from 'bun:test'
import { readFileSync, readdirSync, existsSync } from 'node:fs'
import { createRequire } from 'node:module'
import * as Q from '../src/queries.js'
import { dcxvTools } from '../src/index.js'

// Every operation validated against api-my's SDL (as cli/test/schema-sync.test.js): an unknown field nulls
// the whole answer in production, so a wrong one must fail here. Skips without api-my beside this dir.
const API = new URL('../../api-my/', import.meta.url).pathname
const HAVE_API = existsSync(API + 'schema.js') && existsSync(API + 'SDL')
const OPERATIONS = Object.entries(Q).filter(([, v]) => typeof v === 'string' && /^\s*(query|mutation)\b/.test(v))

describe('schema sync vs api-my SDL', () => {
  test('all operations found', () => {
    expect(OPERATIONS.length).toBe(11)
  })
  if (!HAVE_API) {
    test.skip(`api-my not found at ${API}`, () => {})
    return
  }
  const { buildSchema, parse, validate, specifiedRules } = createRequire(API + 'package.json')('graphql')
  const defType = readFileSync(API + 'schema.js', 'utf8').match(/const defType = `([\s\S]*?)`/)?.[1]
  const sdl = readdirSync(API + 'SDL').filter(f => f.endsWith('.gql')).map(f => readFileSync(API + 'SDL/' + f, 'utf8'))
  const schema = buildSchema([defType, ...sdl].join('\n'))

  for (const [name, op] of OPERATIONS) {
    test(`${name} is valid`, () => {
      expect(validate(schema, parse(op), specifiedRules).map(e => e.message)).toEqual([])
    })
  }
  test('the validator rejects an unknown field (negative control)', () => {
    expect(validate(schema, parse('query { productMy { id nosuchfield } }'), specifiedRules).length).toBeGreaterThan(0)
  })
  // the variables the tools really send (captured), typed against each operation's variable definitions
  test('variables the tools build match the input types', async () => {
    const { coerceInputValue, typeFromAST } = createRequire(API + 'package.json')('graphql')
    const sent = []
    const ANSWERS = {
      productOS: [{ id: 26, name: 'Ubuntu 26.04' }], productCalcPrice: { price: 12.5, ok: true }, userMy: { rest: 100 },
      productOrder: { id: 1, next_pay: 1800000000 }, productSet: { id: 9, ret: 'STOPPED' }, dnsRecMod: '{"ok":true}',
      productId: { id: 9 }, dnsRecs: '{"recs":[]}',
    }
    const fakeFetch = async (_u, o) => {
      const body = JSON.parse(o.body)
      sent.push(body)
      const name = body.query.match(/\{\s*([A-Za-z]+)/)[1]
      return Response.json({ data: { [name]: ANSWERS[name] } })
    }
    const t = dcxvTools({ apiKey: 'k', allowWrite: true, allowBilling: true, fetch: fakeFetch })
    const spec = { cluster: 16, cores: 2, ramGb: 4, diskGb: 40, ips: 1, backup: 0, osId: 26 }
    await t.quoteCloudPrice.execute(spec, {})
    await t.orderCloudServer.execute({ ...spec, hostname: 'web-1', sshkey: 'ssh-ed25519 AAAA x', idem: 'agent-run-0001' }, {})
    await t.powerServer.execute({ id: 9, action: 'stop' }, {})
    await t.setDnsRecord.execute({ domain: 'example.com', name: 'www', type: 'A', rdata: '1.2.3.4' }, {})
    await t.setDnsRecord.execute({ id: 77, name: '@', type: 'TXT', rdata: 'x', ttl: 300 }, {})
    await t.getServer.execute({ id: 9 }, {})
    await t.getDnsZone.execute({ domain: 'example.com' }, {})
    const withVars = sent.filter(b => b.variables)
    expect(withVars.length).toBe(8)
    for (const { query, variables } of withVars) {
      for (const def of parse(query).definitions[0].variableDefinitions) {
        const type = typeFromAST(schema, def.type)
        expect(() => coerceInputValue(variables[def.variable.name.value], type)).not.toThrow()
      }
    }
    // negative control: ram as a number is refused by inpProdOrder
    expect(() => coerceInputValue({ type: 'cloud', ram: 4 }, schema.getType('inpProdOrder'))).toThrow()
  })
})
