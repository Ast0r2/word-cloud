# 部署到 Railway（免费托管、固定网址）

本项目的云托管版可以直接部署到 **Railway 的 Free 计划**。部署完成后你会得到一个固定的 HTTPS 网址：

```text
https://<你的域名>.up.railway.app/admin      ← 老师发布入口（固定，不把口令写在网址里）
https://<你的域名>.up.railway.app/f/<短ID>   ← 学生填写链接，二维码里只有这个地址
```

整个过程需要你登录 **GitHub** 和 **Railway** 两个账号（都需要自己注册，第三方账号无法由程序代建）。不需要本机长期运行，不需要内网穿透，也不需要信用卡。

> 下面的 Railway 界面名称和免费额度以 2026-12 的官方页面为准；平台界面可能微调。参考链接见文末。

---

## 0. 为什么选 Railway

本项目用 SQLite 保存问卷和回答，云端部署必须有一块**重启/重新部署后仍在的磁盘**。在几个常见免费方案中：

- **Railway Free**：$0/月，包含每月 $5 用量额度，**不需要信用卡**；Free 计划提供 1 个项目、最多 3 个服务、每服务最高 1 vCPU / 0.5 GB 内存，以及 **0.5 GB 持久卷**。服务没有流量时会在 5–10 分钟后休眠，下一次请求自动唤醒。对“一个老师、一次课堂”的小应用完全够用。
- **Render**：免费 Web Service 的本地文件系统不是持久卷；要持久保存 SQLite 通常需要另加持久磁盘或外部数据库。
- **Vercel**：Hobby 适合静态/Serverless，函数文件系统是临时的；要持久化仍需要接外部数据库，部署也更复杂。
- **PythonAnywhere**：免费账号也能持久化 SQLite，但需要手动配置 WSGI；本项目的云托管首选是更接近 Git 部署流程的 Railway。

新注册的 Railway 账号通常会先进入 **30 天 Free Trial**（含一次性 $5 额度，无需信用卡）；试用结束后，如果还想继续免费用，需要在 Railway 的 Plans 页面选择 **Free** 并按提示重新部署。按官方说明，Free 计划本身不设到期时间；正式上课只使用一次时，试用期内通常已经足够。

> Railway 免费计划不含自定义域名；使用 Railway 生成的 `*.up.railway.app` 域名即可，这个域名在服务不删除的情况下是固定的。

---

## 1. 把代码放进 GitHub（代码仓库）

当前项目文件夹 `课堂快问-云托管版` 就是为部署准备好的干净目录：

- 不包含 `.env`、`.venv`、缓存或任何密钥；
- 已经包含 `Procfile`、`.python-version`、`requirements.txt` 和本地化的前端依赖；
- `data/` 目录里的两个词表是默认配置，不是数据库；数据库会在云端首次启动时创建。

### 1.1 最省事：在 GitHub 网页上传（推荐）

1. 登录 GitHub，点击右上角 **+ → New repository**。
2. 填写仓库名，例如 `classroom-poll`；选择 Private 或 Public 都可以；**不要**勾选 “Add a README file”，然后创建仓库。
3. 在新建好的空仓库页面，点击 **uploading an existing file**。
4. 打开 `课堂快问-云托管版` 文件夹，**全选这个文件夹里面的文件和子文件夹**，拖到 GitHub 的上传区域：
   - 要包含：`app.py`、`constants.py`、`database.py`、`text_analysis.py`、`wsgi.py`、`requirements.txt`、`Procfile`、`.python-version`、`.env.example`、`.gitignore`、`templates/`、`static/`、`data/`、`README.md`、`RAILWAY_DEPLOY.md`、`tests/`、`docs/`、`setup.ps1`、`start.ps1`；
   - **不要**多套一层文件夹：确认 GitHub 仓库首页直接能看到 `Procfile`、`requirements.txt` 和 `app.py`，而不是 `课堂快问-云托管版/Procfile`；
   - **不要**上传 `data/classroom.db`、`.env`、`.venv`、`__pycache__`、`jieba.cache`（这些本来就不在干净目录里）。
