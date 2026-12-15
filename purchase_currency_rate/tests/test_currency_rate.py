# -*- coding: utf-8 -*-
"""Unit tests for the currency-rate helpers on purchase orders.

Only the utility fields live here; the `_get_conversion_rate` override
belongs to noyon_purchase and is covered in that module's tests.

Covers:
  - currencies_are_different is False for a company-currency PO
  - currencies_are_different is True for a foreign-currency PO
  - the flag reacts to a currency change
"""
import unittest

from odoo import Command, fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestPurchaseCurrencyRate(TransactionCase):

    @classmethod
    def setUpClass(cls):
        """Build an active foreign currency with a pinned rate.

        The currency must be ACTIVE: Odoo drops the value of a relation
        pointing at an archived record when it checks inverted create rules,
        which leaves currency_id null and fails the not-null constraint. A bare
        database ships only the company currency active, so activate one
        explicitly instead of relying on a search hitting an archived record.
        """
        super().setUpClass()
        cls.company = cls.env.company
        cls.company_currency = cls.company.currency_id
        cls.foreign_currency = cls.env['res.currency'].with_context(
            active_test=False).search(
            [('id', '!=', cls.company_currency.id), ('active', '=', True)],
            limit=1)
        if not cls.foreign_currency:
            cls.foreign_currency = cls.env['res.currency'].with_context(
                active_test=False).search(
                [('id', '!=', cls.company_currency.id)], limit=1)
            cls.foreign_currency.active = True
        cls.env['res.currency.rate'].search([
            ('currency_id', '=', cls.foreign_currency.id),
            ('company_id', '=', cls.company.id),
            ('name', '=', fields.Date.today()),
        ]).unlink()
        cls.env['res.currency.rate'].create({
            'currency_id': cls.foreign_currency.id,
            'company_id': cls.company.id,
            'name': fields.Date.today(),
            'rate': 2.0,
        })
        cls.uom_unit = cls.env.ref('uom.product_uom_unit')
        cls.partner = cls.env['res.partner'].create({
            'name': 'Currency Vendor',
            'supplier_rank': 1,
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Currency Product',
            # currency_rate does not depend on stock, so a storable product type is
            # not available here: the suite only exercises UOM and currency.
            'type': 'consu',
            'uom_id': cls.uom_unit.id,
            'uom_po_id': cls.uom_unit.id,
        })

    def _po(self, currency):
        return self.env['purchase.order'].create({
            'partner_id': self.partner.id,
            'currency_id': currency.id,
            'order_line': [Command.create({
                'product_id': self.product.id,
                'product_qty': 1.0,
                'product_uom': self.uom_unit.id,
                'price_unit': 100.0,
            })],
        })

    def test_01_same_currency_flag_is_false(self):
        po = self._po(self.company_currency)
        self.assertEqual(po.company_currency_id, self.company_currency)
        self.assertFalse(po.currencies_are_different)

    def test_02_foreign_currency_flag_is_true(self):
        po = self._po(self.foreign_currency)
        self.assertTrue(po.currencies_are_different)

    def test_03_flag_reacts_to_currency_change(self):
        """Changing the PO currency recomputes the flag."""
        po = self._po(self.company_currency)
        self.assertFalse(po.currencies_are_different)
        po.currency_id = self.foreign_currency
        self.assertTrue(po.currencies_are_different)
        po.currency_id = self.company_currency
        self.assertFalse(po.currencies_are_different)
