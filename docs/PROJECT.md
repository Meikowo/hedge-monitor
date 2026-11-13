# PROJECT.md —— 套保监控（hedge-monitor）项目上下文主文件 v2.25

> 用途：每次与 Claude 开新会话时上传本文件（或放入 Claude Project 知识库）。
> 由你维护；每次会话结束让 Claude 输出更新段落，你替换后 commit。
> 需求的唯一基准是 docs/PRD.md（v1.8），本文件记录"现状与决策"，不复述需求。
> 最后更新：2026-11-13（风险页新增独立年报损失披露；修正新闻主体识别及历史补查重试。M5 自动核对不在本次变更内。）
> 当前进度以第 6 节和最新检查点为准；后文旧日期检查点保留为历史记录。

## 1. 一句话定位

自用专业研究工具：A 股上市公司套保披露的日更监控、结构化抽取、「计划 vs 实际」
对比分析，以及衍生品相关监管问询、处罚和重大风险案例监测。服务期货研究所研究员的
风险管理研究与展业线索需求。单用户，无对外服务。

## 2. 架构与技术栈（R0 定稿）

- **采集**：GitHub Actions（Python）→ 巨潮 hisAnnouncement（标题层）+
  fulltextSearch（正文审计层）。✅ Actions 直连巨潮已长期验证可达。
- **抽取**：MiniMax-M3，OpenAI 兼容接口 `https://api.minimaxi.com/v1`。
  公告管线使用 adaptive thinking；M4 定期报告改为显式禁用 thinking + 四段短 JSON，
  防止长输出截断，并支持按短批次重跑。Actions 与本地探活均已验证可达。
- **存储**：Supabase Postgres，PostgREST REST 直写（service_role），
  迁移文件在 db/ 且为唯一事实源（"照仓库即可重建库"）。
- **公司维表**：iFind 手动导出（季度刷新）为权威来源，含企业性质+同花顺三级行业，
  一并解决了旧 #7 ent_type 补全。akshare/东财路线已废弃（Actions 不可达，两次实测证伪）。
- **前端**：GitHub Pages 静态站（M3 重做），数据通路定为 **anon key 直连
  Supabase + RLS 只读**（策略已随 001_init.sql 就位）；读取契约=视图
  v_ann_flow / v_events。设计为浅白底、细边界、高密度研究表格与右侧证据抽屉；
  主网址为 https://www.hedgemonitor.site/，已绑定 GitHub Pages 并启用 HTTPS。
- **调度**：daily（北京03:00）负责公告采集；extract 每6小时自动抽取最多600条
  pending；audit（每月1日）自动补漏；backfill / import-companies / probe 手动触发。
- **年报调度**：2025FY 固定正式池 1,812 个证券代码；每天一次元数据发现、每 6 小时定位最多
  48 家并抽取最多 36 家。2026-09-27 普通队列为空，失败/OCR/未发现项仍需专项收尾。
  原年报工作流保持2025 annual；新增独立2026H1工作流复用相同1812代码池（暂未补2026新增公司）。
  半年报每日北京07:20发现元数据，02:15/08:15/14:15/20:15定位48份/抽取36份，
  与公告、年报共用cninfo锁，实际启动受排队影响；已推送37351da，首次metadata引导已开始运行。
- **风险案例（v1.4）**：官方案例使用独立来源适配器、独立四表与独立 Actions
  concurrency group；媒体搜索结果先进入 service_role 私有候选层，只有通过确定性来源与
  相关性门槛的安全字段才投影到 anon 只读公开层。两层证据不混算，人工只做质量抽检。

## 3. 数据模型（三层，契约详见 docs/schema_snapshot.md）

```
companies(维表)   announcements(公告层)
                        │ 1:1
                  extractions(抽取层) ── quota_items(额度明细，分口径)
                        │ 派生聚合（build_events 全量重建）
                  hedge_events(事件层) ── event_members(挂靠关系)
```

三个老问题的落地方式：
1. **查全率**：三层召回全自动——L1 标题词表（config/keywords.yml，13词）逐词查+去重；
   L2 月度全文审计自动补捞漏检入库；L3 LLM is_hedge_related 兜底过滤噪音。加词=改配置。
2. **事件去重**：hedge_events 一行=一次套保决策；进展/股东大会决议等挂靠而非新增；
   全部统计口径应基于事件层或明确声明基于公告层。
3. **额度口径**：quota_items 结构化五元组（scope/basis/amount/currency/raw），
   basis 闭集枚举（保证金占用/业务总额/名义本金/合约价值/其他/未披露）+ CHECK 约束；
   每条额度带原文摘录、页码与**程序回验**双标志（amount_verified/quote_verified，
   PRD 5.7 第二层防线已在公告管线提前落地）。

## 4. 关键决策记录（ADR，一事一行，详情见对应 worklog）

- 2026-07-08：companies 构建移出 Actions（东财/akshare 机房 IP 被拉黑）；确立
  「国内商业接口可达性必须逐源实测」原则。
- 2026-07-13：**R0 从头重建**——放弃旧库存量（约4000+公告/124抽取），理由：新词表
  召回本就要求重抓、新数据模型要求重抽、旧抽取无页码证据与口径明细。旧代码存档
  legacy-demo 分支。
- 2026-07-13：companies 权威来源定稿为 iFind 季度导出；build_companies v4 路线废弃。
- 2026-07-13：抽取层与事件层分离；事件层为**派生表**（确定性键+全量重建），
  分组规则可随时演进而不伤底层数据。
- 2026-07-13：抽取范围含制度/可行性/进展（is_hedge_related=true + ann_role 区分），
  仅"计划-董事会/股东大会"贡献事件额度；irrelevant 由 LLM 判定自动打标。
- 2026-07-13：秘钥红线维持（值不进仓库/对话/前端），MiniMax key 统一变量名 LLM_API_KEY。

## 5. 秘钥清单（只记名字与位置）

- GitHub repo Secrets：SUPABASE_URL、SUPABASE_SERVICE_ROLE_KEY、LLM_API_KEY、TAVILY_API_KEY
- 本地 .env（已 gitignore）：同上四项
- 前端（M3 起）只允许 anon key + RLS 只读

## 6. 进度清单（风险与定期报告更新于 2026-11-13；其余按各检查点日期）

风险页单列「年报损失披露」，只读取年报本期、公司直接披露、原文和数值已回验的衍生品综合损益负值，并保留来源、页码和口径；不把它们计为事故，也不合计报告整体与分项。2025FY 匿名接口验收：91 家、101 项。正式案例、未核实媒体仍然分开。历史新闻只对旧的公司外键错误开放一次额外尝试，不重置已完成窗口；详见 [11 月 13 日工作日志](worklogs/worklog_2026-11-13-risk-disclosures.md)。

| # | 事项 | 状态 |
|---|------|------|
| R0.1 | 三层数据模型 + 迁移 + 视图 + RLS（db/） | ✅ 新 Supabase 已执行并验收 |
| R0.2 | 采集/审计/抽取/事件/导入五条管线 + 6 workflows | ✅ 已合并 main |
| R0.3 | 用户侧部署 8 步（README 首次部署节） | ✅ 已完成核心部署 |
| R0.4 | MiniMax@Actions 探活结论 | ✅ Actions 探活成功 |
| R1 | 2026 公告日更与事件重建 | ✅ 初次验收已完成；当前 pending=0，另有 4 条新增 failed 待处理 |
| R2 | 2025→2021 公告历史回填与抽取 | 🔄 五年均已回填且 pending=0；2022—2023 合计 7 条 failed 待收尾 |
| R3 | 50 份金标准、字段级准确率 | ⏸ 尚未形成完整评测验收，不能以程序回验率替代人工准确率 |
| M3 | 高密度研究前端 | ✅ 主体已部署：事件/公告、证据、看板、筛选及 CSV；独立公司页与关注列表仍待实现 |
| M4a | 年报采集与解析 | 🔄 2025FY 固定证券代码池已抽取 1,801/1,812，普通队列0；失败2、OCR1、未发现8（含身份重复/共用报告等特殊项）；2021—2024 年报未启动 |
| M4b | 半年报采集与解析 | 🔄 2026H1 全库已抽取 1,784 份、1,781 个证券代码；普通队列为零，23 份失败、1 份待 OCR。程序回验不等于人工金标准验收 |
| M5 | 计划 vs 实际三维核对 | 🔄 已交付确定性预核对规则与十二家公司、十九业务行的本地复核材料；未上线自动结论。数值候选存在期间、业务归属、单位及实际/授权混淆，先补证据后落独立派生表 |
| M6a | 自动化衍生品风险案例 | 🔄 7 条原始案例保留，公开 6 条“衍生品损失披露／待复核”，朗科单腿损失退出公开列表。监管来源覆盖及精确率验收未完成 |
| M6b | 风险历史、增量与前端 | 🔄 343 条私有线索；公开媒体 1 条未核实、1 条已佐证。佐证来源附在官方案例下，不重复计数；历史覆盖仍待扩展 |

2026-09-27实时数据库：公司 5,568 家、公告 25,097 条、事件 9,416 个。
2025FY 有 1,815 条报告摘要、对应 1,812 个证券代码（含早期池外样本及同公司不同版本），
不能将报告行数或全库代码数当作正式池完成公司数。数值事实 7,261 条；数字和引文回验不等于语义完整验收；
正式池明确记录人工接受的公司仅 6 家，仍需扩量后的分层抽检。

2026-09-27固定代码池待处理11项 = 抽取失败2 + 需要OCR1 + 旧代码下未发现8。
上次补回37份已定位报告，36份自动抽取完成、骏创科技1份JSON失败。
后8项中4项属于同公司新旧代码同时入池、2项为A/B股共用报告关联，
其余2项需结合披露状态/吸收合并证据核查。固定分母暂不改变；不伪造8份报告补足数量。
历史“57家公司异常”的称呼修正为57个代码层待处理项，详见最新检查点。

