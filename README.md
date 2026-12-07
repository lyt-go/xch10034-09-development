# 重大动物疫病防控系统

防疫员、检疫员和兽医主管共同管理养殖场免疫接种和疫情排查，记录抗体检测结果和扑杀处置，核验免疫密度后按防控方案启动应急响应。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py    通用查询/导出/登记/动作接口
│   ├── app/routers/correction.py  年度总结更正手续接口
│   ├── app/services/<key>.py      每个模块独立领域逻辑
│   ├── app/services/summary_correction.py  更正台账（发布版本/签领/撤回回执）
│   ├── app/services/base.py       共享服务骨架
│   ├── tests/                     更正手续领域与接口测试
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 养殖场登记 | `farm_register` | 场户档案 | 场户编号、场户名称、所在区域 |
| 疫苗管理 | `vaccine_manage` | 疫苗档案 | 疫苗名称、疫苗类型、生产厂家 |
| 免疫记录 | `immunity_record` | 免疫档案 | 关联场户、畜种、疫苗名称 |
| 抗体检测 | `antibody_test` | 检测报告 | 关联场户、样品编号、检测病种 |
| 疫情报告 | `outbreak_report` | 疫情档案 | 报告来源、疑似病种、发生场户 |
| 扑杀处置 | `cull_disposal` | 处置档案 | 关联疫情、扑杀畜种、扑杀数量 |
| 疫区划定 | `epidemic_zone` | 疫区档案 | 关联疫情、疫点范围、疫区范围 |
| 检疫监督 | `quarantine_check` | 检疫档案 | 检疫对象、检疫畜种、检疫数量 |
| 消毒灭源 | `disinfect_work` | 消毒记录 | 消毒对象、消毒范围、消毒药剂 |
| 流行病学调查 | `monitor_survey` | 流调档案 | 调查病种、调查区域、调查户数 |
| 应急物资 | `emergency_supply` | 物资档案 | 物资名称、物资类型、数量 |
| 人员培训 | `personnel_train` | 培训记录 | 培训主题、培训对象、培训讲师 |
| 实验室认证 | `lab_accredit` | 认证档案 | 实验室名称、认证项目、认证机构 |
| 信息报送 | `data_reporting` | 报送档案 | 报送单位、报送内容、报送时间 |
| 跨境联防 | `cross_border` | 联防档案 | 联防区域、参与单位、联防措施 |
| 扑杀补偿 | `compensation_fund` | 补偿档案 | 关联疫情、补偿对象、扑杀数量 |
| 风险评估 | `risk_assessment` | 评估报告 | 评估对象、评估病种、风险因素 |
| 年度总结 | `annual_summary` | 总结报告 | 总结年份、免疫密度、疫情次数 |

## 年度总结更正手续

年度总结发布后如需更正，走独立的「年度总结更正」台账（运行期模块 `summary_correction`，
不在 18 个预置业务模块和运营概览内），维护三类互相引用的凭据：

- 发布版本 `published_versions`：同一「总结年份 + 接收单位」最多一份 `current` 现行版本；
- 签领回执 `signoff_receipts`：接收方签领凭据，撤回后原编号仍可查阅，但失效、不能再当现行凭据；
- 撤回签领回执 `withdrawal_receipts`：编制人发起更正时签发，接收员凭原签领凭据办完
  追回（`retrieved`）或更正归档（`correction_filed`）后，编制人才能发布更正版，接收方再签领新版。

关键规则：

- 撤回只作用于指定年度、指定接收单位的那一份发布版本；其他年度的归档仍可读取。
- 撤回与晚到的旧签领回包交错时，所有写操作在单个 `BEGIN IMMEDIATE` 事务内裁决，
  晚到旧签领登记为 `stale_late` 留痕失效，同一家单位不会同时有两份现行版本/两份有效签领。
- 信息报送里指向已撤回/已替代版本的旧办理入口会被收回（动作接口回 `ok=false` 并给出办理指引），
  普通报送事项不受影响。

接口前缀 `/api/summary-correction`：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/overview` | 三类凭据台账总览 |
| GET | `/archive` | 归档核对，标注每份材料能否作为现行版本 |
| POST | `/withdrawals` | 编制人撤回指定年度+接收单位版本，签发撤回签领回执 |
| POST | `/signoffs` | 接收方签领；指定已撤回版本号即登记晚到失效签领 |
| POST | `/signoffs/settle-late` | 撤回前点击、应答迟到的在途签领导达后定性 |
| POST | `/withdrawals/resolve` | 接收员凭原签领凭据办追回 / 更正归档 |
| POST | `/corrected-versions` | 撤回办结后发布更正版 |
| POST | `/lookup` | 凭原签领号/撤回号查关联接收事项、撤回回执与现行去向 |

前端在侧边栏「年度总结更正」页面（路由 `/summary-correction`）办理上述全流程。

## 测试

```bash
cd backend
WORKBENCH_DB=/tmp/workbench_test.sqlite3 .venv/bin/python -m unittest discover -s tests
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断；更正台账的业务异常
  `CorrectionError` 在路由层统一转成 `ok=false` 回执，不抛 500。
- 写操作都经过 `store.edit` 的单事务，跨模块交错时由数据库事务顺序裁决状态。
