import { test, expect, describe } from 'bun:test'
import { readFileSync, readdirSync, existsSync } from 'node:fs'
import { createRequire } from 'node:module'
import * as Q from '../src/queries.js'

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
  // the order / quote inputs the tools build, typed against inpProdOrder / inpDnsRec / inpProdSet
  test('built variables match the input types', () => {
    const { coerceInputValue } = createRequire(API + 'package.json')('graphql')
    const inp = { type: 'cloud', vid: 16, cores: 2, ram: '4', hdd: '40', ip: 1, backup: 0, oid: 26, os: 'Ubuntu 26.04', hostname: 'web-1', sshkey: 'ssh-ed25519 AAAA x', idem: 'agent-run-0001', price: 12.5 }
    expect(() => coerceInputValue(inp, schema.getType('inpProdOrder'))).not.toThrow()
    expect(() => coerceInputValue({ ...inp, ram: 4 }, schema.getType('inpProdOrder'))).toThrow()
    expect(() => coerceInputValue({ id: 9, cmd: 'STOP' }, schema.getType('inpProdSet'))).not.toThrow()
    expect(() => coerceInputValue({ id: 77, name: '@', type: 'TXT', rdata: 'x', ttl: 300 }, schema.getType('inpDnsRec'))).not.toThrow()
    expect(() => coerceInputValue({ domain: 'example.com', name: 'www', type: 'A', rdata: '1.2.3.4' }, schema.getType('inpDnsRec'))).not.toThrow()
  })
})