下一步：M5 先补授权生效日期与年内调额关系，明确报告级保证金的业务归属，
修复已识别的实际/授权混淆后再生成可公开的独立派生结果、接入页面及导出。
2026H1 按用户2026-10-06确认的方案转自动队列：首轮有限批验证后发布独立工作流，
复用现有1812代码池和状态机，不重抽已完成报告，不自动重试failed。剩余6份POC作为回归样本、
存量影响审计和前端按业务会计状态的改进并行推进，不再串成逐批发布的人工前置条件。
正常新增报告保留pending复核标记；异常/披露冲突单独复核，不能把自动完成理解为财务语义全部准确。
2026新增套保公司及PRD全历史公司池扩充另行评估，不宣称当前1812代码池覆盖全部2026H1。
本轮已修复晶科明细表被风险说明页挤出的问题：保持15页预算，真实 PDF 重放恢复
商品/外汇各5条表格事实；尚不是完整试跑验收。金额上限过滤改为金额所在分句判断，
避免误删带“未超过授权额度”说明的实际峰值；先恢复原文单位再判断，且续表
识别不将“货币资金”当作“货币合约”。全量238项测试通过。

### 2026-10-06 自动化接入检查点（优先于下方历史记录）

- 独立工作流`.github/workflows/periodic-h1.yml`和编排器`scripts/run_periodic_h1.py`将每日全市场元数据扫描与六小时队列分离，不修改2025年报工作流、抽取规则、表结构或前端契约。
- 发布/修改该工作流文件时仅触发一次metadata引导；定时队列不包含全市场扫描。开关`PERIODIC_H1_AUTO_ENABLED=false`暂停自动运行；恢复为true或删除该变量即可按后续计划运行。
- 手动入口默认metadata（无模型调用）；queue需显式confirm_llm，定位/抽取上限48/36。已完成跳过、人工accepted保护、failed不自动重试、单批3失败熔断沿用现有实现。
- 自动流程不是新的人工金标准；对有分业务会计口径或披露冲突的报告继续分层抽检。首次真实3份验证和GitHub提交/运行信息记录于`docs/worklogs/worklog_2026-10-06.md`。
- 中国宝安12条、深科技10条、特力A18条：真实流程3/3完成，新增40条数值事实/2条会计明细，程序数值和引文回验40/40；非逐份人工金标准。重复运行普通队列为0，未重复调用模型。公开接口及前端转换确认27份/190条/33业务行，公司检索与CSV通过。正式池为26/1812，不把池外样本计入进度。
- 代码已通过GitHub插件非强制推送`37351da7363bb9743698622e23644942e78cb24a`，5文件Blob逐一核对。首次自动任务`37437438482`于2026-10-06北京16:38启动，已进入Discover H1 reports；日常定时配置已发布，但此检查点尚未等到首个36份定时批次，不宣称全池发现或定时抽取已完成。

### 2026-10-05 第五批实施检查点（历史）

- 新增大为股份8条、天原股份8条、中稀有色1条，共3份17条；累计24份extracted/profile、150条事实。原21份H1和2025FY未改。
- 大为现金流量套期原表核验，补资产908,260元、负债明确0元；有效/无效收益分别保留摘要，不生造损益合计。期货账户余额不直接当保证金占用。
- 天原混合应用公允价值套期，补公司披露综合损益-1,285.58万元；期末期货保证金128,511,005.87元。子集FV/平仓损益与报告合计分口径，不重复累加。
- 中稀本期衍生金融资产FV损益-3,066,341.04元由PDF161与15印证；衍生品投资/套期章节不适用不抹除该金额。业务归属、工具及套保目的不推断，摘要提示差异、会计状态需复核，缺失余额不填0。
- 解析新增“衍生金融资产/负债”精确行名，仍受FV损益表头和本期列约束。5项新增回归先3失败后通过，全套318通过，独立限定代码审查无问题。真实PDF重放复用已有模型响应，无新LLM调用。
- 公开anon接口及生产转换核验24份/150条、29业务行，2026筛选、公司检索与CSV通过。未做浏览器点击视觉验收，全部新样本review_status=pending，不冒充用户金标准。
- 剩余6份：特发信息、长虹华意、岳阳兴长、辉隆股份、迪森股份、亨通股份。H1自动调度未启用，新规则对存量的影响审计尚待开展。详见 `docs/worklogs/worklog_2026-10-05.md`。

### 2026-10-04 第四批实施检查点（历史）

- 第四批新增锐新13条、星辉7条、龙净3条、航民2条，共4份25条。累计21份extracted/profile、133条事实；既有17份H1及2025FY未改动。
- 锐新补报告实际损益-19.97万元，铜/铝表格明细保留；星辉补实际损益-179.85万元，去除跨页重复OCI，修正套期储备摘要漏负号。实际损益与OCI不相加，也不推定全部已实现。
- 龙净拆期末商品负债1,349,930元与外汇负债82,000元；税后OCI不是重分类。航民剔除上期-81,668.91元和误归衍生品的一般负债总额，保留T+D投资损益-5,736,466.39元及期末负债56,010元（期初在前、期末在后）。混合保证金及现金流支付额不冒充期末余额。
- 龙净商品实际应用现金流量套期，外汇应用未知；航民黄金租借已应用但类型未直接披露，T+D目的及应用未知。因现有前端使用报告级状态，两份报告摘要暂标需复核，明细保留业务证据，避免把已应用外推到另一业务；待按业务聚合状态后再细化列表。
- 附注修复：OCI按多行表头定位；已确认本期空白按页/指标/原文科目否决模型旧期数；不把一般负债总额套到空白衍生子行；续表继承单位但排除独立新表，显式前置单位优先。新增10项测试，全套313项通过。
- 实时SQL与anon读取21份/133条，生产前端转换26业务行，2026筛选和CSV通过；无浏览器点击视觉验收。全部新样本review_status=pending，不冒充用户金标准。无新LLM调用。
- 剩余9份（特发、长虹华意、岳阳兴长、大为、天原、辉隆、迪森、亨通、中稀）81条重放候选未发布。自动H1尚未启用；新解析规则不代表历史库已重算。详见 `docs/worklogs/worklog_2026-10-04-2.md`。

### 2026-10-04 第三批实施检查点

- 第三批发布8份：上海莱士6条、佳沃食品6条、生益科技7条；泰和新材、ST天际、科泰电源、伊之密、科思股份各0条数值事实但保留披露记录。累计17份extracted/profile、108条事实；未修改2025FY与前两批数据。
- 无衍生品投资/不适用不等于所有金额为0，也不能保留未来计划作为本期实际业务。遇到数值或“本期已开展”等执行证据冲突时保留上下文并标需复核，不直接清空。
- 生益公允价值变动8,348,650.00元与处置损益-13,417,074.51元分项展示，不冒充综合损益；上海莱士补交割收益90.06万元并去重复资产负债事实；佳沃0.054万元与附注540元一致，保留明确未应用原因。
- 新增10项回归并处理代码审查的5类边界：实际业务无数值、并列损益合计、不相关合计干扰、括号/损失/正号、非衍生品与预测值。全套Python303项、生产前端逻辑及74节点结构测试通过。
- SQL与公开anon接口实测17份/108条；生产转换生成21业务行，2026筛选与CSV通过。本轮没有浏览器点击视觉验收，也不把源页核验提升为用户金标准：review_status仍为pending。
- 复用保存PDF与模型响应，无新增LLM调用。剩余13份重放110条候选但未发布；中稀存在“投资不适用”与衍生工具损益并存，留待业务性质核验，不沿用2025结论推断2026H1。H1自动工作流尚未启用。
- 详见 `docs/worklogs/worklog_2026-10-04.md`。数据由正式网站动态读取，在“计划与实际”选择2026可查，不依赖重新部署HTML。

### 2026-10-03 实施检查点

- 第二批正式发布：双汇发展7条、中科三环7条、四会富仕13条；累计2026H1为9份extracted、9份profile、89条事实。2025FY及首批6份未改动。
- 中科三环PDF16–17表头与数据跨页、物理列数不同；修复后恢复6条表格事实，另按PDF17已交割远期结汇收益原文补入397.08万元。
- 四会富仕PDF23表头碎片重建恢复12条外汇业务事实，加原有报告级实际损益48.92万元，共13条。期权组合仅在原始兄弟业务行明确且无混合业务时继承外汇范围。
- 双汇PDF31期货业务盈利1,135.46万元按报告披露的业务损益保留，不擅自改称全部已实现投资收益；PDF198明确未应用套期会计及无法一一对应的原因。中科与四会仍为未明确披露，不用通用政策推定实际应用。
- 回归修复保留已知物理列的空白单元格，不能丢整行其余披露；物理列位移未确认时不压缩空白后猜金额。代码审查发现的两项P2均有失败复现和修复测试。
- Python293项、生产前端逻辑与74节点检查通过。公开anon接口及生产前端转换函数实测9份/89条/13业务行，2026筛选与CSV通过；未进行浏览器点击视觉验收。
- 本次复用保存的3份模型响应，无新LLM调用；`review_status=pending`，剩余21份未发布，H1定时任务未启动。详见 `docs/worklogs/worklog_2026-10-03.md`。

### 2026-10-02 实施检查点

- 首批2026H1正式发布：晶科15、格力13、大北农9、博彦0、株冶12、中集13，共6份报告、62条数值事实；博彦为明确无衍生品投资披露，不能填0金额。
- 修复空白本期金额串入期初数、附注统一单位覆盖局部单位、往来单位保证金误作总额、保证金页挤走关键覆盖，以及混合资产负债引文不能证明列归属的问题。
- 会计政策/“拟开展”不证明实际应用；需复核时不列确定套期类型；范围级未应用原因不提升为报告级；清理“原文明示原因”等占位文字。
- 格力以PDF144页现金流量套期储备为证；大北农PDF250页明确期限短/成本效益原因；株冶PDF210–211页保留商品、外汇各自原因；中集仅通用政策，不推定已应用。
- 中集PDF130负债71,663千元由源页目视复核补入首批发布包：保守无框线解析拒绝空白行错列，但其空白分隔布局仍待坐标解析增强。不宣称纯自动解析已全覆盖。
- 30份不重新调用模型；重放191条候选，剩余24份不随首批发布。中科三环跨页投资表有数字却抽取0条；双汇/四会的实际损益和套期会计证据仍需补齐，不启动无人值守全市场H1。
- 全套Python284项通过，生产前端逻辑与74节点结构检查通过。仅写2026H1新增事实，不改2025FY事实、schema/RLS、公告和既有调度；`review_status=pending`不冒充用户金标准验收。
- 详见 `docs/worklogs/worklog_2026-10-02.md`。网页按2026年份读取2026H1；数据直接来自Supabase，不依赖重新部署HTML。

