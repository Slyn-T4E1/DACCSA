# -*- coding: utf-8 -*-
"""Migración 19.0.14.0.0: observaciones de Dirección del 01/12/2026 al tablero
"Reporte semanal Dirección" (ver _upgrade_week_report_v14): valores completos y
siempre a la vista en todas las gráficas, costo por partida con planeado, real y
desviación, y margen operativo NeoData por semana en $ y % con el % margen plan.
El campo "Margen plan ($)" de los proyectos se calcula solo al actualizar."""
from odoo import SUPERUSER_ID, api

from odoo.addons.custom_business_reports.dashboard_defaults import _upgrade_week_report_v14


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    _upgrade_week_report_v14(env)
