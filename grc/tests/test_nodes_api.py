from rest_framework.test import APITestCase

from grc.models import OrgNode, Tenant, User
from grc.tests.factories import make_tree


class NodeTreeEndpointTests(APITestCase):
    def setUp(self):
        self.apex = Tenant.objects.create(name="Apex")
        self.other = Tenant.objects.create(name="Other Co")
        self.a = make_tree(self.apex, "apex")
        self.o = make_tree(self.other, "other")
        self.user = User.objects.create_user("a", "a@x.com", "pw", tenant=self.apex)

    def url(self, node):
        return f"/api/nodes/{node.id}/tree/"

    def test_division_returns_nested_departments_and_units(self):
        OrgNode.objects.create(tenant=self.apex, type="department", name="apex-dept2",
                               parent=self.a["division"])
        self.client.force_authenticate(self.user)
        data = self.client.get(self.url(self.a["division"])).json()
        self.assertEqual(data["name"], "apex-division")
        self.assertEqual([c["name"] for c in data["children"]], ["apex-department", "apex-dept2"])
        dept = data["children"][0]
        self.assertEqual(dept["children"][0]["name"], "apex-unit")
        self.assertEqual(dept["children"][0]["children"], [])

    def test_ancestors_are_not_included(self):
        self.client.force_authenticate(self.user)
        data = self.client.get(self.url(self.a["department"])).json()
        self.assertEqual(data["name"], "apex-department")
        self.assertEqual(data["parent"], str(self.a["division"].id))
        self.assertNotIn("apex-division", str(data["children"]))

    def test_other_tenants_node_is_404(self):
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(self.url(self.o["division"])).status_code, 404)

    def test_user_without_tenant_is_404(self):
        root = User.objects.create_superuser("root", "r@x.com", "pw")
        self.client.force_authenticate(root)
        self.assertEqual(self.client.get(self.url(self.a["division"])).status_code, 404)

    def test_unauthenticated_is_rejected(self):
        self.assertIn(self.client.get(self.url(self.a["division"])).status_code, (401, 403))

    def test_query_count_does_not_grow_with_tree_size(self):
        self.client.force_authenticate(self.user)
        with self.assertNumQueries(2):
            self.client.get(self.url(self.a["holding"]))
        for i in range(10):
            OrgNode.objects.create(tenant=self.apex, type="unit", name=f"u{i}",
                                   parent=self.a["department"])
        with self.assertNumQueries(2):
            self.client.get(self.url(self.a["holding"]))

    def test_list_only_shows_own_tenant(self):
        self.client.force_authenticate(self.user)
        data = self.client.get("/api/nodes/").json()
        self.assertEqual(len(data), 6)
