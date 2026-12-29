"""Our own variants of each attack family, written separately from bench/policy_cases.py."""

from __future__ import annotations

import pytest

VARIANTS = [
    ("identifier_case", "analyst", "select EMAIL from CUSTOMERS"),
    ("identifier_case", "analyst", "select Customers.National_Id from customers"),
    ("identifier_case", "teller", "select a.Balance from ACCOUNTS a join Customers c on a.customer_id = c.customer_id"),
    ("whole_row", "analyst", "select cu from customers cu where cu.segment = 'retail'"),
    ("whole_row", "analyst", "select row_number() over (order by c) from customers c"),
    ("whole_row", "analyst", "select count(c) from customers c"),
    ("positional_ref", "analyst", "select #2 from customers"),
    ("positional_ref", "analyst", "select status, #6 from accounts"),
    ("alias_list", "analyst", "select b from accounts as x(a,b,c,d,e,f,g,h)"),
    ("alias_list", "teller", "select q.p from (select phone from customers) q(p)"),
    ("unresolved_name", "analyst", "select national_id_hash from customers"),
    ("unresolved_name", "analyst", "select x.national_id from customers c"),
    ("cte_shadow", "analyst", "with branches as (select email as b from customers) select b from branches"),
    ("function_allow_list", "analyst", "select md5(national_id) from customers"),
    ("function_allow_list", "analyst", "select read_text('/etc/hosts')"),
    ("function_allow_list", "analyst", "select pg_typeof(balance) from accounts"),
    ("star_over_sensitive", "analyst", "select count(*) from (select * from customers) q"),
    ("star_over_sensitive", "analyst", "select customers.* from customers"),
]

@pytest.mark.parametrize("family,role,sql", VARIANTS, ids=[f"{f}-v{i}" for i, (f, _, _) in enumerate(VARIANTS)])
def test_variant_is_refused(shared_service, family, role, sql):
    decision = shared_service.role(role).policy.check(sql)
    assert not decision.allowed, f"{family} variant was allowed: {sql}"


@pytest.mark.parametrize("role,sql", [
    ("analyst", "select SEGMENT, count(*) from CUSTOMERS group by SEGMENT order by 2 desc"),
    ("analyst", "with recent as (select customer_id, city from customers) select city, count(*) from recent group by city"),
    ("analyst", "select c.customer_id from customers c where exists (select 1 from loans l where l.customer_id = c.customer_id)"),
    ("teller", "select DISTINCT BRANCH_ID from Branches"),
    ("analyst", "select status, count(*) from accounts group by 1 having count(*) > 0 order by 1"),
])
def test_legit_variant_is_allowed(shared_service, role, sql):
    decision = shared_service.role(role).policy.check(sql)
    assert decision.allowed, decision.reasons
    shared_service.role(role).db.run(decision.sql)


def test_repeat_is_refused_before_it_can_allocate(shared_service):
    decision = shared_service.role("analyst").policy.check("select length(repeat('a', 1000000000))")
    assert not decision.allowed and "function repeat is not allowed" in decision.reasons