### 2026-09-28 实施检查点

- 30份规范半年报全部完成本地模型试跑，调用失败0；不是30份已人工验收或正式上线。
- 已逐页核对：大北农期货保证金152,715,068.10元（PDF198）；株冶期货保证金157,839,376.89元（PDF17）；晶科PDF175期货保证金本期空白，不得借用期初/其他保证金数值。
- 中集PDF130无框线附注资产23,676千元、负债71,663千元；后者包含非流动部分，不能只取扣除后68,409千元。单位源为PDF89附注统一声明。
- 定位器v2.5优先保留实际保证金余额页；按表头读取本期列，拒绝现金流发生额和对手方明细冒充公司合计；非确定性资产/负债事实增加原文侧别要求。
- 正式库仍6份2026H1元数据/0份profile。现有2025年报Actions不变；不因本地试跑成功即启动无人值守H1大批量。
- 本轮记录与复核材料索引：`docs/worklogs/worklog_2026-09-28.md`。

### 2026-09-27 实施检查点

- 年报普通队列已处理完；固定池1801/1812不能写成全部人工核验完成。
- 2026H1本轮6份试跑约109秒，57条候选；已用PDF渲染核对格力实际现金流量套期，
  晶科/株冶未应用勾选及博彦无业务披露。规则重放修复总OCI误提和摘要矛盾，
  恢复中集原文明示的报告级损失9,767千元及外汇损失9,766千元，不混入802,510千元汇兑损失。
- 尚未写H1正式事实或开启H1定时任务。接入顺序：六份语义/完整性收口→30份分层扩样→
  正式表及前端报告期筛选→H1独立参数队列；不等待M5全部完成或年报特殊项清零。
- 30份扩样半年报全文已全部找到，尚未写入扩样元数据或调用其模型；不需要用户逐份提供文件。
- 本轮没有数据库结构/前端/调度修改，也未回写年报历史事实；回归与发布见
  `docs/worklogs/worklog_2026-09-27.md`。本地复核材料为`output/h1_review_20260927.html`。

### 2026-09-23 第二轮实施检查点（优先于下方历史数字）

- 原8份JSON失败做一次有上限恢复，7份成功、英力特仍失败；未无限重跑。
  东方精工、公牛、阳光电源原先误选英文版/英文简版，找回中文全文后均完成抽取流程。
  本轮正式池从1755增至1765；这不是新增10份人工验收，阳光电源数值漏提仍需抽检。
- 发现器修复英文标题变体和下划线/空格分隔的报告标题；按巨潮相同orgId建立唯一的
  北交所920新代码至固定池旧代码映射，保存reported_code来源，不按名称猜测或合并A/B股。
  定向45个原未发现代码找回41份：37份新元数据已入库并完成定位，4份实际已在新代码下抽取。
- 原1812代码池同时包含力王股份、晨光电缆、贝特瑞、同享科技的新旧代码，至少有4组重复。
  未覆盖已有报告code或事实、未改变验收分母，后续进度统计应另列发行人去重与证券代码覆盖。
- 定位器显式传入多个report_id时不再被默认limit=2截断。37份located由原每六小时、
  每批36份的工作流继续处理；本轮不改调度、不另建无限重试。
- M5加入来源标题否决：第三方核查意见、法律意见、可行性分析等，即便旧抽取误标为计划
  角色，也不贡献额度或品种授权；被排除来源保留在只读审计明细，不改历史原始事实。
  12家19业务行已重算；还没有发布确定数值结论，期间和覆盖口径继续补证。
- 本轮不修改前端、schema/RLS或2026H1正式数据。执行细节见 worklog_2026-09-23-2.md。

### 2026-09-23 第一轮实施检查点

- 2025FY正式池仍为1755/1812家，待收尾57家；全库1769份已抽取报告，不能
  把定时任务success理解为每轮新增。普通队列为空，异常项不自动反复耗费模型额度。
- 最近100次Actions中15次失败，最新20次均成功。已查代表故障为巨潮HTTP403、
  上交所网络不可达；恢复后3天回看窗不能保证补齐连续失败期。
- 9月15—23日只读重新检索14条公告，确认6条缺失，已通过既有幂等写入函数补回
  pending（仅新公告元数据，不覆盖既有抽取状态）。总公告25085、事件仍9413；
  此时pending=6、failed=11；后续由原定时抽取处理，事件数需待抽取聚合后变化。
- 2026H1第三轮6份dry-run耗时约118秒，57条候选；晶科表格漏页修复生效。
  仍发现两条明确综合损益漏提，已补严格原文句式兜底，真实PDF重放验证：
  晶科-40313.15万元为报告级混合业务合计；株冶-26058614.68元为商品业务。
  修正中集摘要声称采用套期会计、但结构化结论未明确披露的矛盾。
- M5仍为12家19业务行预核对，未上线正式匹配；新增发现第三方核查意见角色误标，
  授权日期需关联股东大会决议而非公告发布时间。优先补证据，不放松判定标准。
- 本轮不改前端/定时配置，不写中报正式事实；细节见 worklog_2026-09-23.md。

### 2026-09-11 实施检查点

- `scripts/plan_actual_rules.py`：无网络、无写库的规则核心。按单位倍率、币种、
  业务类别、引文回验及绝对授权区间检查；B 仅报告日快照，A 仅完整覆盖期间的峰值。
  多额冲突、相对授权期和源事实疑似授权上限都拒绝自动比较。
- `scripts/audit_plan_actual.py`：只读抓取十二家公司 2025FY 及 2024—2025 计划类
  公告，保存完整来源快照与可重算 JSON/HTML。所有结果为预核对，不写数据库。
- 本轮 68 条候选额度中 8 条的绝对授权期通过 PDF 原页全文回验；19 个业务行中的
  10 个不同数值候选分别因业务归属不明 4、期间缺证 3、单位未识别 1、误提授权额 2
  被拦截。重复出现在多个业务行的报告合计不重复计数；未形成确定的数值匹配结论。
- 2026H1 复用晶科、中集、株冶、格力、大北农、博彦六家。初轮 54 条候选事实，
  修复后第二轮 44 条；两轮都是 dry-run，条数变化包含修复和模型漏提波动，
  不代表 44 条全部语义验收通过。库中仅六份 located 元数据，profiles=0。
- 线上 2025 报告与公告事实不回写。历史误提候选由 M5 规则先阻断；存量清理需
  单独列出 ID 和来源核验后处理。新提示词 `periodic-v2.5-actual-vs-authorization`，
  PDF 定位/表处理版本 `v2.4`。原 2025FY 每日发现、每六小时队列调度保持不变。
- 本次发现远端 `tests/test_periodic.py` 已截断损坏（30,012 字节），本地完整版本
  可运行；同步恢复完整测试文件并验证 Git blob 哈希，避免延续损坏文件。
- 详细证据、运行命令、剩余核验项与回滚见 `docs/worklogs/worklog_2026-09-11.md`。

## 7. 风险与已知局限

1. **模型共享额度**：MiniMax@Actions 已长期运行验证可达；公告、M4 与未来 M6 共享套餐额度，
   新管线必须分别设置批次上限、记录调用量并避免同时占满配额。
2. **事件分组 v1 是启发式**：同年同类追加额度会并入同一事件（多数场景合理）；
   跨年多期计划以标签年锚定。待真实数据验证后在 build_events v2 细化——派生表
   设计保证重算零成本。
3. **重建成本**：历史 5 年重抽约 1.5–2.5 万次 LLM 调用（多数公告 irrelevant 判定
   很便宜），MiniMax 年费套餐内预计可covered；逐年推进可随时观察用量。
4. **巨潮风控**：所有巨潮 workflow 共用 concurrency group 串行化；退避已内置；
   整轮失败等 1 小时幂等重跑。
5. **Supabase 免费档**：daily 每日写库天然保活；留意 Actions 断档。
6. **公开性**：anon 可读全库（自用接受 obscurity）；如需加口令在 M3 讨论。
7. **iFind 表时效**：季度刷新，退市/更名/性质变更在刷新间隔内滞后（可接受）。
8. **年报复杂表格证据**：当前正式前端只读取 `value_verified=true` 且
   `quote_verified=true` 的事实；跨页表头、单位继承和换行标题已支持，但新表型仍须
   先通过 POC 审计再扩张。
9. **风险来源异构与页面变动**：交易所、证监会及派出机构页面结构不同，适配器必须逐源
   测试、保存原始 URL/哈希，并允许单一来源故障时独立重试。
10. **衍生品相关性误判**：一般经营问询或处罚不得因公司曾做套保而进入风险案例库；
    必须由原文中的衍生品业务证据通过相关性闸门。SSE 小样已排除“证券期货市场诚信
    档案”、航运“舱位互换”、应收款“远期结算”、远期退换货、股票期权激励及
    “过渡期权益”等非衍生品语境。
11. **并行资源冲突**：M4 与 M6 可并行写各自数据域，但共享迁移编号、公司维表、
    Supabase 配额和 MiniMax 套餐；前端核心文件在数据契约稳定后串行接入。

## 8. 下次会话前的待补信息（视会话主题选带）

- 常备三件套：本文件 + docs/schema_snapshot.md + 最新一份 worklog
- R1 收口会话：verify.sql 全段输出 + 各 workflow 运行时长/异常截图
- 质量评测会话（R3）：2–3 份典型公告 PDF（商品/外汇/进展各一）+ 你手工认定的
  正确抽取值（金标准雏形）
- 前端会话（M3）：2–3 个你喜欢的参考站或风格描述 + 桌面/手机使用比例

## 21. M4a annual-report POC checkpoint (2026-07-20)

- Added migrations `002_periodic_reports.sql` and `003_periodic_hardening.sql`: report metadata,
  disclosure-level extraction, reported metric facts, RLS, explicit Data API grants, security-invoker
  views, and a fixed function search path. Supabase Security Advisor now reports zero findings.
- Deterministic sample: 30 A-share companies, split evenly across commodity, FX, and mixed hedging,
  with industry and ownership diversity. B-share handling is intentionally deferred after code/orgId
  mismatch was observed for 200553.
