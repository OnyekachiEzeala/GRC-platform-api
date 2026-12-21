from rest_framework.test import APITestCase

from grc.models import OrgNode, Record, Tenant, User
from grc.services import MoveNotAllowed, move_node
from grc.tests.factories import make_tree


class MoveTests(APITestCase):
    def setUp(self):
        self.apex = Tenant.objects.create(name="Apex")
        self.other = Tenant.objects.create(name="Other Co")
        self.a = make_tree(self.apex, "apex")      # holding ... division > department > unit
        self.o = make_tree(self.other, "other")
        self.div2 = OrgNode.objects.create(tenant=self.apex, type="division", name="apex-div2",
                                           parent=self.a["branch"])
        self.dept2 = OrgNode.objects.create(tenant=self.apex, type="department", name="apex-dept2",
                                            parent=self.a["division"])
        self.admin = User.objects.create_user("adm", "adm@x.com", "pw", tenant=self.apex,
                                              is_super_admin=True)
        self.member = User.objects.create_user("mem", "mem@x.com", "pw", tenant=self.apex)

    def move(self, node, target):
        return self.client.post(f"/api/nodes/{node.id}/move/", {"new_parent": str(target.id)}, format="json")

    def fresh(self, node):
        return OrgNode.objects.get(pk=node.pk)

    def test_move_rewrites_node_and_descendant_paths(self):
        self.client.force_authenticate(self.admin)
        dept, unit = self.a["department"], self.a["unit"]
        res = self.move(dept, self.div2)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["children"][0]["name"], "apex-unit")
        self.assertEqual(self.fresh(dept).parent_id, self.div2.id)
        self.assertEqual(self.fresh(dept).path, f"{self.div2.path}{dept.id}/")
        self.assertEqual(self.fresh(unit).path, f"{self.div2.path}{dept.id}/{unit.id}/")

    def test_other_nodes_are_untouched(self):
        before = self.fresh(self.dept2).path
        self.client.force_authenticate(self.admin)
        self.move(self.a["department"], self.div2)
        self.assertEqual(self.fresh(self.dept2).path, before)

    def test_records_follow_their_node(self):
        rec = Record.objects.create(node=self.a["unit"], category="risks", title="r")
        self.client.force_authenticate(self.admin)
        self.move(self.a["department"], self.div2)
        subtree = Record.objects.for_user(self.admin, node=self.div2)
        self.assertIn(rec, subtree)
        old_home = Record.objects.for_user(self.admin, node=self.a["division"])
        self.assertNotIn(rec, old_home)

    def test_rejects_moving_under_itself_or_a_descendant(self):
        for target in (self.a["department"], self.a["unit"]):
            with self.assertRaisesMessage(MoveNotAllowed, "itself or its own descendants"):
                move_node(self.a["department"], target)

    def test_rejects_cross_tenant_move_via_api(self):
        self.client.force_authenticate(self.admin)
        before = self.fresh(self.a["department"]).path
        res = self.move(self.a["department"], self.o["division"])
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.fresh(self.a["department"]).path, before)

    def test_rejects_cross_tenant_move_in_service(self):
        with self.assertRaisesMessage(MoveNotAllowed, "another tenant"):
            move_node(self.a["department"], self.o["division"])

    def test_rejects_wrong_parent_type(self):
        self.client.force_authenticate(self.admin)
        res = self.move(self.a["department"], self.a["branch"])
        self.assertEqual(res.status_code, 400)

    def test_holding_cannot_move(self):
        with self.assertRaises(MoveNotAllowed):
            move_node(self.a["holding"], self.a["subsidiary"])

    def test_moving_to_current_parent_is_a_no_op(self):
        self.client.force_authenticate(self.admin)
        before = self.fresh(self.a["department"]).path
        self.assertEqual(self.move(self.a["department"], self.a["division"]).status_code, 200)
        self.assertEqual(self.fresh(self.a["department"]).path, before)

    def test_only_tenant_admins_can_move(self):
        self.client.force_authenticate(self.member)
        self.assertEqual(self.move(self.a["department"], self.div2).status_code, 403)

    def test_cannot_move_another_tenants_node(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post(f"/api/nodes/{self.o['department'].id}/move/",
                               {"new_parent": str(self.div2.id)}, format="json")
        self.assertEqual(res.status_code, 404)

    def test_missing_new_parent_is_400(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post(f"/api/nodes/{self.a['department'].id}/move/", {}, format="json")
        self.assertEqual(res.status_code, 400)
