# 课堂快问 · 云托管版

一个给课堂现场用的“单题实时问卷”：老师在固定入口创建一个问题，学生扫码匿名作答，老师端实时看到提交数、选项分布、逐框回答和中文词云。

本版是**免费网站托管版**：部署到 [Railway](https://railway.com/)，得到一个固定的 HTTPS 地址；**不需要本机长期运行，不需要内网穿透**。

部署后地址形式：

```text
https://<你的域名>.up.railway.app/admin      ← 固定发布入口（首次进入输入口令）
https://<你的域名>.up.railway.app/f/<短ID>   ← 学生填写链接，二维码里只有这个地址
```

> 我无法代替你注册 GitHub / Railway 账号，所以这里不能直接给出一个已经上线的网址；按 [RAILWAY_DEPLOY.md](RAILWAY_DEPLOY.md) 部署后，你会得到上面形式的固定地址。部署只需要一个 GitHub 仓库、一个 Railway 项目和一块持久化卷。

---

## 界面预览

截图中的域名/地址为本地验收地址；实际部署后所有链接会自动使用你的 Railway 公开域名。

| 发布端登录 | 发布台：词云与实时统计 |
| --- | --- |
| ![发布端登录](docs/screenshots/admin-login.png) | ![发布台词云](docs/screenshots/admin-dashboard.png) |
| **选项分布** | **学生填写页（手机）** |
| ![选项分布](docs/screenshots/option-chart.png) | ![学生填写页](docs/screenshots/student-fill.png) |

![新建问卷](docs/screenshots/create-survey.png)

---

## 1. 老师怎么用（简洁版）

1. 打开固定发布入口：`https://<你的域名>.up.railway.app/admin`
2. 第一次进入时输入部署时设置的 `ADMIN_KEY` 口令。之后同一浏览器最长 12 小时内不需要重复输入。
3. 点击“新建”，输入问题并选择类型：
   - **开放文本**：设置 1–5 个作答框，学生端显示对应数量的文本框；
   - **单选**：填写 2–10 个选项；
   - **多选**：填写 2–10 个选项，学生可以选多个。
4. 点击“发布并生成二维码”。右侧会出现二维码和学生短链接：
   - 投屏二维码；
   - 或点“复制链接”发到班级群；
   - 或下载 SVG / PNG。
5. 学生扫码或打开链接，匿名作答。提交后会看到“已收到”，同一台设备可以点“再提交一份”。
6. 发布台每 2.5 秒自动刷新：总提交数、最近提交、选项占比图、词云、按作答框分开的回答列表。
7. 下课后点击“关闭问卷”，学生端就不能再提交；之后可以随时“重新开放”。“删除”会连同全部回答一起永久删除，无法恢复。

**固定入口 `/admin` 不会出现在二维码里**；二维码和短链接只有 `/f/...`。学生页面没有任何发布功能。

---

## 2. 一次性免费部署

完整、逐步的部署步骤见 **[RAILWAY_DEPLOY.md](RAILWAY_DEPLOY.md)**。概括如下：

1. 把本目录（干净的源码目录）上传到 GitHub 仓库；
2. Railway → New Project → Deploy from GitHub repo，选择该仓库；
3. 在 Railway 项目里添加持久化卷，挂载路径填 `/data`；
4. 在 Service 的 Variables 里设置 `ADMIN_KEY`、`SECRET_KEY`、`DATA_DIR=/data`、`HOST=0.0.0.0`、`COOKIE_SECURE=1`；
5. 生成 Railway 公开域名，把 `PUBLIC_BASE_URL` 设为 `https://<域名>`；
6. 重新部署后打开 `https://<域名>/admin`。

仓库里已经准备好：

- `Procfile`：`web: python app.py`
- `.python-version`：`3.12`
- `requirements.txt`：固定的 Python 依赖
- 本地化的 ECharts / echarts-wordcloud，不依赖 CDN

### 权限方式：首次输入口令

- 发布入口是固定的 `/admin`，**不在 URL 中携带口令**；
- 首次访问时显示口令输入页，输入值与环境变量 `ADMIN_KEY` 比较；
- 成功后写入签名的 HttpOnly 会话 Cookie，最长 12 小时；
- 未登录访问发布 API 返回 401；
- 学生入口 `/f/<短ID>` 不需要登录。

### 环境变量

| 变量 | 用途 |
| --- | --- |
| `ADMIN_KEY` | 发布端口令（必填，建议 24 位以上随机字符串） |
| `SECRET_KEY` | 会话签名密钥（必填，另一个随机字符串） |
| `DATA_DIR` | 云端设为 `/data`，与持久化卷的挂载路径一致 |
| `HOST` | 云端设为 `0.0.0.0` |
| `COOKIE_SECURE` | 云端设为 `1` |
| `PUBLIC_BASE_URL` | Railway 公开域名根地址，例如 `https://xxx.up.railway.app` |
| `PORT` | 不用设置，Railway 自动注入 |
| `RAILWAY_PUBLIC_DOMAIN` | Railway 自动注入；`PUBLIC_BASE_URL` 未设时程序会自动回退使用它 |

### 为什么选 Railway

- Railway Free 计划 $0/月，包含每月 $5 用量额度，**无需信用卡**；Free 计划提供 0.5 GB 持久卷（适合本项目的 SQLite），服务无流量休眠、请求到来时自动唤醒。
- 新账号有 30 天 Free Trial；试用结束后如继续免费用，按提示切换到 Free 计划并重新部署（Free 计划本身不设到期时间）。免费计划不含自定义域名，使用 Railway 自动生成的固定域名即可。
- Render 的免费 Web Service 本地文件系统不是持久卷；Vercel Hobby 的 Serverless 文件系统是临时的，SQLite 需要额外接外部数据库。对“免费 + 持久化 SQLite + 环境变量 + Git 部署”这个组合，Railway 最合适。

参考：[Railway 定价](https://railway.com/pricing)、[Railway 卷文档](https://docs.railway.com/volumes)。

---

## 3. 词云逻辑（本版重点调整）

**原则：尽量少拆词、多保留词组；短回答优先作为完整词条；仅对明显过长的句子做必要切分；不按单字或随意短词切碎。**

### 3.1 处理步骤

每个**非空作答框**是一个单位：

1. **规范化但不分词**：
   - NFKC 统一全角/半角；
   - 去掉 URL、邮箱和不可见格式字符；
   - 合并空白，删除两个汉字之间的空格（“人工 智能”→“人工智能”）；
   - 英文字母统一小写（“AI”与“ai”合并）；
   - 只去掉首尾的标点和空白，**保留中间原本的措辞**。
2. **短回答整条保留**：清理后长度不超过 **16 个字符**的回答，不经过 jieba 分词，直接作为一个完整词条。例如：
   - “人工智能”
   - “我喜欢人工智能和机器学习”
   - “数据分析和可视化”
   - “机器学习真的很有趣”
   - “machine learning”
3. **只有超过 16 个字符的回答才切分**：
   - 首先在标点/符号处断开；
   - 仍过长的部分再用 jieba 按词语边界切成不超过 16 字的片段；
   - 不在字的中间切，片段长度不小于 2，避免单字碎片；
   - 去掉片段首尾的纯功能词（如“的/了/我觉得/然后”），保留片段中间的完整措辞；
   - 过长的英文句子也会按长度上限切成较短的英文片段。
4. **过滤整条无信息回答**：纯标点、纯符号、空字符串，以及“不知道 / 我觉得 / 的”等纯口头语不会进入词云。
5. **统计词频**：同一词条在多少个回答框中出现，权重就是多少（允许多次提交，按提交份数统计）。最多显示前 40 个词条。

### 3.2 取舍说明

- **保留整句的代价**：不同说法会分别计数，例如“人工智能”和“我喜欢人工智能和机器学习”是两个词条，词云不会自动把它们归并成一个关键词。这是“少拆词、保留原话”的直接结果。
- **长句切分的代价**：超过 16 字才切分，切出来的片段大致保留原句连续内容，但可能落在略显生硬的位置。这是为了不让长句占满词云、也不退回按词频拆碎。
- **断句优先标点**：长句有逗号/句号时，优先在标点处断开；没有标点时再依靠 jieba 词语边界。
- **词典文件**：
  - `data/custom_words.txt`：每行一个词；只在**切分超长回答**时帮助 jieba 保持词组完整，不影响短回答整条保留；
  - `data/extra_stopwords.txt`：每行一个“要整条忽略”的词或短句，只有整个候选词条与它完全一致时才过滤。例如写了“老师”，不会把“老师讲解”一起删掉。
  - 修改后重新部署生效。云端持久卷第一次启动时，会从仓库的 `data/` 复制这两个文件到卷里。
- **词云图**：ECharts + echarts-wordcloud，本地文件；标题、颜色图例、高频词条列表、悬浮词频、响应式布局、系统中文字体栈。字号由词频映射，另对长词条设置字号上限，避免长句挤占版面；颜色按词频档位分为三档。
- **已知局限**：没有语义合并、情感分析或实体识别；纯数字、单个汉字如果本身是完整回答且不是口头语，会保留；长句切分质量取决于 jieba 词典。

---

## 4. 数据与持久化

- 数据库：SQLite 单文件。云托管时：

  ```text
  DATA_DIR=/data  →  /data/classroom.db（Railway 持久化卷）
  ```

- 本地开发默认是 `data/classroom.db`。
- 问卷、回答、开关状态都在数据库里；重新部署或重启服务不会丢失，前提是 Railway 卷保持挂载。
- 学生端只保存回答内容和提交时间，不保存姓名、学号、IP、User-Agent 或设备标识；不写 Cookie、不使用 localStorage；不做防重复提交。
- 管理员会话使用签名的 HttpOnly Cookie（12 小时）。`COOKIE_SECURE=1` 时只通过 HTTPS 发送。
- 详细云部署和卷操作见 [RAILWAY_DEPLOY.md](RAILWAY_DEPLOY.md)。

---

## 5. 本地开发（可选，不需要用于云托管）

本地预览只用于开发测试，**不需要**内网穿透，也不要把本地 `.env` 上传到 GitHub。

```powershell
.\setup.ps1            # 创建 .venv、安装依赖、复制 .env.example 为 .env
# 编辑 .env：填 ADMIN_KEY / SECRET_KEY，本地 PUBLIC_BASE_URL 用 http://127.0.0.1:8000
.\start.ps1
```

然后打开 `http://127.0.0.1:8000/admin` 并输入 `ADMIN_KEY`。

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # 编辑 ADMIN_KEY、SECRET_KEY
python app.py
```

> 项目根目录故意不放 `start.sh`：Railway 的新构建器会把根目录里的 `start.sh` 当成 Shell 应用入口。云端启动只使用 `Procfile` 中的 `web: python app.py`。

本地测试不需要隧道；如果 `PUBLIC_BASE_URL` 为空，发布台会提示尚未配置公网地址，创建问卷仍可用但不会生成二维码。

---

## 6. 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖：

- 固定 `/admin` 登录页、正确/错误口令、非 ASCII 口令、会话与退出；
- 登录写操作的自定义请求头校验；
- 问卷创建校验、三种题型提交校验、重复提交、关闭/重新开放、删除；
- 固定发布入口权限、二维码接口、XSS 转义；
- 短语优先词云：短回答不拆词、标点/空白/大小写规范化、纯口头语过滤、超长句子按 16 字上限切分且无单字碎片、自定义词条过滤、英文短语空格保留；
- `RAILWAY_PUBLIC_DOMAIN` 自动回退、持久化卷目录首次启动时复制默认词表；
- 重启后 SQLite 数据保留。

---

## 7. 安全与已知限制

- `/admin` 登录页没有账号体系、没有验证码和登录限速；安全依赖足够长的 `ADMIN_KEY`。请使用随机口令并只在 Railway 环境变量中保存。
- 这是一次性课堂工具：服务保持公开期间，知道发布口令的人都能进入发布台；课堂结束后建议关闭问卷，必要时删除 Railway 项目。
- 问卷发布后不支持编辑题目和选项；需要改题请新建并关闭旧问卷。
- 没有防重复提交；统计单位是提交份数，不是去重人数。
- 免费计划会休眠，第一次访问可能较慢；免费计划不含自定义域名。
- 修改题目或选项后无法保留旧题目的结构；删除问卷不可恢复。
- UI 保持不变；新增了固定入口的登录页，以及词云说明文字的更新。
- 第三方托管和网络日志可能记录访问元数据；应用数据库不记录学生身份信息。请遵守你所在学校/地区的数据与隐私要求，不要把本工具用于高利害考试。

---

## 8. 项目结构

```text
.
├─ app.py                     # Flask 应用、管理员口令会话、API、二维码、统计
├─ wsgi.py                    # 通用 WSGI 入口（Railway 按 Procfile 启动）
├─ constants.py               # 业务常量（含词云 16 字上限、Top 40）
├─ database.py                # SQLite 连接、建表
├─ text_analysis.py           # 短语优先词云算法（jieba 只在超长时切分）
├─ requirements.txt           # Python 依赖
├─ Procfile                   # Railway 启动命令：web: python app.py
├─ .python-version            # 3.12
├─ .env.example               # 本地开发配置模板（不是云上配置）
├─ RAILWAY_DEPLOY.md          # 完整 Railway 部署步骤
├─ setup.ps1 / start.ps1      # 本地开发用（Windows）
├─ data/
│  ├─ custom_words.txt        # 超长句切分时的自定义词典
│  ├─ extra_stopwords.txt     # 整条忽略的口头语
│  └─ classroom.db            # 本地运行后生成（云上在持久卷 /data 中）
├─ templates/
│  ├─ admin_login.html        # 固定 /admin 的口令输入页
│  ├─ admin.html              # 发布台
│  ├─ survey.html             # 学生填写页
│  ├─ home.html / message.html / base.html / _brand.html
├─ static/
│  ├─ css/app.css / login.css
│  ├─ js/admin.js / survey.js
│  ├─ vendor/                 # ECharts / wordcloud 与许可证
│  └─ img/favicon.svg
├─ tests/test_app.py          # 18 项测试
└─ docs/screenshots/          # README 里的预览截图
```

---

## 9. 第三方组件

| 组件 | 版本 | 许可 |
| --- | --- | --- |
| Flask | 3.1.2 | BSD-3-Clause |
| Waitress | 3.0.2 | ZPL-2.1 |
| jieba | 0.42.1 | MIT |
| segno | 1.6.6 | BSD-3-Clause |
| python-dotenv | 1.1.1 | BSD-3-Clause |
| Apache ECharts | 5.5.1 | Apache-2.0（`static/vendor/LICENSE.echarts.txt`） |
| echarts-wordcloud | 2.1.0 | ISC（npm 包元数据；项目：https://github.com/ecomfe/echarts-wordcloud） |

前端库均保存在 `static/vendor/`，运行时不向 CDN 发起请求。