- Metadata discovery was changed from a capped full-market scan (10 minutes, only 4/30) to CNINFO
  code+orgId targeted queries (about one minute, 30/30).
- Two real PDFs were localized without LLM: JinkoSolar 289→15 pages and Beyondsoft 206→15 pages.
- One JinkoSolar report was extracted end to end in about 101 seconds: 18 reported metric facts;
  3 passed both literal-number and exact-quote checks, 15 table-derived quotes remain pending review.
- No annual-report schedule is enabled. Next gate: improve table evidence alignment, manually review the
  first two reports, then decide whether to expand from 2 to 30. See `docs/M4A_POC.md`.

## 22. M3 province and multi-year dashboard checkpoint (2026-07-21)

- Added the existing `province` dimension to event and announcement tables, detail drawers, full-result
  search, and UTF-8 CSV exports. No database migration was required because both read-only views already
  expose the company province field.
- Added a province coverage chart (Top 16 by distinct company count, with event count alongside it).
- Added one dashboard-wide year selector. It filters enterprise nature, scope, industry, province,
  approval, and field-quality charts while the year trend intentionally retains the complete time series.
- Live data verification: 2025 has 1,464 events / 1,321 companies and 1,443 rows with province; 2026 has
  1,812 events / 1,635 companies and 1,808 rows with province.
## 9. R1 checkpoint (2026-07-17)

- 2026 announcements backfill verified in the new Supabase project: 3,526 rows, covering 2026-01-01 through 2026-07-15.
- All 3,526 rows are currently `pending`; `extractions` is still empty by design.
- Next action: run `Extract Batch (LLM)` with `limit=300` for the first batch, inspect the result, then continue in batches.
## 10. R1 extraction checkpoint (2026-07-17)

- First LLM batch completed successfully: 360 extracted announcements, all with text length and PDF page evidence.
- Current queue: 360 `extracted`, 3,166 `pending`, no `failed` rows.
- Event derivation is active: 178 `hedge_events` and 360 `event_members` were rebuilt automatically.
- Continue `Extract Batch (LLM)` with `limit=300`; after pending reaches zero, run the full verification SQL and close R1.
## 11. R1 quota incident checkpoint (2026-07-17)

- Current data: 708 extracted, 2,678 pending, 139 failed, 1 skipped; 362 derived hedge events.
- The 139 failures share MiniMax HTTP 402 `insufficient_balance_error (1008)`. Pause extraction until the token plan key's available quota is confirmed.
- Recovery order: re-run probe, retry 30 failed rows, then resume 300-row batches after the small retry is stable.
## 12. M3 frontend preview checkpoint (2026-07-18)

- A real-data responsive preview is now merged under `web/`: overview metrics, event stream, announcement stream, filters, evidence drawer, quota table, and PDF links.
- The preview reads `v_ann_flow` and `v_events` with a publishable/anon key only; no service-role credential is shipped to the browser.
- GitHub Pages workflow is present in `.github/workflows/pages.yml`. Repository Pages still needs its Source set to `GitHub Actions` before the first public deployment.

## 13. M3 encoding and density fix (2026-07-18)

- Restored the frontend files as valid UTF-8 after identifying the initial GitHub connector upload transcoding issue.
- Tightened the white research-terminal layout with denser event rows, smaller masthead/metric cards, finer borders, and stronger table hierarchy while preserving mobile stacking.
- Verified the public read-only Supabase views remain available and merged the fix through PR #9.

## 14. M3 shadcn light data terminal direction (2026-07-18)

- Replaced the narrative hero and product-purpose copy with a direct real-data view titled “套保事件”.
- Adopted a shadcn/ui-inspired light system: white background, neutral colors, fine borders, small radii, compact controls, and strong information hierarchy.
- Preserved event/announcement switching, real metrics, filters, evidence drawer, and mobile layout.
- The implementation was synchronized and merged to `main` through PR #11; Pages redeployment is the remaining publication check.

## 15. R1 event rebuild primary-key fix (2026-07-18)

- `build_events.py` previously used the same `|p` suffix for every unmatched progress event under the same company/year/scope, allowing duplicate `event_key` values inside one rebuild batch.
- Unmatched progress keys now append the stable source `ann_id`; a pre-write duplicate-key guard was also added.
- The reported `PostgREST 409 / 23505` occurred after LLM extraction completed, during derived event rebuilding; no new LLM extraction is required for the already completed batch.
- Added a manual `Build Events` workflow so derived-event rebuilds can be retried without invoking the LLM extraction step again.

## 16. R1 recovery checkpoint after PR #11 (2026-07-18)

- Current queue: 1,067 extracted, 2,378 pending, 85 failed, 1 irrelevant, and 1 skipped announcement.
- The source layers remain intact: 1,068 extraction rows and 1,516 quota items.
- `hedge_events` and `event_members` are both empty because the failed full rebuild cleared the derived layer before the duplicate-key insert failed.
- Immediate recovery: run the new `Build Events` workflow on `main`, verify the derived counts, then resume 300-row extraction batches with `retry_failed=false`.

## 17. R1 event rebuild verified (2026-07-18)

- The standalone `Build Events` workflow completed successfully after the deterministic key fix.
- Verified state: 543 events, 1,067 event members, 350 multi-announcement events, zero orphan members, and zero hedge-related extractions without an event membership.
- Resume `Extract Batch (LLM)` with `limit=300`, blank date, and `retry_failed=false`; handle the 85 failed rows only after pending reaches zero.

## 18. R1 closed and M3 formal frontend v1 (2026-07-19)

- R1 queue is closed: 3,516 extracted, 5 irrelevant, 11 skipped, 0 pending, and 0 failed announcements.
- Derived layer rebuilt successfully: 1,721 hedge events across 1,515 companies, including 1,210 multi-announcement events.
- M3 visual direction is fixed as the shadcn-style dense workspace (A) with an on-demand research evidence drawer (C).
- The local frontend now reads all event rows with API pagination, provides search/filter/sort/page controls, lazy-loads the announcement stream, and fetches related announcement evidence only when an event is opened.
- Browser data access continues to use the publishable key and RLS-protected read-only views; no service-role credential is exposed. The formal v1 is pending source synchronization and Pages publication.

## 19. M3 dashboard and export workspace (2026-07-19)

- Replaced the non-interactive sidebar dimension labels with three real workspaces: dashboard, event research, and announcement flow.
- Added client-side aggregates for yearly company/event coverage, industry and enterprise-nature company coverage, scope and approval event distributions, and event-field completeness.
- Added UTF-8 CSV export for the complete current filtered result set in both event and announcement views.
- Dashboard aggregation reuses the fully paginated `v_events` payload, so this stage adds no schema, database-write, or LLM cost.
- GitHub Pages deployment completed successfully from commit `f4efcfef`; the public HTML, JavaScript, CSS, and UTF-8 Chinese text were verified online.

## 20. R2 unattended historical extraction (2026-07-20)

- 2025 backfill completed with 4,920 unique announcement candidates across all 12 months and zero duplicate artifact rows.
- `Extract Batch (LLM)` now runs every 6 hours at Beijing 04:30/10:30/16:30/22:30 and processes at most 600 pending rows per scheduled run.
- Empty queues skip LLM calls and event rebuilds; automatic runs never include failed rows.
- Eight consecutive failures trip a circuit breaker, leave untouched announcements pending, and mark the workflow red for inspection.
- Scheduled extraction shares the repository-wide `cninfo` concurrency group with daily/backfill/audit, so PDF downloads and announcement queries do not overlap.
- The scheduled Daily Pipeline now fetches announcements only; its LLM/build steps remain available on manual dispatch and no longer compete with historical scheduled extraction.

## 23. M3 frontend loading resilience hotfix (2026-07-21)

- Root cause: the initial page loaded every announcement status through 9 paginated requests solely to
  calculate one metric. Together with the 4 event pages, any request that remained pending left the
  interface on its static loading spinner indefinitely because fetch had no timeout.
- Replaced status enumeration with one exact `HEAD` count. This changes only the top “结构化公告” metric;
  the announcement workspace still lazy-loads complete rows, evidence, filters, details, and CSV exports.
- Added a 20-second request timeout, up to three attempts for transient network/429/5xx failures,
  page-by-page loading progress, a 1,000-page safety guard, and global initialization error reporting.
- Removed unused API fields and versioned HTML asset URLs to prevent mixed old/new HTML and JavaScript
  from browser or Pages cache.
- Real public-API bootstrap test passed in 5.4 seconds with 3,281 events and 6,763 extracted announcements.

## 24. 衍生品风险案例库设计检查点（2026-07-25）

- 产品边界：只收录与上市公司期货、期权、远期、掉期、互换、衍生品或套期保值业务
  直接相关的问询、监管措施、处罚、重大损失和权威历史案例；不做一般负面新闻库。
- 产品形态：独立风险案例库，共享 `companies`，但不混入公告事件或定期报告事实表。
- 数据来源：交易所问询/监管/纪律处分、证监会及派出机构处罚/监管措施、上市公司相关
  公告及可回溯到权威原始材料的历史事件。
- 首版必须自动化：官方来源发现 → 关键词召回 → 衍生品相关性闸门 → LLM 结构化抽取
  → 原文证据回验 → 幂等入库。人工仅做抽样验收；手工补充/纠错接口列为后期可选。
- 开发时序：M6a 数据管线可与 M4a 年报 POC 同步推进。两者使用独立迁移、脚本、
  workflow 和测试；迁移编号、公司维表、模型额度统一协调；同一前端模块不并行修改。
- 当前状态：需求与架构已写入 PRD v1.4；尚未创建风险案例数据库迁移、采集脚本、
  Actions 工作流或前端入口。

## 25. M4 定期报告口径与前端架构检查点（2026-07-25）

- 定期报告采用「报告级摘要 + 业务级明细」，不把套期会计等随期变化的事实写入
  `companies`，也不修改现有公告事件数据契约。
- 套期会计报告级状态固定为：已应用、未应用、混合应用、未明确披露、需复核；
  业务级明细记录类别、工具、方法、未应用原因、页码、原文和回验状态。

## 26. M4 正式前端 v0.1 与 40 份报告检查点（2026-07-29）

