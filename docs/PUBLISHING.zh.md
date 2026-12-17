# 发布流程（GitHub / npm / awesome-dsh-plugin）

本文件记录发布顺序与验证命令，不包含任何 token 或密码。

## 账号与认证

- GitHub：`mumu1001ai-jpg`，通过 Git Credential Manager（GCM）认证。
  - 提交作者使用 `mumu1001ai-jpg <mumu1001ai@gmail.com>`。
  - 需要读取 GitHub token 时，通过 `git credential fill` 取得，不要打印到日志。
- npm：`mumu1001ai`，token 位于本机的 `%USERPROFILE%\.npmrc`（不要提交）。
  - 本机没有全局 `npm` 时，可用 DSH 自带 Node + pnpm 执行：
    ```powershell
    node <pnpm.cjs> dlx npm@latest <command>
    ```

## 发布前检查

1. 统一更新 `package.json` 的 `version`、`index.js` 的 `VERSION` 和
   `scripts/skydive_service.py` 的 `SERVICE_VERSION`。
2. 模型不进入 Git 和 npm：GitHub 单文件限制 100 MiB，三组模型约 490 MiB；它们由
   `scripts/setup.ps1 -> scripts/download_model.py` 在安装后下载。
3. 跑测试（需要本机已有模型；没有时先运行 `scripts/setup.ps1`）：
   ```powershell
   $node = "$env:DSH_HOME\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"
   & $node tests\planner.test.mjs
   & $node tests\models.test.mjs
   & $node tests\memory.test.mjs
   & $node tests\memory-load.test.mjs
   & $node tests\client-static.test.mjs
   & $node tests\local-import.test.mjs
   & $node tests\program-tag.test.mjs
   & $node tests\host-harness.mjs
   python tests\media-isolation.test.py
   python tests\isolation-guard.test.py
   python tests\cursor-follow.test.py
   python tests\media-actions.test.py
   python tests\media-monitor.test.py
   python tests\llm-asr.test.py
   ```
4. 检查 npm 包内容与大小：
   ```powershell
   npm pack --dry-run --json
   ```
   不应包含 `models/`、`tests/`、`scripts/__pycache__/`。

## GitHub

```powershell
git add -A
git commit -m "feat: release v0.1.2"
git push origin main
git tag -a v0.1.2 -m "dsh-skydive-voice 0.1.2"
git push origin v0.1.2
```

仓库：<https://github.com/mumu1001ai-jpg/dsh-skydive-voice>

## npm

```powershell
npm publish --access public
# 没有全局 npm 时：
# node <pnpm.cjs> dlx npm@latest publish --access public
```

发布后验证：

```powershell
npm view dsh-skydive-voice dist-tags --json
npm view dsh-skydive-voice@0.1.2 dist.tarball
```

npm 包：<https://www.npmjs.com/package/dsh-skydive-voice>

## 安装到 DSH 后的依赖与模型

npm 包不包含 Python 依赖和模型。安装插件后，在已安装的包目录执行一次：

```powershell
$plugin = Join-Path $env:DSH_PROFILE_DIR 'node_modules\dsh-skydive-voice'
powershell -ExecutionPolicy Bypass -File "$plugin\scripts\setup.ps1"
```

模型下载由 `scripts/setup.ps1` 调用 `scripts/download_model.py` 完成；使用自定义
`modelDir` 时可以加 `-SkipModels`。本地开发用 `link:` 安装时，profile 的对应目录
是指向源码目录的链接，模型继续放在源码目录的 `models/`（已被 `.gitignore` 忽略）。

## awesome-dsh-plugin

上游列表是 <https://github.com/awesome-dsh-plugin/awesome-dsh-plugin>。只提交一个
`data/plugins/mumu1001ai-jpg__dsh-skydive-voice.yml` 文件（`category: voice`），不要
手工修改生成的 README。投稿从 `mumu1001ai-jpg/awesome-dsh-plugin` 的独立分支向
上游 `main` 开 PR；分支应基于上游 `main`，不要基于滞后的 fork `main`。

新仓库要求创建满 1 天；未满时 CI 的 repo-age 检查会暂时不通过，之后会自动重跑，
PR 正文应说明这个情况。
