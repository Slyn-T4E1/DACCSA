# -*- coding: utf-8 -*-
"""Pruebas de 19.0.14.0.0: observaciones de Dirección del 01/12/2026.

1. Valores completos y siempre a la vista en las gráficas del Reporte semanal Dirección.
2. Costo por partida: líneas de planeado y real, barras de desviación (suma de proyectos).
3. Margen operativo NeoData por semana en $ y %, con el % margen plan ponderado por la venta.
"""
import io
import zipfile
from datetime import date

from odoo.tests import tagged

from odoo.addons.custom_business_reports.dashboard_defaults import (
    COST_BY_PARTIDA, OLD_COST_BY_PARTIDA, PARTIDA, WEEK_REPORT, _upgrade_week_report_v14,
)
from odoo.addons.custom_business_reports.models import report_charts
from odoo.addons.custom_business_reports.tests.test_week_report import WeekReportCase

MARGIN = 'Margen operativo NeoData por semana'


@tagged('post_install', '-at_install')
class TestWeekDashboardV14(WeekReportCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        # Segundo proyecto sin apuntes (costo real 0) para probar la suma y la ponderación
        cls.analytic2 = env['account.analytic.account'].create({
            'name': 'CCR Nave', 'plan_id': cls.analytic.plan_id.id})
        Week, Line = env['business.report.week'], env['business.report.week.project']
        cls.week1 = Week.create({'date': date(2026, 4, 30)})
        line1 = Line.create({'week_id': cls.week1.id, 'analytic_account_id': cls.analytic.id})
        cls.week1.action_start_capture()
        line1.write({'neodata_sale': 3000, 'planned_margin_pct': 0.10})
        line1.partida_line_ids.filtered(lambda p: p.partida == 'materiales').planned_amount = 2000
        cls.week1.action_close()
        cls.week2 = Week.create({'date': date(2026, 6, 30)})
        cls.week2.action_start_capture()
        cls.line2 = cls.week2.project_line_ids
        cls.line2.write({'neodata_sale': 5000, 'planned_margin_pct': 0.20})
        cls.line2.partida_line_ids.filtered(lambda p: p.partida == 'materiales').planned_amount = 1200
        cls.line3 = Line.create({'week_id': cls.week2.id, 'analytic_account_id': cls.analytic2.id})
        cls.line3.write({'neodata_sale': 1000, 'planned_margin_pct': 0.50})
        cls.line3.partida_line_ids.filtered(lambda p: p.partida == 'materiales').planned_amount = 300
        cls.week2.action_close()
        cls.dashboard = env.ref('custom_business_reports.dashboard_week_report')
        cls.semana = cls.dashboard.filter_ids.filtered(lambda f: f.field_name == 'week_id')
        cls.proyecto = cls.dashboard.filter_ids.filtered(lambda f: f.field_name == 'analytic_account_id')

    def _widgets(self, accounts=None, week=None):
        accounts = accounts or (self.analytic | self.analytic2)
        values = {str(self.semana.id): [(week or self.week2).id], str(self.proyecto.id): accounts.ids}
        data = self.dashboard.get_dashboard_data(values)
        self.assertFalse([(w['title'], w['error']) for w in data['widgets'] if w['error']])
        return {w['title']: w for w in data['widgets']}

    @staticmethod
    def _series(chart):
        return {d['label']: d for d in chart['datasets']}

    def test_planned_margin_amount(self):
        self.assertAlmostEqual(self.line2.planned_margin_amount, 1000.0)     # 20 % × 5000
        self.assertAlmostEqual(self.line3.planned_margin_amount, 500.0)      # 50 % × 1000

    def test_values_always_visible_and_full(self):
        """Observación 1: todas las gráficas con números y sin abreviar."""
        charts = [w for w in self._widgets().values() if w['type'] == 'chart']
        self.assertTrue(charts)
        for chart in charts:
            self.assertTrue(chart['show_values'], chart['title'])
            self.assertFalse(chart['abbreviate'], chart['title'])

    def test_cost_by_partida(self):
        """Observación 2: planeado y real como líneas y desviación en barras, por partida."""
        widgets = self._widgets()
        self.assertNotIn(OLD_COST_BY_PARTIDA, widgets)
        chart = widgets[COST_BY_PARTIDA]
        self.assertEqual([d['label'] for d in chart['datasets']], ['Desviación', 'Planeado', 'Real'])
        series = self._series(chart)
        self.assertEqual(series['Desviación']['color_mode'], 'sign')
        self.assertFalse(series['Desviación']['series_type'])
        self.assertEqual((series['Planeado']['series_type'], series['Real']['series_type']), ('line', 'line'))
        self.assertEqual(len(chart['keys']), 5, 'Una categoría por partida de costo')
        i = chart['keys'].index('materiales')
        # Suma de los dos proyectos: planeado 1200 + 300, real 1500 + 0
        self.assertEqual(series['Planeado']['data'][i], 1500)
        self.assertEqual(series['Real']['data'][i], 1500)
        self.assertEqual(series['Desviación']['data'][i], 0)
        # Un proyecto: queda como la gráfica de ejemplo de ese proyecto
        series = self._series(self._widgets(self.analytic)[COST_BY_PARTIDA])
        self.assertEqual((series['Planeado']['data'][i], series['Real']['data'][i],
                          series['Desviación']['data'][i]), (1200, 1500, -300))

    def test_margin_by_week(self):
        """Observación 3: margen en $ (barras), % real y % plan ponderados (eje derecho)."""
        chart = self._widgets()[MARGIN]
        self.assertEqual([d['label'] for d in chart['datasets']],
                         ['Margen operativo NeoData', '% Margen Real', '% Margen Plan'])
        self.assertTrue(chart['legend'])
        self.assertEqual(chart['right_format'], 'percent')
        series = self._series(chart)
        self.assertEqual([series[name]['right_axis'] for name in ('% Margen Real', '% Margen Plan')], [True, True])
        self.assertEqual(series['% Margen Real']['series_type'], 'line')
        # Semana 1 (solo Patio): margen 3000 − 1000; % real 2000 / 3000; % plan 10 %
        # Semana 2 (Patio + Nave): margen (5000 − 1500) + (1000 − 0) = 4500; % real 4500 / 6000;
        # % plan ponderado (20 % × 5000 + 50 % × 1000) / 6000 = 25 %
        self.assertEqual(series['Margen operativo NeoData']['data'], [2000, 4500])
        for got, expected in zip(series['% Margen Real']['data'], [2000 / 3000, 0.75]):
            self.assertAlmostEqual(got, expected)
        for got, expected in zip(series['% Margen Plan']['data'], [0.10, 0.25]):
            self.assertAlmostEqual(got, expected)
        # Un proyecto: su % real es el % margen NeoData de cada semana
        series = self._series(self._widgets(self.analytic)[MARGIN])
        self.assertAlmostEqual(series['% Margen Real']['data'][-1], self.line2.neodata_margin_pct)
        self.assertAlmostEqual(series['% Margen Plan']['data'][-1], 0.20)

    def test_upgrade_v14(self):
        """La migración convierte las gráficas de fábrica anteriores sin duplicar."""
        Widget = self.env['business.dashboard.widget']
        Fields = self.env['ir.model.fields']
        self.dashboard.widget_ids.filtered(lambda w: w.name == COST_BY_PARTIDA).unlink()
        old = Widget.create({
            'dashboard_id': self.dashboard.id, 'name': OLD_COST_BY_PARTIDA, 'widget_type': 'chart',
            'chart_type': 'bar_stacked', 'model_id': self.env['ir.model']._get_id(PARTIDA), 'width': '6',
            'sequence': 225, 'groupby_field_id': Fields._get(PARTIDA, 'analytic_account_id').id,
            'groupby2_field_id': Fields._get(PARTIDA, 'partida').id,
            'measure_ids': [(0, 0, {'name': 'Real (Odoo)', 'code': 'real', 'aggregate': 'sum',
                                    'field_id': Fields._get(PARTIDA, 'real_amount').id})],
        })
        margin = self.dashboard.widget_ids.filtered(lambda w: w.name == MARGIN)
        margin.measure_ids.unlink()
        margin.write({'show_legend': False, 'measure_ids': [(0, 0, {
            'name': 'Margen NeoData', 'code': 'margen', 'aggregate': 'sum', 'color_mode': 'sign',
            'field_id': Fields._get('business.report.week.project', 'neodata_margin').id})]})
        self.dashboard.widget_ids.filtered(lambda w: w.widget_type == 'chart').write(
            {'show_values': False, 'abbreviate': True})
        balance = self.dashboard.widget_ids.filtered(lambda w: w.name == 'Balance de costos por partida')
        balance.width = '4'
        self.assertFalse(_upgrade_week_report_v14(self.env), 'Se convierte, no se agrega otra')
        self.assertEqual(balance.width, '12')
        self.assertEqual(old.name, COST_BY_PARTIDA)
        self.assertEqual((old.groupby_field_id.name, old.groupby2_field_id, old.sequence), ('partida', Fields, 225))
        self.assertEqual(old.measure_ids.mapped('code'), ['desviacion', 'planeado', 'real'])
        self.assertEqual(margin.measure_ids.mapped('code'), ['margen', 'venta', 'plan', 'pct_real', 'pct_plan'])
        self.assertFalse(_upgrade_week_report_v14(self.env))
        self.assertEqual(len(margin.measure_ids), 5, 'No se duplican las medidas')
        self.dashboard.invalidate_recordset(['widget_ids'])
        self.test_values_always_visible_and_full()
        self.test_margin_by_week()

    def test_upgrade_v14_respects_changed_margin(self):
        """Si alguien ya cambió las medidas de la gráfica de margen, no se pisa."""
        margin = self.dashboard.widget_ids.filtered(lambda w: w.name == MARGIN)
        margin.measure_ids.filtered(lambda m: m.code == 'pct_plan').unlink()
        _upgrade_week_report_v14(self.env)
        self.assertNotIn('pct_plan', margin.measure_ids.mapped('code'))

    def test_new_dashboard_has_all_factory_items(self):
        widgets = self._widgets()
        for item in WEEK_REPORT['widgets']:
            if not item.get('hidden') and item['type'] != 'kpi':
                self.assertIn(item['name'], widgets)

    def test_pdf_charts(self):
        """PDF: costos y margen como gráficas combinadas con números completos."""
        values = self.env['report.custom_business_reports.report_week_direction']._get_report_values(
            self.week2.ids, {})
        project = next(p for p in values['reports'][0]['projects'] if p['line'] == self.line2)
        cost = str(project['cost_chart'])
        self.assertIn('Desviación', cost)
        self.assertIn('$1,200', cost)           # planeado de materiales, completo
        self.assertIn('-$300', cost)            # desviación en rojo
        self.assertIn(report_charts.SIGN_RED, cost)
        margin = str(project['margin_chart'])
        self.assertIn('% Margen Plan', margin)
        self.assertIn('20.00 %', margin)
        self.assertIn('$3,500', margin)          # 5000 − 1500
        html, _fmt = self.env['ir.actions.report']._render_qweb_html(
            'custom_business_reports.action_report_week_direction', self.week2.ids)
        self.assertIn('% Margen Real', html.decode())

    def test_chart_helpers(self):
        self.assertEqual(report_charts._scale(-1005854, 25992312 * 1.08), (-5e6, 30e6, 5e6))
        svg = str(report_charts.bar_chart(['A', 'B'], [('X', '#000', [14242083.67, 15247938.0])]))
        self.assertIn('$14,242,084', svg)
        self.assertNotIn(' M</text><text', svg.split('</line>')[-1])

    def test_export_xlsx_combined_chart(self):
        """Excel: barras + líneas en la misma gráfica, eje derecho y números sobre las barras."""
        self.dashboard.export_xlsx({str(self.semana.id): [self.week2.id]})
        attachment = self.env['ir.attachment'].sudo().search([('res_model', '=', 'business.dashboard'),
                                                              ('res_id', '=', self.dashboard.id)], limit=1)
        with zipfile.ZipFile(io.BytesIO(attachment.raw)) as book:
            charts = [book.read(n).decode() for n in book.namelist() if n.startswith('xl/charts/chart')]
        combined = [xml for xml in charts if '<c:barChart>' in xml and '<c:lineChart>' in xml]
        self.assertGreaterEqual(len(combined), 2, 'Costo por partida y margen por semana')
        self.assertTrue(all('<c:dLbls>' in xml for xml in charts), 'Números en todas las gráficas')
        self.assertTrue(any(xml.count('<c:valAx>') == 2 for xml in combined), 'Eje derecho del %')
