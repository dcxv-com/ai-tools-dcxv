"""Copies of ../src/queries.js (the source; tests/test_core.py test_queries_match_js checks they match, the JS schema-sync test checks them against api-my SDL)."""

Q_ACCOUNT = '''query {
  userMy { id fname lname email rest curr sign discount overdraft parent_pays need_pay can_pay }
}'''

Q_PRODUCTS = '''query {
  productMy {
    id vid type hostname os
    ip ips { ip mac ptr } mac
    created installed active next_pay min_months price discount
    cpu cores ram hdd hdd2 hdd3 hdd4 bw ipcnt backup
    login autoprolong blocked blocked_reason intest
  }
}'''

Q_PRODUCT_DETAIL = '''query($id: Int!) {
  productId(id: $id) {
    id vid type created installed next_pay min_months active autoprolong
    blocked blocked_reason intest name cpu cores ram hdd hdd2 hdd3 hdd4 mobo
    bw ipcnt autoreboot ip ips { ip mac ptr } mac backup backup_freq snaps hostname os iso
    client_notes login price discount notify_emails notice_to_client k8s k8sStatus
  }
}'''

Q_PRODUCT_OS = '''query { productOS { id name } }'''

Q_CALC_PRICE_TABLE = '''query { calcPrice }'''

Q_CALC_PRICE = '''query($inp: inpProdOrder!) {
  productCalcPrice(inp: $inp) { price ok reason promo }
}'''

M_PRODUCT_ORDER = '''mutation($inp: inpProdOrder!) {
  productOrder(inp: $inp) {
    id err code ret type created installed next_pay min_months active
    hostname os cpu cores ram hdd bw ipcnt ip login price discount
  }
}'''

M_PRODUCT_SET = '''mutation($inp: inpProdSet!) {
  productSet(inp: $inp) { id err ret progress hostname blocked blocked_reason ips { ip mac ptr } os }
}'''

Q_DNS_ZONES = '''query { dnsZones }'''

Q_DNS_RECS = '''query($domain: String!) { dnsRecs(domain: $domain) }'''

M_DNS_REC_MOD = '''mutation($inp: inpDnsRec!, $rem: Boolean) { dnsRecMod(inp: $inp, rem: $rem) }'''