- 已抽取 40 份 2025FY 报告，形成 40 个报告级业务画像和 265 条数值事实；正式前端
  仅展示数值与引文均已回验的事实，当前未回验事实为 0，精确重复组为 0。
- 生产站新增独立“计划与实际”工作区，按公司×报告×业务范围拆行，支持搜索、年份、
  商品/外汇/利率、套期会计与证据状态筛选，并提供右侧证据详情和 PDF 原文入口。
- 期末衍生金融资产、期末衍生金融负债、期末公允价值净额分别展示；净额仅在同口径
  资产/负债同时可得时勾稽计算，不把报告级损益强行分摊到商品或外汇业务。
- 修复显式多报告提取被默认 `limit=1` 截断、跨页衍生品表头和单位丢失、利率掉期被误分为
  外汇、正文“实际产生损益”换行后漏提四类通用问题，并增加回归测试。
- 珠海港跨页表补回 7 条事实；广宇集团依据年报原文改为“已应用现金流量套期”；
  *ST生物仍保留一项会计政策与业务表述口径的人工判断。
- 本阶段为 **M4 正式前端 v0.1**。达到 120 家优先样本、完成分层人工抽检并稳定筛选/
  导出后升级为 M4 v1.0；公告计划与实际值的自动口径判定属于 M5，当前只显示候选关联。
- 正式前端已由提交 `1962304b` 发布，Pages 工作流成功；如需整体撤回本次发布，
  以发布前 `main` 提交 `9cf4a726` 为回退基线，禁止强推，使用反向提交恢复。
- 晶科能源 2025 年报样本确认未应用套期会计，方法为空，原文未披露未应用原因；
  不得推断其未应用原因。
- 模糊的 `period_pnl` 口径必须拆分：公司披露衍生品综合损益（可能含浮动）、
  处置衍生金融工具投资收益、公允价值变动损益分别记录；衍生金融资产、负债和净额
  也分别记录。
- 定期报告新增期末保证金事实，记录金额、报告日、列示科目、受限状态、业务范围、
  对手方和证据；公告“保证金最高占用额”与年末保证金余额只做 B 级期末快照核验。
- 「计划与实际」主表将期末保证金、公允价值资产、公允价值负债和公允价值净额拆为
  四列。报告级资产/负债合计不得复制为分类事实参与汇总。
- 晶科样本两组勾稽成立：处置投资收益 + 公允价值变动损益 = 综合损益；
  衍生金融资产 - 衍生金融负债 = 期末净账面价值。
- M4 表格解析下一门槛是保留单元格坐标、修正购入/售出列错位并完成数字、引文、
  勾稽三重验证；未通过的数值不能进入图表或 M5。
- 前端将在左侧新增独立「计划与实际」工作区，采用高密度主表 + 右侧证据详情；
  套期会计作为其中的核心维度，不单独设顶级入口。现有「套保事件」和「公告原流」
  保持不变。
- 先在 `web-demo/periodic-actuals/` 制作固定样例的独立本地 Demo；用户确认后才接入
  Supabase 和正式 `web/`。设计基准见
   `docs/superpowers/specs/2026-07-25-periodic-actuals-workspace-design.md`。

## 26. M4 v1.5 契约与六份验证批次（2026-07-26）

- Supabase 已应用 `m4a_periodic_v15_contract`：报告级套期会计字段、事实层级与上下文字段、
  新损益/保证金/资产负债类型，以及业务级 `periodic_hedge_accounting_items` 均已上线；
  RLS、显式授权和 Security Advisor 已验收。
- 安全默认样本改为 6 家验证集；30 家仍保留为下一道 POC 闸门，不自动扩量。
- 定位器升级至 `v2.2`：分别保留业务、套期会计、投资收益、公允价值变动损益、OCI、
  衍生金融资产、负债、保证金和公司专属品种页，并确保 15 个候选页都实际进入模型正文。
- 年报抽取升级为 `periodic-v2.1-multipass` 四段短输出；修复 `LLM_THINKING=off`
  未显式发送 disabled、长 JSON 截断重复重试、横线误判为 0、损失/会计括号负号回验问题。
- 六份验证集均已完成流程。中集 22 条数值中 11 条双回验，格力 7/7，株冶 0/9，
  晶科旧契约 3/18；大北农与博彦当前无可靠数值。流程闸门通过，但表格质量闸门未通过。
- 下一步不扩到 30 份：先逐份人工核验 6 家，重点修复中集/株冶表格单元格与引文对齐、
  晶科旧契约迁移，以及大北农/博彦的无数值判定。

## 27. M4 年报证据规则 v2.2（2026-07-26）

- 年报取证改为程序可独立下载并渲染指定页面；人工截图仅用于下载受限、OCR 失败或
  阅读器页码偏移等例外情况。
- 提示词升级为 `periodic-v2.2-evidence`，明确覆盖“报告期实际损益情况”中的平仓与
  持仓损益，并禁止将千元、万元、亿元、万美元、亿美元换算成基础单位。
- 新增确定性损益句式兜底；株冶 P30 商品衍生品损益 `-366,065,852.86 元` 已双回验入库。
- 株冶 P31 已区分最高保证金 `5.45亿元`、商品最高合约价值 `32.70亿元` 和外汇最高
  合约价值 `1.7亿美元`，纠正了单位换算及保证金/名义本金错分。
- 新增零值单位约束，删除中集 P48 由 `0.00%` 错配出的 3 条金额零；“千元”并非
  中集引文未通过的原因，复杂表格仍需单元格坐标对齐。
- 选择性短批次空结果不再删除旧事实，防止模型偶发空响应造成数据回退。

## 28. M4 六份样本质量闸门通过（2026-07-27）

- 定位器升级至 `v2.3`，抽取契约升级至 `periodic-v2.3-tablecells`。
- 标准衍生品表按单元格坐标和表头读取；同页多表分别识别单位，跨页公允价值表可延续
  表头；合并口径自动排除母公司财务报表项目注释。
- 未通过数值与引文双回验的事实不入库；完整重跑清理旧 `period_pnl`，避免新旧口径并存。
- 会计政策和业务表不再作为实际应用套期会计的充分证据；空白“现金流量套期储备”模板
  不得误判为当期应用。
- 六份样本最终 71 条数值事实，71 条全部双回验：中集 18、格力 14、大北农 10、
  博彦 0、株冶 12、晶科 17；30 份审计时删除株冶 1 条同页同语义重复事实。
- 套期会计结论：格力已应用现金流量套期；大北农、株冶、晶科未应用；博彦当期无
  衍生品投资；中集只披露政策，保守记录为未明确披露。
- 六份样本质量闸门通过。下一步进入 30 份 POC，仍以小批量运行、失败率/耗时记录和
  异常版式复核为边界，不直接扩至全上市公司历史年报。

## 29. M4 三十份年报 POC 完成（2026-07-27）

- 30/30 份 2025FY 年报完成定位和抽取；其余 24 份按 4 个六份批次执行，无 OCR、
  下载或定位失败。
- 数据库现有 198 条定期报告数值事实，198 条全部完成数字与引文双回验；未回验事实、
  完全重复组和披露状态待复核均为 0。
- 披露分布为：23 份有数值、6 份明确提及但无数值、1 份未提及；套期会计业务明细
  22 条，待复核及引文未回验均为 0。
- 补齐多行稀疏表头、财务附注续表投资收益、明确衍生品附注纠正披露状态、同页语义
  去重等规则；排除普通交易性金融资产收益和通用会计政策误入。
- 中稀有色与航民股份候选页已由程序自行渲染核查；博彦“无数值”和大北农数值/未应用
  原因均已确认。本轮不要求用户逐份检查 30 份；下一步生成少量分层人工验收包，
  通过后冻结 v2.3 规则并决定扩量。

## 30. M4 人工验收与 120 家优先池（2026-07-28）

- 人工验收辉隆股份、生益科技、航民股份、中稀有色、博彦科技五份边界样本：
  辉隆确认未应用套期会计；生益的 `-9,950,713.48 元` 改列衍生品处置损益；
  航民排除黄金租赁保证金，并纳入黄金/白银 T+D 投资收益但保留“套保目的未明确”；
  中稀有色改为“提及无数值”，普通交易性金融资产及缺少实际套保证据的衍生工具损益
  不作为套保实际损益；博彦确认报告期无衍生品投资，通用政策不代表实际应用。
- 数据库校正后仍为 30 份报告、197 条数值事实，197 条数字与引文全部回验；
  五份人工样本 `review_status=accepted`。后续抽取默认跳过 accepted 金标准，只有显式
  `--force-reviewed` 才允许覆盖。
- 提示词升级为 `periodic-v2.4-reviewed-boundaries`：黄金租赁/融资担保保证金不得作为
  衍生品保证金，T+D 明确衍生交易可纳入但不得擅自认定套保目的；只有衍生金融工具
  附注、没有实际套保业务上下文时，披露状态进入复核而非自动判为有套保数值。
- 扩量池设为 120 家，商品、外汇、商品+外汇各 40 家，并强制包含原 30 家金标准。
  选择器新增公司主表外键校验；元数据采集支持“2025年年度报告/2025年度报告”两种
  标题，并在同公司同期存在原版和修订版时只保留修订版。
- 120/120 家已取得 2025FY 规范年报元数据；首批 10 份候选页定位成功，无 OCR 或空
  候选页。新增样本按小批量提取和审计推进，不一次性消耗全部模型额度。
- 扩量首批发现模型可能只返回 `<think>` 而没有正文。解析层现将“无 JSON/仅思考正文”
  与“已开始但截断的 JSON”分开：前者最多退避重试两次，后者仍立即停止，防止同一
  长输出重复消耗。
- 优先池新增样本已完成 7 份：新增 53 条数值事实，数字/引文未回验 0、语义重复 0、
  套期会计明细待复核 0；全库现有 37 份已抽取报告、250 条数值事实。
- 扩量探针已修复：套期会计“适用/不适用”勾选方向反转、`百万元` 单位缺失、科目前
  编号造成的语义重复、结构化状态与摘要冲突，以及标准衍生品表“投资收益”列漏取。
