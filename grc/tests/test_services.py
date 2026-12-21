from django.test import TestCase

from grc.models import Tenant
from grc.services import NodeNotAllowed, create_node
from grc.tests.factories import make_tree


class CreateNodeTests(TestCase):
    def setUp(self):
        self.apex = Tenant.objects.create(name="Apex")
        self.other = Tenant.objects.create(name="Other Co")
        self.other_tree = make_tree(self.other, "other")

    def test_builds_the_tree_and_the_path(self):
        holding = create_node(tenant=self.apex, node_type="holding", name="Apex")
        bank = create_node(tenant=self.apex, node_type="subsidiary", name="Bank", parent=holding)
        self.assertEqual(bank.tenant_id, self.apex.id)
        self.assertEqual(bank.path, f"{holding.path}{bank.id}/")

    def test_second_holding_rejected(self):
        create_node(tenant=self.apex, node_type="holding", name="Apex")
        with self.assertRaisesMessage(NodeNotAllowed, "already has a holding"):
            create_node(tenant=self.apex, node_type="holding", name="Again")

    def test_wrong_parent_type_rejected(self):
        holding = create_node(tenant=self.apex, node_type="holding", name="Apex")
        with self.assertRaisesMessage(NodeNotAllowed, "Invalid parent"):
            create_node(tenant=self.apex, node_type="branch", name="B", parent=holding)

    def test_parent_from_another_tenant_rejected(self):
        with self.assertRaisesMessage(NodeNotAllowed, "another tenant"):
            create_node(tenant=self.apex, node_type="subsidiary", name="S",
                        parent=self.other_tree["holding"])

    def test_non_holding_without_parent_rejected(self):
        with self.assertRaises(NodeNotAllowed):
            create_node(tenant=self.apex, node_type="subsidiary", name="S")
