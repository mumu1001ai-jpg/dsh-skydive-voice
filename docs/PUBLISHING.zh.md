# 发布流程（GitHub / npm）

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

1. 更新 `package.json` 的版本号（本仓库只有这一处公开版本号）。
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
   & $node tests\host-harness.mjs
   ```
4. 检查 npm 包内容与大小：
   ```powershell
   npm pack --dry-run --json
   ```
   不应包含 `models/`、`tests/`、`scripts/__pycache__/`；当前约 130 KiB tarball。

## GitHub

```powershell
git init -b main
git add -A
git commit -m "feat: initial public release"
git remote add origin https://github.com/mumu1001ai-jpg/dsh-skydive-voice.git
git push -u origin main
git tag -a v0.1.0 -m "dsh-skydive-voice 0.1.0"
git push origin v0.1.0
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
npm view dsh-skydive-voice@0.1.0 dist.tarball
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
