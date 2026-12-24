// DCXV tools for the Vercel AI SDK (`ai` tool() + zod). Reads are always there; power and DNS writes
// only with allowWrite: true, a cloud order only with allowBilling: true (absent otherwise, not just refused).
// The API key's own scopes (read / write / billing, api-my lib/api-scopes.js) still gate every call server-side.
import { tool } from 'ai'
import { z } from 'zod'
import { makeClient, DcxvError } from './client.js'
import {
  Q_ACCOUNT, Q_PRODUCTS, Q_PRODUCT_DETAIL, Q_PRODUCT_OS, Q_CALC_PRICE_TABLE, Q_CALC_PRICE,
  M_PRODUCT_ORDER, M_PRODUCT_SET, Q_DNS_ZONES, Q_DNS_RECS, M_DNS_REC_MOD,
} from './queries.js'

export { DcxvError, makeClient }

// prod masks resolver errors (auth, scope, not yours, locked) as a null field: never success
const REJECTED = 'the DCXV API returned no result: not found, not permitted (API key scope) or invalid'
const field = (data, name) => {
  const v = data?.[name]
  if (v === null || v === undefined) throw new DcxvError(`${name}: ${REJECTED}`)
  return v
}
// DNS answers are a JSON scalar: the data or {err}
const dnsField = (data, name) => {
  let v = field(data, name)
  if (typeof v === 'string') {
    try { v = JSON.parse(v) } catch { throw new DcxvError(`${name}: unreadable answer`) }
  }
  if (!v || typeof v !== 'object') throw new DcxvError(`${name}: ${REJECTED}`)
  if (v.err) throw new DcxvError(`${name}: ${v.err}`)
  return v
}

const osList = async (gql) => (field(await gql(Q_PRODUCT_OS), 'productOS') || []).filter(o => o && !/EOL/i.test(String(o.name)))
const osById = async (gql, id) => {
  const os = (await osList(gql)).find(o => Number(o.id) === id)
  if (!os) throw new DcxvError(`Unknown OS id ${id}: see listOs`)
  return os
}

const clusters = async (gql) => {
  const raw = field(await gql(Q_CALC_PRICE_TABLE), 'calcPrice')
  let table = raw
  if (typeof raw === 'string') {
    try { table = JSON.parse(raw) } catch { throw new DcxvError('calcPrice: unreadable answer') }
  }
  if (!Array.isArray(table)) throw new DcxvError(`calcPrice: ${REJECTED}`)
  return table.filter(r => r && r.type === 'cloud' && r.sell).map(r => ({ id: Number(r.vid), name: String(r.cpu) }))
}

const id = z.number().int().positive().max(2147483647)
const cloudSpec = {
  cluster: id.describe('Cluster id from listClusters'),
  cores: z.number().int().min(1).max(96).describe('vCPU cores'),
  ramGb: z.number().int().min(1).max(1024).describe('RAM in GB'),
  diskGb: z.number().int().min(1).max(65536).describe('Disk in GB'),
  ips: z.number().int().min(1).max(64).default(1).describe('Public IPv4 addresses, at least 1'),
  backup: z.number().int().min(0).max(30).default(0).describe('Backup copies kept, 0..30'),
}
// inpProdOrder: ram and hdd are Strings in the schema, cores / ip / backup / vid / oid Ints
const orderInput = (a, os) => ({
  type: 'cloud', vid: a.cluster, cores: a.cores, ram: String(a.ramGb), hdd: String(a.diskGb),
  ip: a.ips ?? 1, backup: a.backup ?? 0, ...(os ? { oid: Number(os.id), os: String(os.name) } : {}),
})
const quote = async (gql, inp) => {
  const calc = field(await gql(Q_CALC_PRICE, { inp }), 'productCalcPrice')
  if (!calc.ok) throw new DcxvError(`Price check refused: ${calc.reason || 'unknown reason'}`)
  if (!(Number(calc.price) > 0)) throw new DcxvError('Price check returned no valid price')
  return calc
}

// as api-my lib/mcp.js unpaid(): null, 0 or no date = unpaid; epoch seconds or a date = paid until
const paid = (v) => {
  if (v === null || v === undefined || typeof v === 'boolean') return false
  if (/^\d+(\.\d+)?$/.test(String(v).trim())) return Number(v) > 0
  return +new Date(v) > 0
}

// api-my's ret when Proxmox / the BMC confirmed the command; a failed one answers no ret and no err
const POWER = { start: ['START', 'STARTED'], stop: ['STOP', 'STOPPED'], shutdown: ['SHUTDOWN', 'SHUTTED'], reset: ['RESET', 'RESTARTED'] }

