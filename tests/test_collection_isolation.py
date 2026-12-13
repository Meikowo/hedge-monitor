import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import common, extract_periodic_reports as periodic, fetch_risk_documents as fetch
from scripts.risk_sources import sse


class IsolationTests(unittest.TestCase):
    def test_crash_precedes_llm(self):
        with patch.object(periodic.cninfo, 'download_pdf', return_value=b'x'), \
             patch.object(periodic, 'call_periodic_llm') as model, \
             patch('subprocess.run', return_value=SimpleNamespace(returncode=-11)):
            with self.assertRaisesRegex(RuntimeError, 'PDF.*-11'):
                periodic.extract_one_report(dict(pdf_url='test'), ['profile'], True, False)
            model.assert_not_called()

    def test_only_interrupted_legacy_retry_is_eligible(self):
        old = {'note': '自动补提: 处理中；再次中断需人工复核'}
        new = {'note': '自动补提: PDF隔离版处理中；再次中断需人工复核'}
        self.assertEqual(common.retryable([old,new,{'note':'自动补提: 解析错误'}],4,periodic=True),[old])
        self.assertEqual(common.retryable([old],4),[])

    @patch('time.sleep')
    def test_retry_bad_payload_with_fresh_session(self, sleep):
        import requests
        clients = [Mock(), Mock(), Mock()]
        clients[0].get.side_effect = requests.ConnectionError('reset')
        clients[1].get.return_value.content = b'{"error":"busy"}'
        clients[2].get.return_value.content = b'{"result":[]}'
        with patch('requests.Session', side_effect=clients):
            self.assertEqual(list(sse.iter_documents(source_type='inquiry',
                start_date='2026-12-01',end_date='2026-12-13')),[])
        clients[2].get.assert_called_once()
        for c in clients:
            c.close.assert_called_once()

    def test_preserve_partial_and_next_kind(self):
        def stream(source_type, **kwargs):
            yield {'source_doc_id':source_type}
            if source_type == 'inquiry':
                raise RuntimeError('page two failed')
        with patch.dict(fetch.SOURCE_ITERATORS, sse=stream), \
             patch.object(fetch,'prepare_document',side_effect=lambda doc,*a,**k:doc):
            result, errors = fetch.collect_requested_sources(sources=['sse'], requested_kind='all',
                start_date='2026-12-01',end_date='2026-12-13',max_pages=3,limit=5,fetch_body=False)
        self.assertEqual(len(result['sse']),2)
        self.assertIn('inquiry',errors[0]['error'])

