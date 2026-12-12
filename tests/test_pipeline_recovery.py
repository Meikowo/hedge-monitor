import os
import unittest
from unittest.mock import patch

import fitz
from scripts import extract_announcements as ann
from scripts import publish_official_risk_cases as risk
from scripts.risk_sources import szse


class RecoveryTests(unittest.TestCase):
    def test_windows_pdf_from_memory(self):
        with fitz.open() as doc:
            doc.new_page().insert_text((30, 50), 'sample')
            self.assertIn('sample', ann.pdf_to_marked_text(doc.tobytes())[0])

    def test_m4_requires_adaptive_even_for_periodic(self):
        with patch.dict(os.environ, {'LLM_MODEL': 'MiniMax-M4'}):
            self.assertEqual(ann.model_options('off')['thinking']['type'], 'adaptive')
        with patch.dict(os.environ, {'LLM_MODEL': 'MiniMax-M3'}):
            self.assertEqual(ann.model_options('off')['thinking']['type'], 'disabled')

    def test_non_object_json_rejected(self):
        with self.assertRaises(ValueError):
            ann.extract_json_obj('[]')

    def test_szse_live_catalog_contract(self):
        class Session:
            headers = {}
            def get(self, url, params, timeout):
                row = {'gkxx_gsdm': '002086', 'gkxx_gdrq': '2026-12-04',
                       'hjnr': "encode-open='/UpFiles/notice.pdf'"}
                import json
                data = [row] if params['CATALOGID'] == '1800_jgxxgk_snapshot' else []
                return type('R', (), {'content':json.dumps([{'data': data}]).encode(),
                                      'raise_for_status':lambda self: None})()
        rows = list(szse.iter_documents(source_type='regulatory_measure', session=Session(),
                                        start_date='2026-11-12', end_date='2026-12-12', max_pages=1))
        self.assertEqual([r['code'] for r in rows], ['002086'])

    def test_summary_only_requests_pdf_never_supplies_amount(self):
        row = dict(ann_id='1', code='300438', name='鹏辉能源', title='期货套保进展',
                   pdf_url='https://static.cninfo.com.cn/1.PDF', ann_date='2026-10-16',
                   is_hedge_related=True, ann_role='进展', summary='期货累计亏损9999万元', evidence=[])
        self.assertEqual(risk.select_publishable([row], 1), [row])
        quote = '公司开展商品期货套期保值业务产生的损益为-8,616.60万元，其中尚未平仓的套期保值业务产生的浮动损益为-631.26万元'
        b = risk.build_official_bundle(row, verified_text='封面\f'+quote+'。')
        self.assertEqual(b.case['amount'], 8616.6)
        self.assertEqual(b.evidence[0]['page'], 2)
        self.assertNotIn('9999', b.case['summary'])
        for text in ['若公司期货损益为-500万元', '公司开展期货，主营业务损益为-100万元',
                     '公司期货损益为-500万元。现货抵补后盈利600万元', '公司期货损益为500万元']:
            with self.assertRaises(ValueError, msg=text):
                risk.build_official_bundle(row, verified_text=text)

    def test_recovery_does_not_loop_or_steal_pending_capacity(self):
        import common
        rows = [{'note':'抽取处理中；异常中断时需人工重试','report_id':'1'},
                {'note':'自动补提: 抽取失败','report_id':'2'},
                {'note':'抽取失败: JSON','report_id':'3'},
                {'note':'定位处理中','report_id':'4'}]
        self.assertEqual([r['report_id'] for r in common.retryable(rows, 2, periodic=True)], ['1','3'])
        self.assertEqual(common.retryable(rows, 0, periodic=True), [])
        self.assertEqual(common.retryable([{'note':'自动补提: 超时'}], 5), [])

    def test_m4_budget_reserves_reasoning_room(self):
        with patch.dict(os.environ, {'LLM_MODEL':'MiniMax-M4', 'LLM_MAX_TOKENS':''}):
            self.assertGreater(ann.token_budget(), 8000)

    def test_stale_empty_source_is_not_success(self):
        from scripts import fetch_risk_documents as docs
        self.assertTrue(docs.source_stale([], '2026-09-18', '2026-12-12'))
        self.assertFalse(docs.source_stale([], '2026-12-01', '2026-12-12'))

    def test_only_scheduled_jobs_recover(self):
        import common
        with patch.dict(os.environ, {'GITHUB_EVENT_NAME':'schedule'}), patch.object(
                common, 'sb_select', return_value=[{'ann_id':'2','note':'bad json'}]):
            rows = common.recover_queue('announcements', {'select':'ann_id'}, [{'ann_id':'1'}], 1)
            self.assertEqual([r['ann_id'] for r in rows], ['1','2'])
            self.assertEqual(common.retryable([{'note':common.retry_note(rows[1],'bad')}],1), [])

    def test_daily_health_catches_missing_updates(self):
        import datetime as dt
        import fetch_announcements as fetch
        today = dt.date(2026, 12, 12)
        self.assertTrue(fetch.stale_feed("2026-12-05", today))
        self.assertFalse(fetch.stale_feed("2026-12-11", today))

    def test_risk_scan_rotates_rejected_tail(self):
        rows = list(range(134))
        seen = set()
        for day in range(15):
            batch = risk.scan_window(rows, 3, day)
            self.assertLessEqual(len(batch), 24)
            self.assertEqual(batch[:3], [0,1,2])
            seen.update(batch)
        self.assertEqual(seen, set(rows))

    def test_existing_case_not_overwritten_by_second_document(self):
        row = dict(ann_id='2',code='300438',ann_date='2026-10-16',ann_role='进展',
                   is_hedge_related=True,summary='期货亏损')
        self.assertFalse(risk.select_publishable([row], 3, set(), {'300438|2026-10-16|重大衍生品损失|official'}))

    def test_szse_recovery_extends_only_shenzhen(self):
        from scripts import fetch_risk_documents as docs
        self.assertEqual(docs.szse_start('2026-11-12','2026-09-18'), '2026-09-19')
        self.assertEqual(docs.szse_start('2026-11-12','2026-12-04'), '2026-11-12')
