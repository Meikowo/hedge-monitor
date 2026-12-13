import unittest
from scripts import audit_periodic_quality as pilot


class PilotTest(unittest.TestCase):
    def test_page_and_number_not_substring(self):
        pages = ['上期保证金 11,200.00元','期末保证金 1,200.00元']
        fact = dict(page=2, value=1200, raw_text='期末保证金1,200.00元')
        self.assertTrue(pilot.check(fact, pages)['number'])
        self.assertTrue(pilot.check(fact, pages)['quote'])
        self.assertFalse(pilot.check(dict(fact, page=1), pages)['number'])
        self.assertFalse(pilot.check(dict(fact, value=-1200), pages)['number'])
        self.assertFalse(pilot.check(dict(fact, page=None), pages)['quote'])

    def test_non_use_requires_a_direct_answer(self):
        for quote in ['报告期内不存在衍生品投资','会计政策是否发生重大变化：不适用',
                      '预期能实现风险管理目标但未应用套期会计 □适用 √不适用']:
            self.assertTrue(pilot.accounting_warning('未应用',quote))
        for quote in ['公司开展符合条件套期业务并应用套期会计□适用√不适用',
                      '公司未运用“套期会计”会计准则处理期货业务',
                      '公司持有的外汇衍生品未选择套期会计']:
            self.assertFalse(pilot.accounting_warning('未应用',quote))

    def test_only_accept_literal_model_evidence(self):
        self.assertTrue(pilot.grounded({'page':2, 'quote':'期末保证金1200元'}, {2:'期末保证金 1,200元'}))
        self.assertFalse(pilot.grounded({'page':1, 'quote':'期末保证金1200元'}, {2:'期末保证金1200元'}))
        self.assertFalse(pilot.grounded({'page':2, 'quote':' '}, {2:'原文'}))