const HOST = /^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$/
const domain = z.string().max(253).regex(HOST).describe('The zone\'s domain, e.g. "example.com"')

const readTools = (gql) => ({
  listServers: tool({
    description: 'List the servers and products of the DCXV account: id, type, hostname, os, ip, ips, active, next_pay (epoch seconds), price, cores, ram, hdd, blocked. Read-only.',
    inputSchema: z.object({}),
    execute: async () => field(await gql(Q_PRODUCTS), 'productMy'),
  }),
  getServer: tool({
    description: 'One server or product of the DCXV account in full (specs, IPs, OS, next_pay, backup, notes; no passwords). The id comes from listServers. Read-only.',
    inputSchema: z.object({ id: id.describe('Product id from listServers') }),
    execute: async ({ id }) => field(await gql(Q_PRODUCT_DETAIL, { id }), 'productId'),
  }),
  listOs: tool({
    description: 'OS images a new cloud server can be ordered with: [{id, name}] (end-of-life images left out). Read-only.',
    inputSchema: z.object({}),
    execute: async () => osList(gql),
  }),
  listClusters: tool({
    description: 'Cloud clusters (location and CPU tier) open for new orders: [{id, name}]. id is the cluster of quoteCloudPrice. Read-only.',
    inputSchema: z.object({}),
    execute: async () => clusters(gql),
  }),
  quoteCloudPrice: tool({
    description: 'Authoritative monthly price of a cloud server, from the DCXV API: {price, ok, reason, promo}. No order, no charge.',
    inputSchema: z.object({ ...cloudSpec, osId: id.optional().describe('OS id from listOs') }),
    execute: async (a) => quote(gql, orderInput(a, a.osId ? await osById(gql, a.osId) : null)),
  }),
  getBalance: tool({
    description: 'Balance of the DCXV account: rest (balance), curr, sign, need_pay (top-up that covers upcoming renewals), overdraft, can_pay. Read-only.',
    inputSchema: z.object({}),
    execute: async () => {
      const u = field(await gql(Q_ACCOUNT), 'userMy')
      return { rest: u.rest, curr: u.curr, sign: u.sign, need_pay: u.need_pay, overdraft: u.overdraft, can_pay: u.can_pay }
    },
  }),
  listDnsZones: tool({
    description: 'DNS zones of the DCXV account: {zones, nses, limits, price}; each zone has domain, status (active, pending, suspended, lapsed), recs, nses, verify. Read-only.',
    inputSchema: z.object({}),
    execute: async () => dnsField(await gql(Q_DNS_ZONES), 'dnsZones'),
  }),
  getDnsZone: tool({
    description: 'One DNS zone with its records: {zone, recs: [{id, name, ttl, type, rdata}]}; name @ = the domain itself. Read-only.',
    inputSchema: z.object({ domain }),
    execute: async ({ domain }) => dnsField(await gql(Q_DNS_RECS, { domain }), 'dnsRecs'),
  }),
})

const writeTools = (gql) => ({
  powerServer: tool({
    description: 'Power action on one server: start, stop (hard power off), shutdown (graceful), reset (hard reset). stop and reset can lose unsaved data in the guest. Returns {id, ret} once the server confirmed it; nothing is charged or deleted.',
    inputSchema: z.object({ id: id.describe('Product id from listServers'), action: z.enum(['start', 'stop', 'shutdown', 'reset']) }),
    execute: async ({ id, action }) => {
      const [cmd, done] = POWER[action]
      const r = field(await gql(M_PRODUCT_SET, { inp: { id, cmd } }), 'productSet')
      if (r.err) throw new DcxvError(`${cmd} of server ${id} failed: ${r.err}`)
      if (r.ret !== done) throw new DcxvError(`${cmd} of server ${id} was not confirmed${r.ret ? `: ${r.ret}` : ' (the server did not answer)'}`)
      return { id: r.id, ret: r.ret }
    },
  }),
  setDnsRecord: tool({
    description: 'Add a DNS record to a zone of the account (domain, no id) or replace a record (id from getDnsZone). Types A, AAAA, CNAME, MX, TXT, SRV, CAA. An active zone serves it within seconds. No charge.',
    inputSchema: z.object({
      domain: domain.optional().describe('Zone of a new record; omit with id'),
      id: id.optional().describe('Record id from getDnsZone: replaces that record'),
      name: z.string().regex(/^(@|[A-Za-z0-9_*][A-Za-z0-9_*.-]{0,252})$/).describe('Owner name: "@", "www", "*", "_sip._tcp"'),
      type: z.enum(['A', 'AAAA', 'CNAME', 'MX', 'TXT', 'SRV', 'CAA']),
      rdata: z.string().min(1).max(2048).regex(/^[^\x00-\x1f]+$/).describe('Record data, e.g. "203.0.113.10", "10 mail.example.com."'),
      ttl: z.number().int().min(60).max(86400).optional().describe('TTL seconds; omitted = zone default (new) or unchanged (replace)'),
    }),
    execute: async ({ domain, id, name, type, rdata, ttl }) => {
      if (!id && !domain) throw new DcxvError('setDnsRecord needs domain (new record) or id (replace). Nothing was sent.')
      const inp = { ...(id ? { id } : { domain }), name, type, rdata, ...(ttl ? { ttl } : {}) }
      return dnsField(await gql(M_DNS_REC_MOD, { inp }), 'dnsRecMod')
    },
  }),
})

