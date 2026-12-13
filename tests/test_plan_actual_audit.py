import importlib
import unittest


def audit():
    try:
        return importlib.import_module('scripts.audit_plan_actual')
    except ModuleNotFoundError as exc:
        raise AssertionError('M5 real-data audit adapter is missing') from exc


class AuditAdapterTest(unittest.TestCase):
    def payload(self):
        return {'reports':[{'report_id':'r1','code':'000001','name':'甲公司',
                 'report_type':'annual','fiscal_year':2025,'period_end':'2025-12-31','status':'extracted'}],
                'profiles':[{'report_id':'r1','scopes':['商品','外汇'],
                             'underlyings':['铜','美元'],'instruments':['期货','远期']}],
                'metrics':[], 'plans':[]}

    def test_multiscope_profile_not_copied_and_no_venue_guess(self):
        rows = audit().build_audit(self.payload())
        self.assertEqual(len(rows),2)
        self.assertTrue(all(row['underlyings']['actual_raw']==[] for row in rows))
        self.assertTrue(all(row['venue']['status']=='insufficient_evidence' for row in rows))
        self.assertTrue(all(row['status']=='needs_review' for row in rows))

    def test_missing_unprocessed_and_future_plan_not_misrepresented(self):
        data=self.payload()
        data['reports'][0]['status']='failed'
        rows=audit().build_audit(data)
        self.assertEqual(rows[0]['status'],'unprocessed')
        data=self.payload()
        data['plans']=[{'code':'000001','ann_id':'future','ann_date':'2026-04-01','scope':'商品',
                        'ann_role':'计划-董事会','underlyings':['铜']}]
        self.assertTrue(all(not row['plans'] for row in audit().build_audit(data)))

    def test_no_quota_still_contributes_names_but_not_amount(self):
        data = self.payload()
        data['profiles'][0].update(scopes=['商品'], instruments=['期货'], underlyings=['铜'])
        data['ann_plans'] = [
            dict(code='000001',ann_id='a',ann_date='2025-02-01',ann_role='计划-董事会',
                 title='2025年度套保计划',extraction_scopes=['商品'],instruments=['商品期货'],underlyings=['铝']),
            dict(code='000001',ann_id='b',ann_date='2024-01-01',ann_role='计划-董事会',
                 title='2024年度套保计划',period_text='2024年度',extraction_scopes=['商品'],underlyings=['铜'])]
        row = audit().build_audit(data)[0]
        self.assertEqual(row['business']['status'],'consistent')
        self.assertEqual(row['instruments']['status'],'consistent')
        self.assertEqual(row['underlyings']['actual_only'],['铜'])
        self.assertFalse(row['plans'])
        self.assertIn('工具预核对',audit().render_audit([row]))

    def test_cross_table_unit_collision_blocks_all_metrics_on_suspect_page(self):
        data = self.payload()
        data['metrics'] = [dict(report_id='r1',page=20,value=-847075.86,unit='万元',currency='CNY',metric_type='ending_balance'),
                           dict(report_id='r1',page=145,value=847075.86,unit='元',currency='CNY',metric_type='derivative_liability_fv'),
                           dict(report_id='r1',page=20,value=1,unit='万元',metric_type='margin_end_cash',scope='商品')]
        row = audit().build_audit(data)[0]
        self.assertEqual(row['numeric'][0]['status'],'unit_conflict')
        self.assertTrue(row['quality_flags'])

    def test_business_names_are_not_automatically_new_instruments(self):
        compare = audit().compare_underlyings
        self.assertEqual(compare(['铜','黄金','白银'], ['沪铜','金','银'])['status'],'consistent')
        for label in ['外币应收账款','中长期贷款','美元港币','外币汇率','黄金租赁']:
            self.assertEqual(compare(['美元'],[label])['status'],'insufficient_evidence')
        self.assertEqual(compare(['美元'], ['人民币兑外汇','欧元'])['actual_only'],['欧元'])
        self.assertEqual(compare(['美元'], ['欧元'], True)['status'],'open_authorization')

    def test_currency_exposure_is_not_evidence_of_derivative_trade(self):
        d = self.payload()
        d['profiles'][0].update(scopes=['外汇'],underlyings=['欧元'],evidence=[
            dict(field='underlyings',quote='本集团承受外汇风险主要与美元、欧元有关')])
        d['ann_plans'] = [dict(code='000001',ann_date='2025-01-01',ann_id='one',
            ann_role='计划-董事会',extraction_scopes=['外汇'],underlyings=['美元'])]
        result = audit().build_audit(d)[0]['underlyings']
        self.assertEqual(result['status'],'insufficient_evidence')
        self.assertEqual(result['exposure_only'],['欧元'])
        self.assertFalse(result['actual_only'])

    def test_html_escapes_source_text(self):
        data=self.payload()
        data['reports'][0]['name']='<script>alert(1)</script>'
        html=audit().render_audit(audit().build_audit(data))
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)

    def test_third_party_source_excluded_from_names_and_numeric_candidates(self):
        data = self.payload()
        data['profiles'][0]['scopes'] = ['商品']
        data['profiles'][0]['underlyings'] = ['铜']
        data['plans'] = [{'code':'000001','ann_id':'opinion','ann_date':'2025-04-01',
                         'scope':'商品','extraction_scopes':['商品'],'ann_role':'计划-董事会',
                         'title':'中德证券关于开展套期保值业务的核查意见','underlyings':['铜']}]
        row = audit().build_audit(data)[0]
        self.assertEqual(row['plans'], [])
        self.assertEqual(row['underlyings']['status'], 'insufficient_evidence')
        self.assertEqual(row['excluded_plans'][0]['ann_id'], 'opinion')

    def test_feasibility_and_verification_report_variants_not_plan_dimensions(self):
        for title in ['关于开展套保的可行性研究报告', '保荐机构关于套保的专项核查报告']:
            data = self.payload()
            data['profiles'][0]['scopes'] = ['商品']
            data['profiles'][0]['underlyings'] = ['铜']
            data['plans'] = [{'code':'000001','ann_id':'report','ann_date':'2025-04-01',
                             'scope':'商品','extraction_scopes':['商品'],'ann_role':'计划-董事会',
                             'title':title,'underlyings':['铜']}]
            row = audit().build_audit(data)[0]
            self.assertEqual(row['plans'], [])
            self.assertEqual(row['underlyings']['status'], 'insufficient_evidence')
            self.assertEqual(len(row['excluded_plans']), 1)


if __name__ == '__main__':
    unittest.main()
