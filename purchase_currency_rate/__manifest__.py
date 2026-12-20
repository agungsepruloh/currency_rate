# -*- coding: utf-8 -*-
{
    'name': "Purchase Currency Rate",
    'summary': "Show the currency rate on purchase orders in multi-currency companies",
    'author': "Agung Sepruloh",
    'website': "https://github.com/agungsepruloh",
    'maintainers': ['agungsepruloh'],
    'license': 'OPL-1',
    'category': "Purchases",
    'version': "17.0.0.0.1",
    'depends': ['purchase'],
    'data': ['security/ir.model.access.csv', 'views/purchase_order_views.xml'],
    'demo': ['demo/demo_data.xml'],
    'images': ['static/description/banner.gif'],
    'application': True,
}
