# -*- coding: utf-8 -*-
{
    'name': "Sale Currency Rate",
    'summary': "Show the currency rate on sales orders in multi-currency companies",
    'author': "Agung Sepruloh",
    'website': "https://github.com/agungsepruloh",
    'maintainers': ['agungsepruloh'],
    'license': 'OPL-1',
    'category': "Sales",
    'version': "17.0.0.0.1",
    'depends': ['sale'],
    'data': ['security/ir.model.access.csv', 'views/sale_order_views.xml'],
    'demo': ['demo/demo_data.xml'],
    'images': ['static/description/banner.gif'],
    'application': True,
}
