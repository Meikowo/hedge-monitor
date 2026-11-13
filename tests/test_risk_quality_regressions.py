"""Observed production errors: identity, offsetting gains, evidence and dedup."""
import unittest

from scripts.publish_official_risk_cases import (
    assess_official_candidate, build_official_bundle, find_verified_quote,
)
from scripts.publish_risk_media_reports import (
    company_identity_present, find_matching_report, load_publisher_policy,
    publication_rejection_reason,
    publish_candidates,
)
from scripts.fetch_risk_media_leads import match_companies
from scripts.risk_relevance import assess_relevance
from tests.test_official_risk_cases import candidate_row


class RiskQualityRegressionTest(unittest.TestCase):
    def lead(self, **changes):
        return dict(dict(code='301152', company_name='天力锂能',
            title='天力锂能期货套保情况',
            snippet='公司期货累计亏损1545.89万元。被套期项目盈利1590.59万元，抵补后净收益44.70万元。',
            url='https://finance.sina.com.cn/example.shtml',
            source_domain='finance.sina.com.cn', published_at='2026-08-17',
            matched_derivative_terms=['期货'], matched_risk_terms=['亏损']), **changes)

    def test_offset_gain_is_not_published_as_loss(self):
        self.assertIsNotNone(publication_rejection_reason(self.lead(), load_publisher_policy()))

    def test_ordinary_mixed_investment_pnl_is_not_risk(self):
        lead = self.lead(snippet='公司投资理财产品及远期外汇业务产生-999.24万元损益。')
        self.assertIsNotNone(publication_rejection_reason(lead, load_publisher_policy()))

    def test_margin_default_survives_offset_context(self):
        lead = self.lead(snippet='公司期货交易保证金不足，被强制平仓。另有被套期项目盈利，抵补后净收益44.70万元。')
        self.assertIsNone(publication_rejection_reason(lead, load_publisher_policy()))

    def test_geographic_name_is_not_company_identity(self):
        lead = self.lead(code='000065', company_name='北方国际', title='天津航运发展',
            snippet='北方国际航运核心区内，一家货代企业期货盈利87.5万元，现货亏损70万元。')
        self.assertFalse(company_identity_present(lead))
        matched = match_companies([lead | {'code': None, 'company_name': None}],
                                 [{'code': '000065', 'name': '北方国际'}])
        self.assertFalse(matched[0].get('code'))

    def test_recommended_article_ticker_cannot_override_title(self):
        wrong = self.lead(code='300054', company_name='鼎龙股份',
                          title='鹏辉能源：商品期货业务累计亏损8616.60万元',
                          snippet='推荐阅读：鼎龙股份（300054.SZ）预告季度盈利')
        self.assertFalse(company_identity_present(wrong))
        self.assertTrue(company_identity_present(wrong | {'code':'300438','company_name':'鹏辉能源'}))

    def test_recommended_article_cannot_supply_loss_evidence(self):
        lead = self.lead(code='300438', company_name='鹏辉能源', title='鹏辉能源发布业务计划',
                         snippet='本期未开展业务。相关推荐：其他公司期货累计亏损5000万元。')
        self.assertIsNotNone(publication_rejection_reason(lead,load_publisher_policy()))

    def test_other_issuer_code_in_loss_sentence_is_rejected(self):
        lead = self.lead(code='300054',company_name='鼎龙股份',title='鼎龙股份发布业绩',
                         snippet='鹏辉能源（300438.SZ）期货累计亏损5000万元。')
        self.assertIsNotNone(publication_rejection_reason(lead, load_publisher_policy()))

    def test_plain_amount_is_not_stock_code(self):
        lead = self.lead(code='300791', company_name='仙乐健康', title='某公司交易数据',
                         snippet='期货亏损300791元。')
        self.assertFalse(company_identity_present(lead))
        matched = match_companies([lead | {'code': None, 'company_name': None}],
                                 [{'code': '300791', 'name': '仙乐健康'}])
        self.assertFalse(matched[0].get('code'))

    def test_regulatory_boilerplate_is_not_derivative_business(self):
        for text in ('你公司信息披露影响股票及其衍生品种交易价格。',
                     '公司存在信息披露违规，记入证券期货市场违法失信信息公开查询平台。'):
            with self.subTest(text=text):
                self.assertFalse(assess_relevance('监管函', text, 'regulatory_measure').candidate)

    def test_real_derivatives_regulation_is_preserved(self):
        self.assertTrue(assess_relevance('监管函', '你公司未经授权开展商品期货交易，存在信息披露违规。', 'regulatory_measure').relevant)

    def test_offset_official_pnl_does_not_pass(self):
        quote = '外汇掉期累计亏损94.28万元，但对应的被套期外币业务形成反向汇兑收益，整体对冲汇率风险。'
        self.assertFalse(assess_official_candidate(candidate_row(evidence=[{'page':23, 'quote':quote}])).accepted)

    def test_cannot_verify_unrelated_loss_sentence(self):
        self.assertIsNone(find_verified_quote('期货业务累计亏损100万元',
            '其他经营业务累计亏损900万元。期货业务盈利100万元。'))

    def test_ambiguous_same_amount_does_not_verify(self):
        self.assertIsNone(find_verified_quote('期货业务累计亏损100万元',
            '期货业务本期累计亏损100万元。期货业务上期累计亏损100万元。'))

    def test_no_amount_does_not_invent_threshold(self):
        quote = '期货账户出现亏损。'
        bundle = build_official_bundle(candidate_row(evidence=[{'page':9, 'quote':quote}]), verified_text=quote)
        self.assertIsNone(bundle.evidence[0]['extracted_value'])
        self.assertFalse(bundle.evidence[0]['value_verified'])
        self.assertNotEqual(bundle.case['risk_type'], '重大衍生品损失')
        self.assertNotEqual(bundle.case['case_status'], '进行中')
        self.assertEqual(bundle.case['confidence'], 0.88)
        self.assertIsNone(bundle.evidence[0]['page'])

    def test_line_wrapped_threshold_remains_verifiable(self):
        quote = '公司期货已确认损益及浮动亏损 金额已达到归母净利润的10%且绝对金 额超过一千万元人民币'
        bundle = build_official_bundle(candidate_row(), verified_text='封面\f' + quote)
        self.assertTrue(bundle.evidence[0]['value_verified'])

    def test_page_is_derived_from_pdf_not_model(self):
        quote = '期货账户累计亏损100万元。'
        bundle = build_official_bundle(candidate_row(evidence=[{'page':9, 'quote':quote}]),
                                      verified_text='封面\f' + quote)
        self.assertEqual(bundle.evidence[0]['page'], 2)

    def test_different_periods_are_not_merged(self):
        report = {'media_key':'old', 'code':'301152', 'event_date':'2026-08-17',
                  'risk_type':'loss', 'instruments':['期货'], 'summary':'2025年期货亏损1.68亿元。'}
        self.assertIsNone(find_matching_report(self.lead(snippet='2026年上半年期货亏损3.74亿元。'), [report]))

    def test_missing_identity_of_event_prevents_merge(self):
        report = {'media_key':'old', 'code':'301152', 'event_date':'2026-08-17',
                  'risk_type':'loss', 'instruments':['期货']}
        self.assertIsNone(find_matching_report(self.lead(), [report]))

    def test_publisher_hostname_cannot_be_faked_by_metadata(self):
        self.assertIsNotNone(publication_rejection_reason(self.lead(
            url='https://untrusted.example/article', snippet='公司期货累计亏损1545.89万元。'), load_publisher_policy()))

    def test_automated_articles_and_announcement_mirrors_stay_private(self):
        for path in ('/stock/aigc/example.shtml', '/corp/view/vCB_AllBulletinDetail.php?id=1'):
            lead = self.lead(snippet='公司期货累计亏损1545.89万元。', url='https://finance.sina.com.cn'+path)
            self.assertIsNotNone(publication_rejection_reason(lead, load_publisher_policy()))

    def test_stale_link_does_not_force_two_periods_into_one_report(self):
        old = {'media_key':'media:old', 'code':'301152', 'event_date':'2026-08-17',
               'risk_type':'loss', 'instruments':['期货'], 'summary':'2025年期货累计亏损1.68亿元。'}
        lead = self.lead(lead_key='new', snippet='2026年上半年期货累计亏损3.74亿元。',
                         raw_metadata={'public_media_key':'media:old'})
        batch = publish_candidates([lead], [old], load_publisher_policy())
        self.assertNotEqual(batch.sources[0]['media_key'], 'media:old')

    def test_loss_and_business_must_share_clause(self):
        self.assertIsNone(find_verified_quote('期货业务累计亏损100万元',
            '其他经营业务累计亏损100万元，期货业务盈利100万元。'))

    def test_verified_amount_comes_from_bound_derivative_clause(self):
        quote = '期货业务累计亏损100万元'
        bundle = build_official_bundle(candidate_row(evidence=[{'quote':quote}]),
            verified_text='其他经营业务累计亏损900万元，期货业务本期累计亏损100万元。')
        self.assertEqual(bundle.case['amount'], 100)

    def test_exact_quote_does_not_bypass_business_binding(self):
        quote = '其他经营业务累计亏损100万元，期货业务盈利100万元'
        with self.assertRaises(ValueError):
            build_official_bundle(candidate_row(evidence=[{'quote':quote}]), verified_text=quote)

    def test_threshold_definition_is_not_attainment(self):
        quote = '期货账户出现亏损，披露标准为净利润10%且绝对金额超过一千万元'
        bundle = build_official_bundle(candidate_row(evidence=[{'quote':quote}]), verified_text=quote)
        self.assertFalse(bundle.evidence[0]['value_verified'])

    def test_negated_threshold_is_not_verified(self):
        quote = '期货账户出现亏损，尚未达到净利润10%且绝对金额超过一千万元的披露标准'
        bundle = build_official_bundle(candidate_row(evidence=[{'quote':quote}]), verified_text=quote)
        self.assertFalse(bundle.evidence[0]['value_verified'])

    def test_pdf_adjacent_offset_is_checked(self):
        quote = '期货累计亏损1545.89万元'
        with self.assertRaises(ValueError):
            build_official_bundle(candidate_row(summary=quote, evidence=[{'quote':quote}]),
                verified_text=quote+'。被套期项目盈利1590.59万元，抵补后净收益44.70万元。')

    def test_changed_content_same_lead_key_does_not_reuse_event(self):
        policy = load_publisher_policy()
        old_lead = self.lead(lead_key='stable', snippet='2025年期货累计亏损1.68亿元。')
        first = publish_candidates([old_lead], [], policy)
        key = first.reports[0]['media_key']
        new_lead = self.lead(lead_key='stable', snippet='2026年上半年期货累计亏损3.74亿元。',
            raw_metadata={'public_media_key':key})
        second = publish_candidates([new_lead], first.reports, policy)
        self.assertEqual(len(second.reports), 1)
        self.assertNotEqual(second.reports[0]['media_key'], key)

    def test_rejected_source_is_withdrawn_without_removing_good_report(self):
        policy = load_publisher_policy()
        good = self.lead(lead_key='good', snippet='2025年期货累计亏损1.68亿元。')
        first = publish_candidates([good], [], policy)
        key = first.reports[0]['media_key']
        good['raw_metadata'] = {'public_media_key':key}
        bad = self.lead(lead_key='bad', snippet=good['snippet'],
            url='https://finance.sina.com.cn/stock/aigc/test.shtml', raw_metadata={'public_media_key':key})
        second = publish_candidates([good,bad], first.reports, policy)
        self.assertEqual(second.report_updates, [])
        self.assertEqual(len(second.source_updates), 1)
        self.assertTrue(second.source_updates[0]['withdrawn'])


if __name__ == '__main__':
    unittest.main()
