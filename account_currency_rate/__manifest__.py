# -*- coding: utf-8 -*-
{
    'name': "Invoice/Bills Currency Rate",
    'summary': "Show the currency rate on invoices and bills in multi-currency companies",
    'author': "Agung Sepruloh",
    'website': "https://github.com/agungsepruloh",
    'maintainers': ['agungsepruloh'],
    'license': 'OPL-1',
    'category': "Accounting",
    'version': "17.0.0.0.1",
    'depends': ['account'],
    'data': ['security/ir.model.access.csv', 'views/account_move_views.xml'],
    'demo': ['demo/demo_data.xml'],
    'images': ['static/description/banner.gif'],
    'application': True,
}