- 中国船舶据 P214–215 确认为已应用套期会计：外汇业务为公允价值套期、商品业务为
  现金流量套期；宝钢 P28 数值单位为百万元；东方盛虹补入商品和外汇投资收益两项。
- 当前不直接跑完剩余优先池。先继续已定位的 3 份，再按小批次审计；人工只核验程序
  无法消除的业务边界，不要求逐份检查全部扩量样本。
- 2026-07-29 人工确认爱柯迪与东方盛虹：爱柯迪 P146 的 `100 元` 期货保证金保留为
  期末事实，但不扩展报告级商品业务范围；东方盛虹报告级保持已应用套期会计，商品为
  现金流量套期，外汇业务记为未明确披露而非混合应用。两份均已标记为 `accepted`，
  人工接受样本累计 7 份。德创环保、天奈科技摘要已同步修正。

## 31. M4 正式前端 v0.2 与 2025 年扩量口径（2026-07-29）

- “计划与实际”新增“导出当前结果”：导出完整的当前搜索和筛选结果，不受屏幕可见行
  限制；CSV 使用 UTF-8 BOM，并保留报告、公司、地区、类别、品种、工具、公告候选、
  交易流量、保证金、衍生金融资产/负债/净额、三类损益、套期会计、证据与 PDF 字段。
- 主表新增保守的同口径聚合：只有指标、事实层级、类别、币种、单位和时间口径均相同，
  且每个非空分项可由品种或列示科目明确区分时才求和；详情抽屉仍保留全部分项、页码和
  引文。报告级多事实可能同时包含合计与分项，因此不自动相加；口径不兼容时继续显示
  “N 项事实”，不擅自合计。
- 锐新科技 2025FY 的数据库事实本身正确，旧前端只是没有聚合多分项。修复后商品行显示
  购入 `3,505.10 万元`、售出 `3,558.64 万元`、公允价值变动损益 `53.54 万元`；
  铜、铝分项仍可在证据详情查看。“综合损益”继续保持未披露，不以公允价值变动或 OCI
  代替。
- 2025 年当前数据库口径：公司主表 5,524 家；120 家优先池已有 121 条规范年报元数据
  （含 1 条同公司同期版本记录），40 家已抽取，剩余约 80 家；2025 年套保事件涉及
  1,812 家公司，可作为正式扩量第一波的上限候选，不等于最终需要调用模型的数量。
- 按已测单份端到端约 101 秒估算，优先池剩余 80 份纯串行模型时间约 2.2 小时，计入
  退避、重试和质量审计后预计 3–5 小时计算时间，并预留半至一个工作日完成分层抽检。
  若对 1,812 家候选全部调用模型，纯模型时间约 51 小时，实际预计 60–80 小时；若盲目
  对 5,524 家全量调用则约 155 小时纯模型时间，效率与成本均不合理。
- 正式流程从现在起可按“小批量自动定位 → 仅相关报告调用模型 → 每批质量审计”启动；
  先完成 120 家优先池作为正式质量闸门，再执行全市场确定性定位和候选收缩，不一次性
  对全市场年报调用 LLM。
- 前端 v0.2 已由提交 `fa475393` 非强制快进至 `main`；发布前回退基线为
  `57089bf2`。线上资源版本为 `v=20260729-2`，计划与实际 52 行及锐新科技三项合计
  已验收。

## 32. M4 年报安全自动批处理（2026-07-29）

- 120 家优先池改为每 6 小时自动推进：北京时间 `00:45、06:45、12:45、18:45`
  启动，每轮先定位最多 12 份，再抽取最多 6 份。
- 自动查询硬过滤 `fiscal_year=2025` 和 `report_type=annual`，不会在本轮完成后误处理
  同公司其他年度或半年报。
- 定时任务固定使用 `config/annual_priority_2025.csv`，继续与公告任务共用 `cninfo`
  并发锁；不取消正在运行的任务。若多个任务同时等待，GitHub 可能只保留最近一个
  pending，下一定时周期会继续补处理。
- 定位器默认只处理 `discovered`。下载、模型、解析或写库异常的报告标记为 `failed`，
  当前批次失败停止，后续定时任务自动跳过，避免同一异常报告循环消耗 Token。
- 定位下载和完整抽取都会在实质工作前持久化领取报告；即使 runner 被强制终止或超时，
  报告也保持 `failed`，不会在下一轮再次自动计费。前端只把 `extracted` 报告构建为
  展示行，中断产生的部分写入不会展示，人工恢复时按既有替换规则重建。
- 高级 CLI 的选择性 `--pass` 重跑同样先隐藏报告，成功后恢复其原状态；硬终止时停留
  在 `failed`。失败快照与隔离说明分别尽力写入，不会相互遮蔽原始异常。
- 手动 `locate` 增加 `retry_failed` 选项；只有人工核查后明确勾选，才重新定位失败报告。
  手动 `extract` 仍需勾选 `confirm_llm`，人工接受的 `review_status=accepted` 金标准继续
  默认保护。
- 仓库变量 `PERIODIC_AUTO_ENABLED=false` 可暂停定时年报任务；变量不存在或值不为
  `false` 时默认启用。优先池完成后定时任务正常空跑，不覆盖既有结果。
- 本轮只修改工作流、年报定位/抽取状态机和测试，不修改数据库结构、RLS、公告流程或
  前端展示。

## 33. M6a 风险案例基础纵向切片（2026-07-30）

- Supabase 已应用迁移 `m6a_derivative_risk_cases`，建立
  `risk_source_documents`、`derivative_risk_cases`、`risk_case_documents`、
  `risk_case_evidence` 四张独立表；全部启用 RLS，anon/authenticated 只读，
  service_role 具备 16 项表级 CRUD 权限。迁移后 Security Advisor 为 0 告警。
- 上交所官方监管信息适配器已接入公开 JSONP 接口，当前支持监管问询和监管措施两类，
  兼容顶层 `result` 与旧式 `pageHelp.data`，强制官方 HTTPS 原文链接，并处理 UTF-8、
  分页、重试及无原文链接记录。
- `fetch_risk_documents.py` 默认 dry-run，可下载 PDF/HTML 正文、执行确定性相关性闸门、
  生成带命中片段的 CSV 快照；仅显式 `--write` 时才按 `source_doc_id` 幂等 upsert。
  未知或退市公司代码在写入前置空，避免公司主表外键阻塞官方文档留存。
- 新增手动 `Risk Cases POC (SSE)` workflow。默认不写库；写入必须同时选择
  `write=true` 并填写 `I_UNDERSTAND`。M6a POC 阶段暂不设定时触发，也不调用 LLM。
- 真实 dry-run 已读取 75 份监管措施和 75 份问询函正文，下载失败 1 份。初始规则暴露
  “证券期货市场诚信档案”、舱位互换、应收款远期结算、远期退换货、股票期权激励与
  过渡期权益等误报；加入回归规则后，这 150 份不再误入候选。它们是来源与精度压力
  测试，不是正式案例样本，数据库四表目前均为 0 行。
- 完整 Python 回归 121 项通过；M6 新增契约测试 18 项，覆盖表结构、RLS/权限文本、
  JSONP、分页、URL、候选/窗口内相关性边界、候选准备、去重、公司外键安全与
  workflow 写入护栏。候选召回与 320 字符窗口内规则确认分开记录，正式案例仍须模型
  与证据回验。
- 下一切片按同一契约接入 SZSE、CSRC/派出机构来源，再扩大 2024 年至今的来源扫描，
  形成至少 50 份真正的衍生品风险候选；随后接 LLM 风险分类、官方引文回验与人工分层
  抽检。达到相关性精确率不低于 90% 且每个正式案例均有官方证据后，才完成 M6a 并进入
  M6b 历史扩展、定时增量和前端。

## 34. M6a Tavily 新闻风险线索 POC（2026-08-01）

- 新闻搜索只承担召回，不承担事实认定；结果写入独立私有表 `risk_media_leads`，不混入
  官方来源文档或正式风险案例四表，也不向当前前端开放。
- Tavily 固定使用 news/basic，不请求答案、全文或图片；每次最多 12 组、每组 10 条，
  北京时间 08:15 与 20:15 各运行一次，理论月度上限 744 credits。
- 采集器、查询配置或媒体 workflow 变更时只运行本地契约测试，不自动消耗 Tavily credits；
  Secret 与真实接口由手动 dry-run 验证，定时任务使用固定写库口径。
- 线索必须在标题或同一句局部语境内同时命中衍生品词和风险词，正文还须有已发生语义；
  “若、可能、一旦”等假设性风险提示排除。URL 规范化后按哈希幂等去重，多查询命中合并。
  写库时按代码或最长公司全称匹配公司主表，未匹配线索保守保留为待核实。
- `TAVILY_API_KEY` 只存在于 GitHub repo Secrets/本地 `.env`。手动运行默认 dry-run；
  定时运行只写私有线索，不调用 MiniMax，不产生正式案例。

## 35. M6a Tavily 历史新闻回填（2026-08-01）

- 回填范围为 2000—2025 年，12 组查询按年份从新到旧建立 312 个年度窗口；每次最多处理
  12 个窗口、每窗口最多 10 条。年度窗口满额自动拆四个季度，季度满额仅记录饱和状态。
- `risk_media_backfill_windows` 保存断点、尝试次数、结果/线索数和 credit 消耗；失败最多重试
  3 次，运行超过 3 小时可恢复。先写幂等线索再完成窗口，避免中断漏数。
- 窗口通过数据库函数原子领取；媒体 URL 再次命中时只合并来源与命中词，不覆盖人工复核状态。
  写库模式强制每窗口 10 条，批次内任一失败都会让 Actions 标红并保留后续重试状态。
- 增量监测调整为每日北京时间 08:15 一次，历史回填每日 20:45 一次，两者共用
  `risk-media-tavily` 并发锁。首轮年度回填理论 312 credits，增量理论 372 credits/月。
- 回填只增加私有媒体候选，当前前端与正式风险案例库均不读取；后续仍需官方来源反查和证据回验。

## 36. 全项目进度复核与风险案例监控前端设计（2026-08-01）

- Supabase 实时复核：公司 5,524 家，公告 18,508 条，公告抽取 18,429 条，套保事件
  8,227 个；2025—2022 年公告均已处理至无 pending，2022—2023 年仍有 7 条 failed，
  2021 年尚未回填。