5. 等待文件上传完成，在 Commit changes 里写一句说明（例如 `Deploy classroom poll`），点击 **Commit changes**。

> 上传后建议在 GitHub 仓库里确认 `Procfile`、`.python-version`、`requirements.txt` 都在根目录。`.python-version` 是隐藏样式文件名的普通文本文件，里面是 `3.12`。

### 1.2 如果你熟悉 Git

在本机进入项目根目录后执行：

```bash
git init
git add .
git commit -m "Initial cloud deployment"
git branch -M main
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
```

`.gitignore` 已经排除了 `.env`、`.venv`、数据库和缓存；不要把密钥提交到仓库。Windows 上如果没有安装 Git，可以使用 GitHub Desktop，或直接用上面的网页上传方式。

---

## 2. 在 Railway 创建项目并部署代码

1. 打开 [Railway](https://railway.com/)，用 GitHub 账号登录并完成注册。
2. 点击 **New Project**（或 **Deploy a new project**）。
3. 选择 **Deploy from GitHub repo**。
4. 第一次使用时 Railway 会要求给它的 GitHub App 授权。选择你的代码仓库；如果列表里没有，点击 **Configure GitHub App** 授权后再回来。
5. 选择刚才创建的仓库。Railway 会新建一个 Service，并自动检测 Python 项目：
   - 它安装 `requirements.txt` 里的依赖；
   - 它按照根目录的 `Procfile` 启动：`web: python app.py`；
   - `.python-version` 指定 Python 3.12。
6. 初始部署可能因为还没有 `ADMIN_KEY` 而启动失败（日志里显示“未配置 ADMIN_KEY”），这是正常的；继续下一步设置变量即可。构建日志在 Service 的 **Deployments** 里可以看到。

> 如果部署平台没有读取到启动命令，进入 Service → **Settings → Deploy → Custom Start Command**，手动填 `python app.py`。通常不需要这一步。

---

## 3. 添加持久化卷（SQLite 数据库）

**建议在开始收集真实学生回答之前完成这一步**，否则数据只写在临时容器里，重新部署会丢失。

1. 进入你的 Railway 项目画布。
2. 按 `Ctrl+K` 打开命令面板（macOS 用 `Cmd+K`），搜索并选择 **Add Volume**；也可以直接在项目画布空白处右键，选择添加 Volume。
3. 在弹出界面里选择要挂载的 Service（就是刚才部署的课堂快问服务）。
4. **Mount path** 填写：

   ```text
   /data
   ```

5. 确认创建。Railway 会把这块卷挂到该服务的 `/data`，并重启服务。

之后在环境变量里设置 `DATA_DIR=/data`，程序会把 SQLite 数据库写到：

```text
/data/classroom.db
```

只要这个 Railway 项目还在、卷还挂在这个服务上，重新部署和重启服务都会保留数据。免费计划每项目最多 1 个卷、最大 500 MB，足够本应用使用。

> 卷只能挂载到一个 Service；本应用按单实例设计，正好合适。不要在 Volume 创建后随意换挂载路径。

---

## 4. 配置环境变量

在 Railway 中打开你的 Service → **Variables**。可以逐项添加，也可以使用 **Raw Editor** 一次粘贴下面几行（换成你自己的值）：

```dotenv
ADMIN_KEY=<你的发布端口令>
SECRET_KEY=<你的会话签名密钥>
DATA_DIR=/data
HOST=0.0.0.0
COOKIE_SECURE=1
PUBLIC_BASE_URL=https://<你的域名>.up.railway.app
```

说明：

| 变量 | 是否必填 | 用途 / 取值 |
| --- | --- | --- |
| `ADMIN_KEY` | 必填 | 发布端口令，只有老师知道。首次打开 `/admin` 时输入；至少 20 位随机字符，不要用 `123456` |
| `SECRET_KEY` | 建议必填 | Flask 会话签名密钥。应使用另一个长随机串；不填会每次启动随机生成，导致重启后要重新登录 |
| `DATA_DIR` | 必填（云托管） | 设为 `/data`，与 Volume 的挂载路径一致 |
| `HOST` | 必填（云托管） | 设为 `0.0.0.0`，Railway 才能把公网请求转发进容器 |
| `COOKIE_SECURE` | 强烈建议 | 设为 `1`，让发布端登录 Cookie 只在 HTTPS 下发送 |
| `PUBLIC_BASE_URL` | 必填或自动 | 填 Railway 生成的完整域名，如 `https://xxxx.up.railway.app`。目录里不要带 `/admin`、`/f` 或末尾斜杠 |
| `PORT` | **不要设置** | Railway 会自动注入，本程序会使用它 |
| `RAILPACK_PYTHON_VERSION` | 可选 | 若构建时 Python 版本不对，设为 `3.12`（Railpack 构建器） |
| `NIXPACKS_PYTHON_VERSION` | 可选 | 同上；Railway 使用旧 Nixpacks 构建器时使用 |

生成两个随机串（任选一个方法）：

- 用你常用的密码管理器生成两个不同的随机字符串（建议 24 位以上，包含大小写字母和数字）；
- Windows PowerShell 生成一段 64 位随机十六进制串：

  ```powershell
  -join ((1..2) | ForEach-Object { [guid]::NewGuid().ToString('N') })
  ```

  运行两次，分别作为 `ADMIN_KEY` 和 `SECRET_KEY`；也可以用其他安全随机工具。

> 如果暂时没有 `PUBLIC_BASE_URL`，本程序会在 Railway 上自动回退读取平台注入的 `RAILWAY_PUBLIC_DOMAIN`；但建议按第 5 步显式填写，避免误解。  
> 任何变量修改后，确认 Service 重新部署（Railway 通常会自动触发；没有自动触发就点一次 Deploy/Redeploy）。

---

## 5. 生成固定域名并填入 PUBLIC_BASE_URL

1. 打开 Railway 项目中的课堂快问 Service。
2. 进入 **Settings → Networking**。
3. 在公开网络区域点击 **Generate Domain**（生成域名）。
4. Railway 会给你一个 `https://<某个名字>.up.railway.app` 地址，复制它。
5. 回到 **Variables**，把 `PUBLIC_BASE_URL` 设置为这个地址（只填根地址，不带 `/admin` 或 `/f`）。
6. 重新部署（Redeploy）。建议用**无痕窗口或手机流量**验证公网访问。

发布入口固定为：

```text
https://<你的域名>.up.railway.app/admin
```

第一次打开会显示“进入发布台”的口令输入页。它的权限方式是：

> **首次输入口令**：`/admin` 是固定入口，不带 key；首次访问时输入环境变量 `ADMIN_KEY` 的值，验证成功后写入签名的 HttpOnly 会话 Cookie，最长保留 12 小时。  
> 不是“无须口令直接进入”，也不是把固定 key 放在 URL 里。发布口令不会出现在网址、二维码或学生页面。

学生二维码里的链接只使用公开域名下的：

```text
https://<你的域名>.up.railway.app/f/<8位短ID>
```

不会包含 `/admin`、`ADMIN_KEY` 或会话信息。

---

## 6. 第一次验证（建议在上课前完成）

1. 打开 `https://<你的域名>.up.railway.app/admin`；
2. 输入 `ADMIN_KEY` 进入发布台；
3. 新建一道题并发布，右侧应出现二维码和学生链接；
4. 用手机（建议使用移动数据，而不是连接校园 Wi-Fi）扫描二维码或打开链接；
5. 匿名提交一次，再回到发布台确认统计和词云会每 2.5 秒自动更新；
6. 在 Railway 里对服务点一次 **Redeploy**，等它启动后刷新发布台，确认刚才的问卷和回答还在（验证 `/data` 卷和 `DATA_DIR` 正常）；
7. 确认无误后，可以删除这条测试问卷，再发布正式问题。

---

## 7. 免费计划的使用注意

- 免费计划的服务在 5–10 分钟没有网络流量后会自动休眠，**下一次访问会先唤醒服务**，可能等待几秒到几十秒。建议上课前 5–10 分钟先打开一次 `/admin`；发布台开着时它会自动轮询，通常能保持服务处于唤醒状态。
- 免费计划每个项目最多 1 个卷、500 MB；SQLite 数据库很小，但请不要往卷里放大量文件。
- 免费计划不含自定义域名；使用 Railway 自动生成的域名即可，该域名不变，二维码也不用每次更换。
- 以 Railway 当前实际页面为准：计划、额度和试用期可能变化。新账号的 30 天试用结束后，若继续使用，请按提示切换到 Free 计划并重新部署。
- 这是一个一次性课堂工具：问卷、回答和词云都在你的 Railway 项目里。下课后建议在发布台点“关闭问卷”；如果不希望继续保留，可在 Railway 里删除项目（删除后数据不可恢复）。
- 不要删除或重新创建挂载卷，除非你确认数据可以丢失。

---

## 8. 常见问题

| 现象 | 处理 |
| --- | --- |
| 构建日志里找不到启动命令 | 确认 `Procfile` 在仓库根目录，内容为 `web: python app.py`；或在 Settings → Deploy → Custom Start Command 填 `python app.py` |
| Python 版本报错 / 构建失败 | 确认根目录有 `.python-version`（内容 `3.12`），或在 Variables 加 `RAILPACK_PYTHON_VERSION=3.12`（旧构建器同时可加 `NIXPACKS_PYTHON_VERSION=3.12`） |
| 部署日志显示“未配置 ADMIN_KEY” | 到 Variables 添加 `ADMIN_KEY`，保存并重新部署 |
| 日志显示端口或连接失败 | 设置 `HOST=0.0.0.0`；不要手动设置 `PORT`，让 Railway 注入 |
| 域名打开 502 / 无法访问 | 等部署完成；确认服务正在运行；检查 `HOST=0.0.0.0`；看 Deployments 日志 |
| 发布台提示“还没有最终公网地址” | 在 Variables 设置 `PUBLIC_BASE_URL=https://<域名>`，保存后重新部署 |
| 输入正确口令仍回到登录页 | 确认使用了 HTTPS；确认 `COOKIE_SECURE=1` 且访问的是 Railway 的 https 地址；确认 `SECRET_KEY` 已设置且没有在部署间隙改变 |
| 重新部署后问卷没了 | 检查 Volume 是否存在、挂载路径是否为 `/data`、`DATA_DIR` 是否为 `/data`；**数据写入临时文件系统后在下次部署会失去** |
| 登录状态过一段时间就要重输 | 会话最长 12 小时；重新打开 `/admin` 输入 `ADMIN_KEY` 即可 |
| 忘记 ADMIN_KEY | 在 Railway Variables 里改成新的长随机串，重新部署；旧会话自动失效 |
| 免费服务休眠后第一次打开很慢 | 正常现象；课前提前打开 `/admin` 唤醒即可 |

---

## 9. 参考

- [Railway Pricing（Free 计划、用量额度、休眠、卷额度）](https://railway.com/pricing)
- [Railway 文档：Volumes](https://docs.railway.com/volumes)
- [Railway Central Station：如何给服务添加卷](https://station.railway.com/questions/how-do-i-attach-a-volume-to-my-service-ba17f4ac)
- [Railpack：Python 项目与版本文件](https://railpack.com/languages/python)
- [Nixpacks（Railway 早期构建器）：Python 与 Procfile](https://nixpacks.com/docs/providers/python) / [Procfile](https://nixpacks.com/docs/configuration/procfile)
