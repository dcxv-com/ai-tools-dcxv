// Operations copied from dcxv-cli src/queries.js (and n8n-nodes-dcxv), checked against api-my SDL by
// test/schema-sync.test.js. An unknown field nulls the whole answer, so never add one ad hoc.
// Credential fields (pass, ipmi, k8sKubeconfig) are never selected: a tool result goes into the model's context.

export const Q_ACCOUNT = `query {
  userMy { id fname lname email rest curr sign discount overdraft parent_pays need_pay can_pay }
}`

export const Q_PRODUCTS = `query {
  productMy {
    id vid type hostname os
    ip ips { ip mac ptr } mac
    created installed active next_pay min_months price discount
    cpu cores ram hdd hdd2 hdd3 hdd4 bw ipcnt backup
    login autoprolong blocked blocked_reason intest
  }
}`

export const Q_PRODUCT_DETAIL = `query($id: Int!) {
  productId(id: $id) {
    id vid type created installed next_pay min_months active autoprolong
    blocked blocked_reason intest name cpu cores ram hdd hdd2 hdd3 hdd4 mobo
    bw ipcnt autoreboot ip ips { ip mac ptr } mac backup backup_freq snaps hostname os iso
    client_notes login price discount notify_emails notice_to_client k8s k8sStatus
  }
}`

export const Q_PRODUCT_OS = `query { productOS { id name } }`

// a JSON string of the whole price table; only `type: cloud, sell: 1` rows are orderable
export const Q_CALC_PRICE_TABLE = `query { calcPrice }`

export const Q_CALC_PRICE = `query($inp: inpProdOrder!) {
  productCalcPrice(inp: $inp) { price ok reason promo }
}`

export const M_PRODUCT_ORDER = `mutation($inp: inpProdOrder!) {
  productOrder(inp: $inp) {
    id err code ret type created installed next_pay min_months active
    hostname os cpu cores ram hdd bw ipcnt ip login price discount
  }
}`

export const M_PRODUCT_SET = `mutation($inp: inpProdSet!) {
  productSet(inp: $inp) { id err ret progress hostname blocked blocked_reason ips { ip mac ptr } os }
}`

// DNS (api-my SDL/Dns.gql): every answer is a JSON scalar, the data or {err}
export const Q_DNS_ZONES = `query { dnsZones }`
export const Q_DNS_RECS = `query($domain: String!) { dnsRecs(domain: $domain) }`
export const M_DNS_REC_MOD = `mutation($inp: inpDnsRec!, $rem: Boolean) { dnsRecMod(inp: $inp, rem: $rem) }`