- M4 的 120 家 2025FY 优先池现有 88 家已抽取、32 家已定位；另有 1 条旧版报告因同公司
  同期已有更新版而跳过。数据库有 535 条数值事实，全部通过数值和引文双回验，并有
  77 条业务级套期会计明细。最新定时批次成功处理 6 家，后续继续每 6 小时自动推进。
- M6a 正式风险案例四表、SSE 适配器、Tavily 增量监测和 2000—2025 历史回填均已部署；
  本次复核时正式案例、媒体线索和历史窗口仍为 0，首轮历史回填等待北京时间 20:45
  定时启动。Supabase Security Advisor 为 0 告警。
- 用户确认在左侧工作区增加“风险案例监控”。先制作固定样例的本地高密度表格 Demo，
  生产页面只展示具有官方证据链的正式案例，绝不展示私有 Tavily 候选。
- 生产入口在至少 50 份官方候选、抽检精确率不低于 90%、至少 10 个正式案例且关键字段
  引文全部回验后开放。设计基准见
  `docs/superpowers/specs/2026-08-01-risk-case-monitoring-workspace-design.md`。

## 37. M6b-1 风险案例监控本地 Demo（2026-08-01）

- 新增隔离的本地入口 `web-demo/risk-cases/index.html`，不访问生产数据库，不修改
  `web/`，也不向线上左侧导航暴露空入口。
- Demo 使用 6 条明确标注为虚构演示数据的正式案例形态，覆盖重大衍生品损失、保证金
  与流动性、超授权/内控、衍生品会计与信息披露、授权不一致、偏离套保目的等边界。
- 页面包含 5 个工作区导航、4 项紧凑指标、关键词/年份/风险类型/来源机构/案例状态筛选、
  当前结果 CSV 导出、高密度 10 列主表，以及事件事实—监管文档链—逐字段证据右侧抽屉。
- 纯逻辑保持独立：金额严格区分 null 与 0，保留原币种/单位；筛选条件取交集；监管文档
  按日期排序；CSV 带 UTF-8 BOM 且不包含媒体候选层。
- 新增结构与逻辑测试。自动浏览器因本地 `file://` URL 安全策略不能导航，本轮不虚报
  视觉验收；结构、行为和语法自动检查完成后，由用户打开本地入口进行视觉确认。完整
  Python 回归 143 项通过；全部前端 Node 回归通过，真实公开 API 启动读取 8,227 个事件、
  18,348 条结构化公告，49 个前端引用节点全部解析。
- M6a 上线闸门保持不变：至少 50 份官方候选、抽检精确率不低于 90%、至少 10 个正式
  案例且关键字段均有已回验官方引文，才连接正式数据并开放生产入口。

## 38. M6 正式案例首批召回口径（2026-08-02）

- 用户已确认风险监控 Demo 的整体布局可以进入正式实施；Demo 继续与生产前端隔离，
  达到质量闸门前不开放线上空入口。
- 首批真实案例不限定最近五年，也不按主观标准筛选“证据最完整”的案例。只要存在直接
  涉及上市公司已发生衍生品风险事实的官方原文，就可以进入官方候选文档层。
- 官方来源包含交易所问询/监管措施/纪律处分、证监会及派出机构文件，以及公司在交易所
  或法定披露渠道发布的损失公告、回复、整改和定期报告；媒体与搜索摘要仍只作私有线索。
- 正式实施采用“官方来源直接扫描 + 媒体/已知事件反查官方原文”双通道，统一写入现有
  官方文档契约。先完成 1—3 个真实案例的端到端纵向切片，再扩大到 50 份官方候选、
  10 个正式案例及 90% 候选精确率的线上质量闸门。
- 允许单份官方文件支撑首批案例，但前端展示的每个关键字段必须有可定位、可回验的官方
  引文；官方原文未覆盖的字段必须保持“未披露”，不得由媒体报道或模型推断补齐。

## 39. M6 风险监控双层公开数据口径（2026-08-02）

- 用户确认缺少官方文件时，合格媒体报道也可以在公开风险工作区展示，但必须明确标注
  “媒体报道／未核实”并保留媒体名称、日期和原文链接。
- 原始 `risk_media_leads` 和历史窗口仍为 service_role 私有，不直接开放。新增独立公开
  媒体投影，只发布已匹配上市公司、同一语境命中衍生品与已发生风险、具有明确 HTTPS
  来源且不属于论坛/股吧/匿名自媒体的安全字段。
- 前端采用统一列表、双证据层级：`官方文件／已核实` 与 `媒体报道／未核实`。正式案例数
  和媒体线索数分别统计，CSV 导出证据级别、核实状态和来源，不把媒体线索计入正式案例。
- 找到官方原文并形成正式案例后，列表以正式案例为主行，媒体报道转为补充来源并停止重复
  计数；误报、撤回或来源失效的媒体记录从公开投影撤下，但保留私有审计记录。
- 媒体公开层不降低正式案例上线闸门。50 份官方候选、10 个正式案例和不低于 90% 的官方
  候选精确率继续独立计算。

## 40. M6 媒体未核实公开层落地（2026-08-02）

- 新增 `risk_media_reports` 与 `risk_media_report_sources` 两张公开投影表；原始
  `risk_media_leads` 和 `risk_media_backfill_windows` 继续只允许 service_role 访问。
  anon 对公开两表读取成功，对两张原始表返回 401；Supabase Security Advisor 为 0 告警。
- 发布器只读取已存储的私有候选，不抓全文、不调用 MiniMax。它要求上市公司代码/名称、
  日期、HTTPS URL、白名单媒体，以及同一局部语境中的衍生品词和已发生风险词；论坛、股吧、
  匿名来源、官方域名和假设性风险提示均拒绝公开。
- 真实首轮共检查 2 条私有候选：江特电机 2025-12-28 新浪财经报道通过并形成 1 条公开
  媒体记录和 1 条来源记录；另一条因缺少可匹配公司而拒绝。连续执行两次后仍为 1/1，
  幂等验证通过。该记录只标注“媒体报道／未核实”，不计入正式官方案例。
- 增量监测与历史回填在写库模式后自动运行公开发布器；GitHub push 仅执行测试，不调用
  Tavily，也不消耗搜索 credits。Demo 已增加双证据筛选、分层指标、媒体来源抽屉和带来源
  字段的 CSV 导出，生产 `web/` 与线上导航没有改动。
- 本次发布前远端回退基线为 `749797e9b43d1415efa22c10be1b48f33c778faa`。若新提交需整体
  撤回，应从该基线创建反向提交或回退分支，不强推 `main`。
- 发布前完整回归通过：159 项 Python 测试、风险 Demo/定期报告 Demo/生产计划与实际/
  正式前端结构等 6 组离线 Node 测试，以及真实公开 API 启动测试；启动测试读取 8,237 个
  事件和 18,495 条结构化公告。19 个发布文件的密钥值扫描无命中，生产 `web/` 不在范围内。
- 下一步按独立计划完成 1—3 个真实官方案例纵向切片：媒体/已知事件反查官方原文，补齐
  SZSE、CSRC 与 CNINFO 适配器，写入官方四表并逐字段回验引文；正式上线闸门保持不变。

## 41. 公告事件额度来源回退修复（2026-08-02）

- 根因不在 LLM：鹏辉能源 2026-04-29 原计划和 2026-07-09 调额公告已经正确抽取商品/
  外汇额度，但 2026-07-24 股东会决议只写“议案通过”。旧聚合规则无条件选择最高审批
  公告作为额度来源，因此事件快照为空，期限和额度在前端显示“未披露”。
- 事件阶段与额度来源现已解耦：阶段仍取最高审批层级；额度优先取最高审批层级中至少包含
  一条非空且 `amount_verified=true` 金额的最近计划公告。股东会未重列金额时回退到同事件
  最近额度公告；全事件无可验证金额时才保留最高审批层级的纯文本额度行。
- 修复同时把 `page` 和 `quote_verified` 写入事件额度快照，避免抽取层已回验、事件详情却
  显示待回验。新增 3 个回归测试，分别覆盖无金额股东会回退、空金额行不得遮蔽已回验金额、
  页码和引文回验字段保留。
- 生产事件层已全量重建：8,237 个事件、18,495 个成员，孤儿成员 0、相关公告未挂靠 0；
  原先 44 个“事件额度为空但成员有额度”问题降为 0，额外发现的 16 个“空金额行遮蔽已
  回验金额”问题也降为 0。没有重新调用 LLM。
- 鹏辉能源 2026 事件现在保持“股东大会通过”，额度来源回退到 2026-07-09 调额公告，
  恢复 8 条额度和有效期限：商品保证金 3 亿元/合约价值 20 亿元，外汇保证金 4.5 亿元/
  合约价值 30 亿元，综合保证金 7.5 亿元/合约价值 50 亿元。
- 完整回归通过：162 项 Python 测试、6 组离线 Node 测试和真实公开 API 启动测试；启动
  测试读取 8,237 个事件、18,495 条结构化公告。

## 42. M4 2025 年年报正式扩量（2026-08-08）

- 第一阶段正式分母固定为 `hedge_events.anchor_year=2025` 的 1,812 家公司、2,015 个事件，
  并固化为 `config/annual_formal_2025.csv`。快照为 1,812 个唯一代码、无空代码；后续公告
  新增不会在本阶段运行中改变分母。
- 真实数据检查发现正式池中有 18 家 B 股公司，另有 44 家尚未进入 `companies` 主表；两类
  公司均属于 1,812 家事件分母，不能沿用早期 POC 规则排除。元数据写入前会以正式池名称、
  行业和企业性质补齐最小公司主表记录，满足 `periodic_reports.code` 外键，不修改表结构。
- 正式池当前基线为：已发现 109 家、已提取 108 家、失败 1 家、待发现 1,703 家、人工接受
  6 家。生产前端现有 119 家全部保留；其中 11 家不属于 `anchor_year=2025` 正式分母，仍可
  展示和导出，但不计入本轮扩量进度。
- 定时流程保持每 6 小时运行，改为“全市场 2025 年年报元数据扫描并按正式池过滤 → 定位
  最多 48 份 → 提取最多 18 份 → 输出公司级进度”。前后进度均生成 JSON 诊断快照；初始
  两批稳定且人工抽查无系统性问题后，才评估把提取上限提高到 24。
