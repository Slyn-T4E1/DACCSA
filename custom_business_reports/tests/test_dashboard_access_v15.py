# -*- coding: utf-8 -*-
"""Pruebas de 19.0.15.0.0: quién puede ver cada tablero (usuarios y grupos)."""
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestDashboardAccessV15(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users']
        internal = cls.env.ref('base.group_user')
        cls.ana = Users.create({'name': 'CCR Ana', 'login': 'ccr_ana', 'group_ids': [(6, 0, internal.ids)]})
        cls.beto = Users.create({'name': 'CCR Beto', 'login': 'ccr_beto', 'group_ids': [(6, 0, internal.ids)]})
        cls.dashboard = cls.env['business.dashboard'].create({'name': 'CCR Tablero privado'})

    def _names(self, user):
        return [d['name'] for d in self.env['business.dashboard'].with_user(user).get_dashboard_list()]

    def test_without_users_or_groups_everybody_sees_it(self):
        self.assertIn('CCR Tablero privado', self._names(self.ana))
        self.assertIn('CCR Tablero privado', self._names(self.beto))
        self.assertEqual(self.dashboard.access_summary, 'Todos los usuarios internos')
        self.assertIn(self.ana, self.dashboard.viewer_ids)

    def test_only_selected_users(self):
        self.dashboard.user_ids = self.ana
        self.assertIn('CCR Tablero privado', self._names(self.ana))
        self.assertNotIn('CCR Tablero privado', self._names(self.beto))
        self.dashboard.with_user(self.ana).get_dashboard_data({})
        with self.assertRaises(AccessError):
            self.dashboard.with_user(self.beto).get_dashboard_data({})
        with self.assertRaises(AccessError):
            self.dashboard.with_user(self.beto).export_xlsx({})
        self.assertIn(self.ana, self.dashboard.viewer_ids)
        self.assertNotIn(self.beto, self.dashboard.viewer_ids)
        self.assertTrue(self.dashboard.access_summary.startswith('Restringido'))

    def test_users_and_groups_add_up(self):
        salesman = self.env.ref('sales_team.group_sale_salesman')
        self.beto.group_ids = [(4, salesman.id)]
        self.dashboard.write({'user_ids': [(6, 0, self.ana.ids)], 'group_ids': [(6, 0, salesman.ids)]})
        self.assertIn('CCR Tablero privado', self._names(self.ana))
        self.assertIn('CCR Tablero privado', self._names(self.beto))
        self.assertIn(self.beto, self.dashboard.viewer_ids)

    def test_dashboard_manager_sees_everything(self):
        self.dashboard.user_ids = self.ana
        self.beto.group_ids = [(4, self.env.ref('custom_business_reports.group_dashboard_manager').id)]
        self.assertIn('CCR Tablero privado', self._names(self.beto))
        self.assertIn(self.beto, self.dashboard.viewer_ids)

    def test_existing_dashboards_keep_their_groups(self):
        week = self.env.ref('custom_business_reports.dashboard_week_report')
        self.assertTrue(week.group_ids)
        self.assertFalse(week.user_ids)
