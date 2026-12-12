import assert from "node:assert/strict";
import * as risk from "../web/risk.js";

const report = {report_id:"r",name:"晶科能源",code:"688223",report_period:"2025FY",report_type:"annual",
  status:"extracted",pdf_url:"https://example.org/report.PDF"};
const fact = {id:240,report_id:"r",periodic_reports:report,metric_type:"reported_derivative_comprehensive_pnl",
  value:-3474.88,currency:"CNY",unit:"万元",raw_text:"报告期内损益合计为-3,474.88万元",page:44,
  time_basis:"period",value_origin:"reported",value_verified:true,quote_verified:true,fact_level:"report"};
const fx = {...fact,id:238,value:-9875.41,scope:"外汇",fact_level:"scope",raw_text:"外汇交易损益合计为-9,875.41万元"};
assert.equal(typeof risk.annualDisclosures,"function","must isolate annual disclosures from case rows");
const invalid = [{value:2},{value_verified:false},{value_origin:"derived"},{metric_type:"period_sale_amount"},
  {quote_verified:false},{time_basis:"period_end"},{page:null},{raw_text:" "},
  {periodic_reports:{...report, report_type:"quarterly"}}];
const rows = risk.annualDisclosures([fact,fx,...invalid.map((change,i)=>({...fact,id:i,...change}))]);
assert.equal(rows.length,2);
assert.deepEqual(rows.map(row=>row.value).sort((a,b)=>a-b),[-9875.41,-3474.88]);
assert.equal(risk.buildRiskRows({annual:rows}).length,0);
const csv = risk.annualDisclosuresCsv(rows);
for(const token of ["晶科能源","外汇","报告整体","44","CNY","万元","https://example.org/report.PDF","-3474.88"]) assert.ok(csv.includes(token),token);

const half = {...fact, periodic_reports:{...report,report_type:"semiannual",report_period:"2026H1"}};
const liability = {...half,metric_type:"derivative_liability_fv",value:130,time_basis:"period_end"};
const extra = risk.annualDisclosures([half,liability,{...half,metric_type:"derivative_fv_change_pnl"},
  {...half,metric_type:"derivative_disposal_investment_income"},{...liability,time_basis:"period"}]);
assert.equal(extra.length,4);
assert.ok(risk.annualDisclosuresCsv(extra).includes("期末衍生金融负债"));