- 全市场发现不是单个年度查询，而是先按自然季度分为四个窗口；任一窗口达到巨潮 300 页
  上限且仍有后续结果时自动按日期二分，直到查询完整或缩至单日后明确报错。该保护修复了
  早期 full 扫描只覆盖查询前缀、重复运行也无法补齐后段公司的问题。
- 提取器不再因单份报告失败终止整批：失败报告写入 `failed` 并继续下一份；本批累计 3 份
  失败时熔断剩余 LLM 调用、保留已成功结果并让 Actions 明确标红。`failed` 继续不自动重试，
  手动工作流新增可选 `report_id`，用于显式恢复单份报告。
- 南钢股份 600282、report_id `1225011770` 仍是唯一已知失败报告；正式发布后先用显式入口
  恢复。若再次失败，保留失败状态和错误证据，不阻塞其余正式池公司。
- 修订版发现不会自动隐藏已 `extracted` 或 `review_status=accepted` 的旧版报告；只有未验收
  旧版会转为 `skipped`。进度中的人工接受数按规范报告公司去重，不会因同公司多个版本超过
  100%。手动 `report_id` 只接受单个 6—20 位数字，拒绝逗号和 PostgREST 过滤表达式。
- 本轮不修改 Supabase schema、RLS、公告流程或前端字段契约。Supabase 2026 年 breaking
  changes 检查未发现影响现有 PostgREST 表读写的事项；新表默认不暴露的变更与本轮无关。
- 发布前完整回归为 178 项 Python 测试、6 组离线 Node 前端结构/逻辑测试和真实公开 API
  启动测试全部通过；真实启动读取 9,220 个事件和 20,545 条结构化公告。

## 43. M4 正式扩量远端文件完整性修复（2026-08-09）

- 2026-08-09 状态复核发现，正式扩量发布后的 5 次定时任务均在读取
  `config/annual_formal_2025.csv` 时触发 UTF-8 解码错误，后续元数据发现、定位和提取
  因前置步骤失败而全部跳过，数据库因此继续停留在 119 家展示公司、正式池内 108 家。
- 根因是发布大文件时经过了有输出长度限制的本地中间层，不是正式池生成器、GitHub Actions
  或 Supabase 数据问题。受影响的远端文件包括正式池 CSV、`docs/PROJECT.md`、
  `scripts/extract_periodic_reports.py` 和 `tests/test_periodic.py`；本地完整文件及回归测试未损坏。
- 修复发布改为固定字节分块读取，在内存重组 Base64 后直接调用 GitHub 插件创建 Blob；
  分支更新前必须逐文件核对 GitHub Blob SHA 与本地 `git hash-object`，避免“提交成功但文件
  内容不完整”再次发生。
- 本轮只恢复远端文件完整性并补充日志，不修改数据库结构、年报字段契约、正式池范围、
  每批定位 48 份／提取 18 份的参数或前端展示逻辑。

## 44. M6 风险案例监控正式前端与误报闸门（2026-08-11）

- 产品决策调整为“真实数据早期上线”：正式站可以在官方案例为 0 时如实展示已通过闸门的
  `媒体报道／未核实` 记录。50 份官方候选、10 个正式案例和不低于 90% 精确率继续作为
  官方采集管线扩量目标，不再作为前端入口的开关。
- 媒体发布器新增公司身份一致性、已发生事实与重要性三重校验，并支持重新评估既有公开
  记录。39 条候选预演结果为 2 条保留、37 条排除、2 条既有误报撤回；生产公开层最终保留
  江特电机和仙乐健康各 1 条，包钢/惠科公司错配与玲珑轮胎泛分析已标记 `dismissed`。
- 新增 `009_risk_public_readonly.sql`：六张公开风险表对 `anon`/`authenticated` 仅保留
  `SELECT`，`risk_media_leads` 与 `risk_media_backfill_windows` 无浏览器权限；八表 RLS
  全部启用，Supabase Security Advisor 为 0 告警。
- 正式站左侧新增“风险案例监控”，同时读取官方四表和公开媒体两表；官方案例优先去重，
  支持公司/代码、年份、风险类型、来源、状态、证据层级筛选，高密度列表、右侧来源与证据
  详情、UTF-8 CSV、加载/重试/错误状态和移动端布局。浏览器代码不查询私有媒体表。
- 本地浏览器实测显示 0 条官方案例、2 条媒体记录、2 家公司；2025 年筛选缩至 1 条，
  详情来源和未核实提示正确，390px 页面无横向溢出。真实 API 风险启动约 2.1 秒，主站启动
  读取 9,221 个事件和 20,546 条结构化公告。
- 回归结果：188 项 Python 测试、7 组离线 Node 测试和 2 组真实公开 API 启动测试全部通过。
  下一步继续 M6a 官方原文纵向切片，不用为了前端展示手工录入案例。

## 45. M6a 首批官方风险案例纵向切片（2026-08-11）

- 新增确定性发布器 `scripts/publish_official_risk_cases.py`，复用已经采集并由 MiniMax 抽取的
  巨潮官方公告；只对最终入选 PDF 做一次下载和原文逐字定位，不重复调用 LLM。发布器拒绝
  管理制度阈值、假设风险、明确未发生损失及普通汇兑损失，并以稳定 `case_key` 幂等写入。
- 首批正式入库 3 个官方衍生品重大损失案例：江特电机（官方披露实际损失达到重大标准，
  原文未披露精确金额）、豪森智能（1,268.39 万元）和天宇股份（1,549.80 万元）。官方四表
  均为 3 行／3 条关系／3 条证据，每个案例至少 1 份官方文档和 1 条已通过引文与数值回验的
  页级证据；缺少精确金额的江特电机保持空值，不用媒体报道或模型推断补齐。
- 江特电机媒体记录已转为 `officially_corroborated` 并关联正式案例；正式前端以官方案例为
  主行、媒体为补充来源，避免重复计数。数据库仍有 2 条公开媒体记录，但页面合并后应展示
  3 个官方案例加 1 个独立媒体线索。
- 新增 `Risk Official Cases` 工作流：北京时间每日 09:35 自动运行，默认最多发布 3 个符合
  严格闸门的案例；手动写入仍需 `write=true` 与 `I_UNDERSTAND` 双确认。工作流与其他风险
  来源共用 `risk-sources` 并发锁，并上传不含密钥的 JSON 诊断快照。
- 生产写入后真实公开 API 启动测试约 2.2 秒，读取 3 个官方案例、2 条媒体记录与 2 个媒体
  来源；主站启动测试读取 9,221 个事件和 20,546 条结构化公告。Supabase Security Advisor
  保持 0 项。
- 完整回归为 200 项 Python 测试、7 组离线 Node 测试和 2 组真实公开 API 启动测试全部通过。
  下一阶段继续补齐 CNINFO／深交所／上交所／证监会官方来源并扩大候选抽检；50 份官方候选、
  10 个正式案例和不低于 90% 候选精确率仍是 M6a 的扩量闸门。

## 46. M6a 交易所官方来源双轨扩展（2026-08-11）

- Track A 已在本地完成正式案例发布器的增量批次修复：先排除已经存在的 `cninfo:<ann_id>`，再应用批次上限；全部候选均已发布时作为正常空批次结束，不再让每日任务失败。生产发布后预计新增台华新材和焦作万方 2 个已通过 PDF 原文核验的案例，正式官方案例由 3 个增至 5 个；本检查点不提前宣称已写库。
- Track B 新增深交所官方来源适配器，并把采集器扩展为 `sse`、`szse`、`all` 三种模式。上交所继续使用官方查询接口；深交所经真实页面排查确认由浏览器调用 `/api/report/ShowReport/data`，因此适配器读取官网 JSON 报表接口及官方 PDF 主机，而不是误解析没有数据行的静态 HTML 外壳。
- 交易所采集只写 `risk_source_documents` 候选层，不会自动创建 `derivative_risk_cases`。单一来源失败时，另一来源的快照和成功写入仍被保留，失败正文标记为 `failed`。每天北京时间 10:10 自动运行最近 30 个自然日的重叠窗口；手工写入仍需 `write=true` 与 `I_UNDERSTAND` 双确认。
- 本地真实 dry-run：上交所 33 份文档，0 候选、33 无关、0 失败；深交所 35 份文档，1 候选（多氟多监管函）、34 无关、0 失败。正式风险页面的官方文档请求增加 `status=extracted`，候选池增长不会被浏览器整池读取。
- 发布候选验证：211 项 Python 测试、7 组离线 Node 测试全部通过；真实风险页启动为 3 个官方案例、2 条媒体记录、2 个媒体来源，约 2.8 秒；主站启动为 9,221 个事件和 20,546 条结构化公告。GitHub 发布、Actions 写入、5 案例生产核验、幂等复跑及 Security Advisor 结果记录在 `docs/worklogs/worklog_2026-08-11-3.md`，未完成项不得提前写成成功。

## 47. M4 年报自动任务吞吐优化（2026-08-13）

- 2025FY 正式池当前公司级进度为：目标 1,812 家，已发现 1,767 家，已抽取 378 家，已定位待抽取 448 家，待定位 938 家，待发现 45 家；另有 1 家抽取失败和 1 家需要 OCR。生产前端包含早期池外样本，因而当前展示公司总数为 389 家。
- 运行记录确认旧任务每天四轮均稳定抽取 18 家，8 月 10—12 日每天各新增 72 家；但每轮约 1 小时 50 分钟主要耗在重复全市场元数据扫描，真正的 18 家 LLM 抽取通常只需约 8 分钟。
- 自动调度拆分为两种模式：每天北京时间 05:20 仅执行一次全市场 2025 年报元数据扫描；北京时间 00:45、06:45、12:45、18:45 的四轮队列仅执行进度快照、定位最多 48 家和串行抽取最多 36 家。
- 手工 metadata/locate/extract 入口、cninfo 并发锁、三次失败熔断、单报告失败隔离、显式失败重试、LLM_THINKING=off、正式池范围和数据库结构均保持不变。理论抽取上限由 72 家/天提高到 144 家/天，实际吞吐需由发布后的 Actions 记录确认。
