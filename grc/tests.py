from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from .models import OrgNode, Record, Tenant, User


def make_tree(tenant, prefix):
    chain, parent = {}, None
    for t in ["holding", "subsidiary", "branch", "division", "department", "unit"]:
        parent = OrgNode.objects.create(tenant=tenant, type=t, name=f"{prefix}-{t}", parent=parent)
        chain[t] = parent
    return chain


class TenantManagerTests(TestCase):
    def setUp(self):
        self.apex = Tenant.objects.create(name="Apex")
        self.other = Tenant.objects.create(name="Other Co")
        self.a = make_tree(self.apex, "apex")
        self.o = make_tree(self.other, "other")
        self.apex_user = User.objects.create_user("a", "a@x.com", "pw", tenant=self.apex)
        self.platform = User.objects.create_superuser("root", "r@x.com", "pw")
        for tree in (self.a, self.o):
            for node in tree.values():
                Record.objects.create(node=node, category="risks", title=f"risk@{node.name}")

    def test_user_sees_only_own_tenant(self):
        names = set(OrgNode.objects.for_user(self.apex_user).values_list("name", flat=True))
        self.assertEqual(len(names), 6)
        self.assertTrue(all(n.startswith("apex-") for n in names))
        self.assertEqual(Record.objects.for_user(self.apex_user).count(), 6)

    def test_subtree_includes_node_and_descendants_only(self):
        qs = OrgNode.objects.for_user(self.apex_user, node=self.a["division"])
        self.assertEqual(set(qs.values_list("name", flat=True)),
                         {"apex-division", "apex-department", "apex-unit"})
        recs = Record.objects.for_user(self.apex_user, node=self.a["division"])
        self.assertEqual(recs.count(), 3)

    def test_sibling_branches_do_not_leak(self):
        sib = OrgNode.objects.create(tenant=self.apex, type="department", name="apex-dept2",
                                     parent=self.a["division"])
        qs = OrgNode.objects.for_user(self.apex_user, node=self.a["department"])
        self.assertNotIn(sib, qs)

    def test_other_tenants_node_returns_nothing(self):
        self.assertEqual(OrgNode.objects.for_user(self.apex_user, node=self.o["division"]).count(), 0)
        self.assertEqual(Record.objects.for_user(self.apex_user, node=self.o["division"]).count(), 0)

    def test_users_without_tenant_see_nothing(self):
        self.assertEqual(OrgNode.objects.for_user(self.platform).count(), 0)
        self.assertEqual(OrgNode.objects.for_user(AnonymousUser()).count(), 0)
        self.assertEqual(Record.objects.for_user(None).count(), 0)

    def test_chains_with_other_filters(self):
        qs = Record.objects.for_user(self.apex_user).filter(category="risks")
        self.assertEqual(qs.count(), 6)

    def test_non_superuser_needs_tenant(self):
        with self.assertRaises(Exception):
            User.objects.create_user("bad", "b@x.com", "pw")