// idems whose order went unanswered: a repeat must reach productOrder (it answers the first order), never the balance check,
// which reads the balance the first order may already have taken
const billingTools = (gql, unanswered = new Set()) => ({
  orderCloudServer: tool({
    description: 'Order a new cloud server and pay the first month from the account balance at once (no undo). Checks the price (as quoteCloudPrice) and the balance first: too little balance = refused. idem: a key unique to this order; repeat a failed call with the same idem, a repeat answers the first order instead of buying a second. Returns the new product (id, price, next_pay, login, ...; the password is in the DCXV portal).',
    inputSchema: z.object({
      ...cloudSpec,
      osId: id.describe('OS id from listOs'),
      hostname: z.string().max(253).regex(HOST).optional(),
      sshkey: z.string().min(1).max(16384).regex(/^[^\x00-\x1f]+$/).optional().describe('Public SSH key for root'),
      idem: z.string().regex(/^[A-Za-z0-9_-]{8,64}$/).describe('Idempotency key unique to this order, 8-64 of A-Z a-z 0-9 _ -'),
    }),
    execute: async (a) => {
      const inp = orderInput(a, await osById(gql, a.osId))
      if (a.hostname) inp.hostname = a.hostname
      if (a.sshkey) inp.sshkey = a.sshkey
      inp.idem = a.idem
      const price = Number((await quote(gql, inp)).price)
      // an order the balance does not cover is still created, unpaid, and charged on the next top-up: refuse it here
      const u = field(await gql(Q_ACCOUNT), 'userMy')
      // overdraft (bill_on_negative) and a sub-account its reseller funds (parent_pays) are charged below zero, as api-my does
      if (!unanswered.has(a.idem) && !u.overdraft && !u.parent_pays && Math.round((Number(u.rest) || 0) * 100) < Math.round(price * 100)) {
        throw new DcxvError(`Balance too low: the first month costs ${price} ${u.curr || 'EUR'}, the balance is ${u.rest}. This call ordered nothing (if an earlier call with idem ${a.idem} ended "outcome unknown", check listServers first); top up at https://dcxv.com/my`)
      }
      const unknown = `Order outcome unknown: check listServers before ordering again (repeating with the same idem ${a.idem} is safe)`
      let r
      try {
        r = (await gql(M_PRODUCT_ORDER, { inp: { ...inp, price } })).productOrder
      } catch (e) {
        if (!e.transport) throw e
        unanswered.add(a.idem)
        throw new DcxvError(unknown)
      }
      if (!r) {
        unanswered.add(a.idem)
        throw new DcxvError(unknown)
      }
      if (r.err || !r.id) {
        const why = `${r.err || 'no product id'}${r.code ? ` (${r.code})` : ''}`
        // a refused repeat says nothing about the unanswered first call, which may have ordered
        if (unanswered.has(a.idem)) throw new DcxvError(`This call was refused: ${why}. The earlier call with idem ${a.idem} may have ordered: check listServers before using a new idem`)
        throw new DcxvError(`Order refused: ${why}. Nothing was ordered`)
      }
      if (!paid(r.next_pay)) {
        throw new DcxvError(`Order ${r.id} was created but not paid (balance too low): it is charged automatically on a top-up within 7 days, or remove it in the portal. Do not order again`)
      }
      return r
    },
  }),
})

// options: apiKey (default env DCXV_API_KEY), baseUrl (default https://dcxv.com), allowWrite, allowBilling (each must be literally true), fetch
export const dcxvTools = ({ allowWrite = false, allowBilling = false, ...opts } = {}) => {
  const gql = makeClient(opts)
  return {
    ...readTools(gql),
    ...(allowWrite === true ? writeTools(gql) : {}),
    ...(allowBilling === true ? billingTools(gql) : {}),
  }
}
