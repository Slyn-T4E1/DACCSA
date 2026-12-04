# -*- coding: utf-8 -*-
"""Migración 19.0.13.0.0: Ganado arriba en "Ganados y perdidos por mes de cierre",
prospección por último movimiento, ventas por cliente y cancelados por fecha de
cancelación (ver _upgrade_v13). La tabla de series se crea sola al actualizar."""
from odoo import SUPERUSER_ID, api

from odoo.addons.custom_business_reports.dashboard_defaults import _upgrade_v13


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    _upgrade_v13(env)
