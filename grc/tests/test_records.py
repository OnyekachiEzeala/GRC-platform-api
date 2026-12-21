from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from rest_framework.test import APIClient, APITestCase

from grc.models import Record, Tenant, User
from grc.tests.factories import make_tree


class RecordRuleTests(APITestCase):
    def setUp(self):
        self.apex = Tenant.objects.create(name="Apex")
        self.other = Tenant.objects.create(name="Other Co")
        self.a = make_tree(self.apex, "apex")
        self.o = make_tree(self.other, "other")
        self.admin = User.objects.create_user("adm", "adm@x.com", "pw", tenant=self.apex, is_super_admin=True)
        self.member = User.objects.create_user("mem", "mem@x.com", "pw", tenant=self.apex)
        self.client.force_authenticate(self.admin)

    def create(self, **body):
        return self.client.post("/api/records/", body, format="json")

    # ---- exactly one node
    def test_record_on_one_node_is_created_with_tenant_and_creator(self):
        res = self.create(category="risks", title="Slippery stairs", node=str(self.a["unit"].id))
        self.assertEqual(res.status_code, 201)
        rec = Record.objects.get(pk=res.json()["id"])
        self.assertEqual((rec.node_id, rec.tenant_id, rec.created_by_id),
                         (self.a["unit"].id, self.apex.id, self.admin.id))

    def test_zero_nodes_rejected(self):
        self.assertEqual(self.create(category="risks", title="x").status_code, 400)
        self.assertEqual(self.create(category="risks", title="x", node=None).status_code, 400)
        self.assertEqual(Record.objects.count(), 0)

    def test_two_nodes_not_possible(self):
        # The API takes one "node" value. A list is not a valid node reference.
        res = self.create(category="risks", title="x",
                          node=[str(self.a["unit"].id), str(self.a["division"].id)])
        self.assertEqual(res.status_code, 400)

    def test_database_refuses_a_record_without_a_node(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Record.objects.bulk_create([Record(tenant=self.apex, category="risks", title="x")])

    def test_node_in_other_tenant_rejected(self):
        res = self.create(category="risks", title="x", node=str(self.o["unit"].id))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(Record.objects.count(), 0)

    def test_invalid_category_rejected(self):
        self.assertEqual(self.create(category="gossip", title="x", node=str(self.a["unit"].id)).status_code, 400)

    def test_node_with_records_cannot_be_deleted(self):
        Record.objects.create(node=self.a["unit"], category="risks", title="x")
        with self.assertRaises(ProtectedError):
            self.a["unit"].delete()

    # ---- reassigning keeps exactly one node
    def test_record_can_be_reassigned_within_tenant_only(self):
        rec = Record.objects.create(node=self.a["unit"], category="risks", title="x")
        ok = self.client.patch(f"/api/records/{rec.id}/", {"node": str(self.a["division"].id)}, format="json")
        self.assertEqual(ok.status_code, 200)
        bad = self.client.patch(f"/api/records/{rec.id}/", {"node": str(self.o["unit"].id)}, format="json")
        self.assertEqual(bad.status_code, 400)
        rec.refresh_from_db()
        self.assertEqual((rec.node_id, rec.tenant_id), (self.a["division"].id, self.apex.id))

    def test_record_cannot_be_detached_by_patch(self):
        rec = Record.objects.create(node=self.a["unit"], category="risks", title="x")
        res = self.client.patch(f"/api/records/{rec.id}/", {"node": None}, format="json")
        self.assertEqual(res.status_code, 400)

    # ---- reading
    def test_list_by_node_includes_descendants_and_filters_category(self):
        Record.objects.create(node=self.a["division"], category="risks", title="r-div")
        Record.objects.create(node=self.a["unit"], category="controls", title="c-unit")
        Record.objects.create(node=self.a["branch"], category="risks", title="r-branch")
        Record.objects.create(node=self.o["unit"], category="risks", title="other-co")
        self.client.force_authenticate(self.member)
        titles = lambda url: sorted(r["title"] for r in self.client.get(url).json())
        self.assertEqual(titles("/api/records/"), ["c-unit", "r-branch", "r-div"])
        self.assertEqual(titles(f"/api/records/?node={self.a['division'].id}"), ["c-unit", "r-div"])
        self.assertEqual(titles(f"/api/records/?node={self.a['division'].id}&category=risks"), ["r-div"])
        self.assertEqual(titles(f"/api/records/?node={self.o['division'].id}"), [])
        self.assertEqual(titles("/api/records/?node=not-a-uuid"), [])

    def test_regular_user_can_create_and_edit_own_record(self):
        self.client.force_authenticate(self.member)
        res = self.create(category="risks", title="Spotted by a member", node=str(self.a["unit"].id))
        self.assertEqual(res.status_code, 201)
        rec = Record.objects.get(pk=res.json()["id"])
        self.assertEqual((rec.created_by_id, rec.tenant_id), (self.member.id, self.apex.id))
        res = self.client.patch(f"/api/records/{rec.id}/", {"title": "Edited"}, format="json")
        self.assertEqual(res.status_code, 200)
        rec.refresh_from_db()
        self.assertEqual(rec.title, "Edited")

    def test_regular_user_cannot_edit_someone_elses_record(self):
        other_member = User.objects.create_user("mem2", "mem2@x.com", "pw", tenant=self.apex)
        by_admin = Record.objects.create(node=self.a["unit"], category="risks", title="admin's", created_by=self.admin)
        by_other = Record.objects.create(node=self.a["unit"], category="risks", title="mem2's", created_by=other_member)
        orphan = Record.objects.create(node=self.a["unit"], category="risks", title="no creator")
        self.client.force_authenticate(self.member)
        for rec in (by_admin, by_other, orphan):
            res = self.client.patch(f"/api/records/{rec.id}/", {"title": "hacked"}, format="json")
            self.assertEqual(res.status_code, 403, rec.title)
            rec.refresh_from_db()
            self.assertNotEqual(rec.title, "hacked")
        self.assertEqual(self.client.get(f"/api/records/{by_other.id}/").status_code, 200)

    def test_regular_user_cannot_move_even_own_record(self):
        self.client.force_authenticate(self.member)
        rec = Record.objects.create(node=self.a["unit"], category="risks", title="mine", created_by=self.member)
        res = self.client.patch(f"/api/records/{rec.id}/", {"node": str(self.a["division"].id)}, format="json")
        self.assertEqual(res.status_code, 403)
        rec.refresh_from_db()
        self.assertEqual(rec.node_id, self.a["unit"].id)
        # sending the node it already has is not a move
        same = self.client.patch(f"/api/records/{rec.id}/",
                                 {"title": "renamed", "node": str(self.a["unit"].id)}, format="json")
        self.assertEqual(same.status_code, 200)

    def test_admin_can_edit_and_move_anyones_record(self):
        rec = Record.objects.create(node=self.a["unit"], category="risks", title="mine", created_by=self.member)
        res = self.client.patch(f"/api/records/{rec.id}/",
                                {"title": "fixed by admin", "node": str(self.a["division"].id)}, format="json")
        self.assertEqual(res.status_code, 200)
        rec.refresh_from_db()
        self.assertEqual((rec.title, rec.node_id, rec.created_by_id),
                         ("fixed by admin", self.a["division"].id, self.member.id))

    def test_regular_user_still_cannot_change_the_tree(self):
        self.client.force_authenticate(self.member)
        res = self.client.post("/api/nodes/", {"name": "N", "type": "subsidiary",
                                               "parent": str(self.a["holding"].id)}, format="json")
        self.assertEqual(res.status_code, 403)
        res = self.client.patch(f"/api/nodes/{self.a['unit'].id}/", {"name": "x"}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_regular_user_cannot_use_other_tenants_nodes_or_records(self):
        theirs = Record.objects.create(node=self.o["unit"], category="risks", title="theirs")
        self.client.force_authenticate(self.member)
        self.assertEqual(self.create(category="risks", title="x", node=str(self.o["unit"].id)).status_code, 400)
        self.assertEqual(self.client.get(f"/api/records/{theirs.id}/").status_code, 404)
        self.assertEqual(self.client.patch(f"/api/records/{theirs.id}/", {"title": "hacked"},
                                           format="json").status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.title, "theirs")

    def test_user_without_tenant_cannot_write_records(self):
        platform = User.objects.create_superuser("root", "r@x.com", "pw")
        self.client.force_authenticate(platform)
        self.assertEqual(self.create(category="risks", title="x", node=str(self.a["unit"].id)).status_code, 403)
        self.assertEqual(self.client.get("/api/records/").status_code, 200)

    def test_unauthenticated_cannot_write(self):
        res = APIClient().post("/api/records/", {"category": "risks", "title": "x",
                                                 "node": str(self.a["unit"].id)}, format="json")
        self.assertIn(res.status_code, (401, 403))
