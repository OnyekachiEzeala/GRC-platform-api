import base64

from rest_framework.test import APIClient, APITestCase

from grc.models import OrgNode, Tenant, User
from grc.tests.factories import make_tree


def basic(username, password):
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


class AccessTests(APITestCase):
    def setUp(self):
        self.apex = Tenant.objects.create(name="Apex")
        self.other = Tenant.objects.create(name="Other Co")
        self.o = make_tree(self.other, "other")
        self.admin = User.objects.create_user("adm", "adm@x.com", "pw", tenant=self.apex, is_super_admin=True)
        self.member = User.objects.create_user("mem", "mem@x.com", "pw", tenant=self.apex)
        self.platform = User.objects.create_superuser("root", "r@x.com", "pw")

    def post_node(self, **body):
        return self.client.post("/api/nodes/", body, format="json")

    def build_apex(self):
        self.client.force_authenticate(self.admin)
        h = self.post_node(name="Apex Holding Group", type="holding").json()
        s = self.post_node(name="Apex Bank", type="subsidiary", parent=h["id"]).json()
        return h, s

    # ---- creating nodes
    def test_admin_builds_tree_and_tenant_is_forced(self):
        h, s = self.build_apex()
        node = OrgNode.objects.get(pk=s["id"])
        self.assertEqual(node.tenant_id, self.apex.id)
        self.assertEqual(node.path, f"{OrgNode.objects.get(pk=h['id']).path}{node.id}/")

    def test_second_holding_rejected(self):
        self.build_apex()
        self.assertEqual(self.post_node(name="Again", type="holding").status_code, 400)

    def test_wrong_parent_type_rejected(self):
        h, _ = self.build_apex()
        self.assertEqual(self.post_node(name="B", type="branch", parent=h["id"]).status_code, 400)

    def test_parent_in_other_tenant_rejected(self):
        self.client.force_authenticate(self.admin)
        res = self.post_node(name="x", type="subsidiary", parent=str(self.o["holding"].id))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(OrgNode.objects.filter(tenant=self.apex).count(), 0)

    # ---- editing nodes
    def test_admin_can_rename_but_not_restructure(self):
        h, s = self.build_apex()
        res = self.client.patch(f"/api/nodes/{s['id']}/", {"name": "Apex Bank Ltd", "type": "unit"}, format="json")
        self.assertEqual(res.status_code, 200)
        node = OrgNode.objects.get(pk=s["id"])
        self.assertEqual((node.name, node.type), ("Apex Bank Ltd", "subsidiary"))

    def test_admin_cannot_touch_other_tenants_node(self):
        self.client.force_authenticate(self.admin)
        url = f"/api/nodes/{self.o['division'].id}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"name": "hacked"}, format="json").status_code, 404)

    # ---- regular users are read-only
    def test_member_can_read_but_not_write(self):
        h, s = self.build_apex()
        self.client.force_authenticate(self.member)
        self.assertEqual(len(self.client.get("/api/nodes/").json()), 2)
        self.assertEqual(self.client.get(f"/api/nodes/{h['id']}/tree/").status_code, 200)
        self.assertEqual(self.client.get(f"/api/nodes/{s['id']}/").status_code, 200)
        self.assertEqual(self.post_node(name="N", type="subsidiary", parent=h["id"]).status_code, 403)
        self.assertEqual(self.client.patch(f"/api/nodes/{s['id']}/", {"name": "x"}, format="json").status_code, 403)
        move = self.client.post(f"/api/nodes/{s['id']}/move/", {"new_parent": h["id"]}, format="json")
        self.assertEqual(move.status_code, 403)

    def test_member_sees_nothing_of_other_tenant(self):
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get("/api/nodes/").json(), [])
        self.assertEqual(self.client.get(f"/api/nodes/{self.o['holding'].id}/tree/").status_code, 404)

    def test_unauthenticated_rejected(self):
        self.assertIn(self.client.get("/api/nodes/").status_code, (401, 403))
        self.assertIn(self.post_node(name="x", type="holding").status_code, (401, 403))

    # ---- creating users
    def test_admin_creates_member_in_own_tenant(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/users/", {"username": "newbie", "email": "n@x.com",
                                               "password": "S3cure-pass-77"}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertNotIn("password", res.json())
        user = User.objects.get(username="newbie")
        self.assertEqual((user.tenant_id, user.is_super_admin, user.is_superuser, user.is_staff),
                         (self.apex.id, False, False, False))

    def test_admin_cannot_create_user_in_other_tenant(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post("/api/users/", {"username": "evil", "email": "e@x.com", "password": "S3cure-pass-77",
                                               "tenant": str(self.other.id)}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertFalse(User.objects.filter(username="evil").exists())

    def test_member_cannot_create_users(self):
        self.client.force_authenticate(self.member)
        res = self.client.post("/api/users/", {"username": "x", "email": "x@x.com", "password": "S3cure-pass-77"},
                               format="json")
        self.assertEqual(res.status_code, 403)

    def test_platform_superuser_must_name_a_tenant(self):
        self.client.force_authenticate(self.platform)
        body = {"username": "boss", "email": "b@x.com", "password": "S3cure-pass-77", "is_super_admin": True}
        self.assertEqual(self.client.post("/api/users/", body, format="json").status_code, 400)
        body["tenant"] = str(self.apex.id)
        self.assertEqual(self.client.post("/api/users/", body, format="json").status_code, 201)

    def test_weak_password_and_duplicate_email_rejected(self):
        self.client.force_authenticate(self.admin)
        weak = self.client.post("/api/users/", {"username": "w", "email": "w@x.com", "password": "123"}, format="json")
        self.assertEqual(weak.status_code, 400)
        dup = self.client.post("/api/users/", {"username": "d", "email": "mem@x.com",
                                               "password": "S3cure-pass-77"}, format="json")
        self.assertEqual(dup.status_code, 400)

    # ---- the whole flow, using real logins
    def test_end_to_end_with_basic_auth(self):
        admin = APIClient(); admin.credentials(HTTP_AUTHORIZATION=basic("adm", "pw"))
        h = admin.post("/api/nodes/", {"name": "Group", "type": "holding"}, format="json").json()
        admin.post("/api/users/", {"username": "viewer", "email": "v@x.com", "password": "S3cure-pass-77"},
                   format="json")
        viewer = APIClient(); viewer.credentials(HTTP_AUTHORIZATION=basic("viewer", "S3cure-pass-77"))
        self.assertEqual(viewer.get(f"/api/nodes/{h['id']}/tree/").status_code, 200)
        self.assertEqual(viewer.post("/api/nodes/", {"name": "Z", "type": "subsidiary", "parent": h["id"]},
                                     format="json").status_code, 403)


class MeEndpointTests(APITestCase):
    def setUp(self):
        self.apex = Tenant.objects.create(name="Apex")
        self.admin = User.objects.create_user("adm", "adm@x.com", "pw", tenant=self.apex, is_super_admin=True)
        self.member = User.objects.create_user("mem", "mem@x.com", "pw", tenant=self.apex)
        self.platform = User.objects.create_superuser("root", "r@x.com", "pw")

    def me(self, user):
        self.client.force_authenticate(user)
        return self.client.get("/api/me/").json()

    def test_roles_and_tenant(self):
        d = self.me(self.admin)
        self.assertEqual((d["role"], d["can_edit_tree"], d["tenant"]["name"]), ("tenant_admin", True, "Apex"))
        d = self.me(self.member)
        self.assertEqual((d["role"], d["can_edit_tree"]), ("member", False))
        d = self.me(self.platform)
        self.assertEqual((d["role"], d["tenant"]), ("platform_admin", None))

    def test_no_sensitive_fields(self):
        d = self.me(self.admin)
        for key in ("password", "is_superuser", "is_staff", "last_login"):
            self.assertNotIn(key, d)

    def test_requires_login(self):
        self.assertIn(self.client.get("/api/me/").status_code, (401, 403))
