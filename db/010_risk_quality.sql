-- Preserve original cases while allowing neutral classification and withdrawal.
-- Existing keys/foreign keys and all source material remain unchanged.
begin;
alter table public.derivative_risk_cases drop constraint derivative_risk_cases_risk_type_check;
alter table public.derivative_risk_cases add constraint derivative_risk_cases_risk_type_check
  check (risk_type in ('超授权或未经授权开展','偏离套保目的/投机化',
    '重大衍生品损失','衍生品损失披露','保证金与流动性风险','审批或内控缺陷',
    '衍生品会计与信息披露违规','品种/额度/期限/场所与授权不一致','监管整改/处罚/追责'));
alter table public.derivative_risk_cases drop constraint derivative_risk_cases_case_status_check;
alter table public.derivative_risk_cases add constraint derivative_risk_cases_case_status_check
  check (case_status in ('待复核','进行中','已整改','已结案','已排除'));

-- Restrictive policies intersect existing SELECT policies: no new privileges.
create policy risk_quality_visible_cases on public.derivative_risk_cases
  as restrictive for select to anon, authenticated using (case_status <> '已排除');
create policy risk_quality_visible_documents on public.risk_case_documents
  as restrictive for select to anon, authenticated using (
    exists (select 1 from public.derivative_risk_cases c where c.case_key = risk_case_documents.case_key));
create policy risk_quality_visible_evidence on public.risk_case_evidence
  as restrictive for select to anon, authenticated using (
    exists (select 1 from public.derivative_risk_cases c where c.case_key = risk_case_evidence.case_key));
alter table public.risk_media_report_sources
  add column withdrawn boolean not null default false;
create policy risk_quality_visible_media_sources on public.risk_media_report_sources
  as restrictive for select to anon, authenticated using (not withdrawn);
commit;
