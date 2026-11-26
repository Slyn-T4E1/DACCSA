# -*- coding: utf-8 -*-
"""Pruebas de 19.0.13.0.0: series configurables, "Otros", ventas por cliente y cancelados."""
from datetime import datetime

from odoo.tests import TransactionCase, tagged

from odoo.addons.custom_business_reports.dashboard_defaults import (
    CANCEL_CHART, CANCEL_LIST_FIELDS, COMMERCIAL, COMMERCIAL_LISTS, OLD_CANCEL_CHART, OLD_CANCEL_LIST_FIELDS,
    _upgrade_v13,
)


@tagged('post_install', '-at_install')
class TestDashboardV13(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.lists = env.ref('custom_business_reports.dashboard_commercial_lists')
        cls.commercial = env.ref('custom_business_reports.dashboard_commercial')
        cls.period = cls.lists.filter_ids.filtered(lambda f: f.filter_type == 'date')
        Partner = env['res.partner']
        cls.clients = [Partner.create({'name': 'CCR Cliente %02d' % i, 'is_company': True}) for i in range(12)]
        won = env['crm.stage'].search([('is_won', '=', True)], limit=1)
        Lead = env['crm.lead']
        for i, partner in enumerate(cls.clients):
            Lead.create({'name': 'CCR venta %s' % i, 'type': 'opportunity', 'partner_id': partner.id,
                         'expected_revenue': 1000 * (i + 1), 'stage_id': won.id,
                         'date_closed': datetime(2031, 3, 1)})
        cls.values = {str(cls.period.id): {'preset': 'custom', 'from': '2031-01-01', 'to': '2031-12-31'}}

    def _widgets(self, dashboard, values=None):
        data = dashboard.get_dashboard_data(values or {})
        self.assertFalse([(w['title'], w['error']) for w in data['widgets'] if w['error']])
        return {w['title']: w for w in data['widgets']}

    def test_sales_by_client(self):
        widgets = self._widgets(self.lists, self.values)
        pie = widgets['Venta por cliente']
        # 10 clientes + "Otros" (los 2 más chicos: 1000 + 2000)
        self.assertEqual(len(pie['labels']), 11)
        self.assertEqual(pie['labels'][-1], 'Otros')
        self.assertEqual(pie['datasets'][0]['data'][0], 12000)
        self.assertEqual(pie['datasets'][0]['data'][-1], 3000)
        self.assertEqual(len(pie['slice_colors']), 11)
        table = widgets['Venta por cliente (tabla)']
        self.assertEqual(len(table['rows']), 12)
        first = [c['value'] for c in table['rows'][0]['cells']]
        self.assertEqual(first[0], 12000)
        self.assertAlmostEqual(first[2], 12000 / 78000)
        # "Otros" abre lo que no se ve en el pastel
        widget = self.lists.widget_ids.filtered(lambda w: w.name == 'Venta por cliente')
        action = widget.get_drilldown_action(self.values, group_key='__others__')
        leads = self.env['crm.lead'].with_context(active_test=False).search(action['domain'])
        self.assertEqual(sorted(leads.mapped('expected_revenue')), [1000, 2000])

    def test_series_order_and_colors(self):
        chart = self.commercial.widget_ids.filtered(lambda w: w.name == 'Ganados y perdidos por mes de cierre')
        self.assertTrue(chart.stack_top_first)
        self.assertEqual(chart.series_ids.mapped('key')[:2], ['ganado_sin_recompra', 'ganado_recompra'])
        values = self.commercial._resolve_filter_values({})
        payload = chart._chart_payload(values)
        self.assertTrue(payload['stack_top_first'])
        # Cambiar orden, color, etiqueta y ocultar una serie, sin código
        ganado = chart.series_ids.filtered(lambda s: s.key == 'ganado_sin_recompra')
        ganado.write({'sequence': 999, 'color': '#000000', 'name': 'Ganado nuevo'})
        chart.series_ids.filtered(lambda s: s.key == 'perdido_recompra').hidden = True
        keys = chart._apply_series(['ganado_sin_recompra', 'ganado_recompra', 'perdido_sin_recompra',
                                    'perdido_recompra', 'ganado_otro'],
                                   {k: k for k in ['ganado_sin_recompra', 'ganado_recompra', 'perdido_sin_recompra',
                                                   'perdido_recompra', 'ganado_otro']})
        self.assertEqual([k for k, _l, _c in keys],
                         ['ganado_recompra', 'ganado_otro', 'perdido_sin_recompra', 'ganado_sin_recompra'])
        self.assertEqual(keys[3][1:], ('Ganado nuevo', '#000000'))
        # Cargar series agrega las que falten sin duplicar
        chart.action_load_series()
        chart.action_load_series()
        self.assertEqual(len(chart.series_ids), len(set(chart.series_ids.mapped('key'))))

    def test_prospecting_last_move_and_cancelled(self):
        widgets = self._widgets(self.commercial)
        self.assertIn('Prospección Sin recompra por etapa (último movimiento)', widgets)
        widgets = self._widgets(self.lists)
        self.assertIn(CANCEL_CHART.split(' (')[0], ' '.join(widgets))
        cancel_list = self.lists.widget_ids.filtered(lambda w: w.name == 'Cancelados por monto')
        self.assertIn('date_closed:Cancelado el', cancel_list.list_fields)
        self.assertEqual(set(cancel_list.filter_map_ids.mapped('field_path')), {'date_closed'})

    def test_upgrade_v13(self):
        """La migración deja los tableros anteriores como los de fábrica nuevos sin duplicar."""
        Fields = self.env['ir.model.fields']
        new_names = [w['name'] for spec in (COMMERCIAL, COMMERCIAL_LISTS) for w in spec['widgets']
                     if w.get('since') == '19.0.13.0.0']
        (self.lists.widget_ids | self.commercial.widget_ids).filtered(lambda w: w.name in new_names).unlink()
        chart = self.lists.widget_ids.filtered(lambda w: w.name == CANCEL_CHART)
        chart.write({'name': OLD_CANCEL_CHART, 'groupby_field_id': Fields._get('crm.lead', 'create_date').id})
        cancel = self.lists.widget_ids.filtered(lambda w: (w.code or '').startswith('cancelados')
                                                or w.name in (OLD_CANCEL_CHART, 'Cancelados por monto'))
        cancel.filter_map_ids.write({'field_path': 'create_date'})
        cancel_list = self.lists.widget_ids.filtered(lambda w: w.name == 'Cancelados por monto')
        cancel_list.list_fields = OLD_CANCEL_LIST_FIELDS
        close = self.commercial.widget_ids.filtered(lambda w: w.name == 'Ganados y perdidos por mes de cierre')
        close.series_ids.unlink()
        close.stack_top_first = False
        added = _upgrade_v13(self.env)
        self.assertEqual(len(added), len(new_names))
        self.assertFalse(_upgrade_v13(self.env), 'No se duplica')
        self.assertEqual(chart.name, CANCEL_CHART)
        self.assertEqual(chart.groupby_field_id.name, 'date_closed')
        self.assertEqual(cancel_list.list_fields, CANCEL_LIST_FIELDS)
        self.assertEqual(set(cancel.filter_map_ids.mapped('field_path')), {'date_closed'})
        self.assertTrue(close.stack_top_first)
        self.assertEqual(len(close.series_ids), 6)
