#!/usr/bin/env node
/**
 * `npm run dev` 的入口：构建 → 同步产物 → 起 nginx。
 *
 * 这里刻意没有 Vite dev server。部署形态只有一种：
 * nginx 既发静态文件，又把 /api、/minio 反代出去，中间不夹任何 node 进程。
 * 代价是改完代码要重新构建，换来的是「你看到的页面」和「最终部署的文件」是同一份，
 * 不会出现「dev server 下好好的，一构建就白屏」这类只在中间层才暴露的问题。
 *
 * 这个脚本存在的三个理由：
 * 1. nginx 要用「运行时前缀」启动，配置里的 logs/tmp 相对路径才能落在固定位置，
 *    否则 Windows 上会去写 nginx 安装目录，直接 Access denied；
 * 2. 项目路径含中文时 nginx 打不开文件（它内部用 ANSI 版 Win32 API），
 *    必须把 exe 和静态根目录双双挪到纯 ASCII 路径，这一步不能靠人记；
 * 3. Ctrl+C 时 nginx 是后台常驻进程，不会跟着终端退出，必须显式 -s stop，
 *    否则下次启动报端口占用。
 *
 * 用法：
 *   npm run dev            # 构建 + 起 nginx
 *   npm run serve          # 不构建，直接用现有 dist 重启 nginx
 *   LM_WEB_PORT=9090 npm run dev
 */
import { spawn, spawnSync } from 'node:child_process'
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs'
import { connect } from 'node:net'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import process from 'node:process'

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const WEB_PORT = Number(process.env.LM_WEB_PORT || 8088)
const SKIP_BUILD = process.argv.includes('--skip-build')

/**
 * nginx for Windows 内部用 ANSI 版 Win32 API（CreateFileA）打开文件，
 * 路径里出现任何非 ASCII 字符都会失败并报
 *   1113: No mapping for the Unicode character exists in the target multi-byte code page
 * 这和权限无关，把目录 ACL 开到最大也没用；也不能靠 chcp 65001 解决。
 *
 * 实测三种组合（nginx 1.26.2 / Windows）：
 *   中文 prefix + 中文 exe  → 起不来，连 error.log 都写不出一行
 *   中文 exe + ASCII prefix → 起不来，进程根本创建不出来
 *   ASCII exe + ASCII prefix → 正常
 * 静态文件的 root 走的是同一套 API，所以「路径含中文」时产物也得搬过去。
 *
 * 本项目路径是「桌面\勿动\LifeMind」，正好踩中：运行时目录和产物都放 %LOCALAPPDATA%，
 * exe 从 tools/nginx 复制过去（tools 目录本身也带中文）。纯 ASCII 路径下则直接原地跑，
 * 不多复制一份，避免「改了 dist 却在看另一份副本」的困惑。
 */
const ASCII_SAFE = /^[\x20-\x7E]*$/
const ASCII_ROOT = ASCII_SAFE.test(ROOT)
const RUNTIME_BASE = process.env.LOCALAPPDATA || tmpdir()
const RUNTIME_DIR = ASCII_ROOT ? join(ROOT, '.nginx') : join(RUNTIME_BASE, 'life-mind-web', 'nginx')
const WWW_DIR = ASCII_ROOT ? join(ROOT, 'dist') : join(RUNTIME_BASE, 'life-mind-web', 'www')
const NGINX_CONF = join(RUNTIME_DIR, 'run.conf')
const TEMPLATE = join(ROOT, 'nginx/life-mind-web.conf.template')

let nginxBin = null
let nginxRunning = false
let shuttingDown = false

const say = (text) => console.log(text)
const warn = (text) => console.warn(text)

/* ---------------------------- 工具 ---------------------------- */

/** 把 http://127.0.0.1:8001 收成 nginx upstream 要的 host:port */
function hostPort(raw, fallbackPort) {
  try {
    const u = new URL(raw)
    return `${u.hostname}:${u.port || fallbackPort}`
  } catch {
    throw new Error(`不是合法的地址：${raw}`)
  }
}

function canConnect(port, host = '127.0.0.1', timeout = 600) {
  return new Promise((done) => {
    const socket = connect({ port, host })
    const finish = (ok) => {
      socket.destroy()
      done(ok)
    }
    socket.setTimeout(timeout)
    socket.once('connect', () => finish(true))
    socket.once('timeout', () => finish(false))
    socket.once('error', () => finish(false))
  })
}

async function waitForPort(port, label, tries = 60) {
  for (let i = 0; i < tries; i += 1) {
    if (await canConnect(port)) return true
    await new Promise((r) => setTimeout(r, 300))
  }
  throw new Error(`${label} 在 ${Math.round((tries * 300) / 1000)} 秒内没有起来`)
}

/**
 * 找 nginx。顺序是「显式指定 → PATH → 各个常见安装位置」。
 * 以前找不到会降级成 Vite 代理，现在 nginx 就是唯一的静态服务器，找不到只能报错。
 */
function findNginx() {
  const explicit = [
    process.env.NGINX_BIN,
    process.env.NGINX_HOME && join(process.env.NGINX_HOME, process.platform === 'win32' ? 'nginx.exe' : 'sbin/nginx'),
  ].filter(Boolean)

  for (const candidate of explicit) {
    if (existsSync(candidate)) return candidate
  }

  const probe = spawnSync(process.platform === 'win32' ? 'where' : 'which', ['nginx'], { encoding: 'utf8' })
  if (!probe.error && probe.status === 0) {
    const first = (probe.stdout || '').split(/\r?\n/)[0].trim()
    if (first && existsSync(first)) return first
  }

  if (process.platform === 'win32') {
    for (const p of [
      join(ROOT, 'tools/nginx/nginx.exe'),
      'C:/nginx/nginx.exe',
      'C:/tools/nginx/nginx.exe',
      'C:/Program Files/nginx/nginx.exe',
    ]) {
      if (existsSync(p)) return p
    }
  }

  return null
}

/** 找到的 nginx 如果躺在非 ASCII 路径下，复制一份到运行时目录再执行 */
function toAsciiBinary(binPath) {
  if (ASCII_SAFE.test(binPath)) return binPath

  const target = join(RUNTIME_DIR, 'bin', 'nginx.exe')
  mkdirSync(dirname(target), { recursive: true })
  const stale = !existsSync(target) || statSync(target).size !== statSync(binPath).size
  if (stale) copyFileSync(binPath, target)
  return target
}

/**
 * 递归复制目录。
 *
 * 不用 fs.cpSync：Node 22 的递归实现会在某些 Windows 环境里直接把进程打死
 * （无异常、无输出，退出码 127），连 catch 都进不去。逐个文件复制虽然朴素，
 * 但每一步都是独立的同步调用，出问题能拿到明确的 errno。
 */
function copyTree(src, dest) {
  if (statSync(src).isDirectory()) {
    mkdirSync(dest, { recursive: true })
    for (const name of readdirSync(src)) copyTree(join(src, name), join(dest, name))
  } else {
    mkdirSync(dirname(dest), { recursive: true })
    copyFileSync(src, dest)
  }
}

function nginxCmd(args) {
  return spawnSync(nginxBin, ['-p', RUNTIME_DIR, '-c', NGINX_CONF, ...args], { stdio: 'ignore' })
}

/** pid 文件里记的那个进程还活着吗 */
function isAlive(pid) {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

/**
 * 谁在监听这个端口。
 * 只在 Windows 上用 netstat 解析——这个脚本的 ASCII 路径问题本来就只存在于 Windows，
 * 其他平台走 `-s stop` 就够，不需要这条兜底。
 */
function listeningPid(port) {
  if (process.platform !== 'win32') return null
  const out = spawnSync('netstat', ['-ano', '-p', 'tcp'], { encoding: 'utf8' }).stdout || ''
  for (const line of out.split(/\r?\n/)) {
    if (!/LISTENING/i.test(line)) continue
    const cols = line.trim().split(/\s+/)
    if (cols.length < 5) continue
    // 只看本机地址，避免撞上同名远端端口
    if (!cols[1].endsWith(`:${port}`)) continue
    const pid = Number(cols[cols.length - 1])
    if (Number.isFinite(pid) && pid > 0) return pid
  }
  return null
}

/**
 * 上一轮没退干净时先把自家 nginx 收掉。
 * 只认运行时目录里的 pid/conf：这个端口上跑的如果是别的东西，绝不能替用户杀。
 */
async function releasePort() {
  if (!(await canConnect(WEB_PORT))) return

  const pidFile = join(RUNTIME_DIR, 'logs', 'nginx.pid')
  if (!existsSync(NGINX_CONF) || !existsSync(pidFile)) {
    throw new Error(
      `${WEB_PORT} 已经被别的进程占用，nginx 起不来。\n` +
        `  排查：netstat -ano | findstr :${WEB_PORT}，再 taskkill /PID <pid> /F\n` +
        `  或者换个端口：LM_WEB_PORT=9090 npm run dev`,
    )
  }

  say(`[web] ${WEB_PORT} 上有上次残留的 nginx，先关掉…`)
  nginxCmd(['-s', 'quit'])
  for (let i = 0; i < 20; i += 1) {
    if (!(await canConnect(WEB_PORT))) return
    await new Promise((r) => setTimeout(r, 250))
  }
  nginxCmd(['-s', 'stop'])
  for (let i = 0; i < 12; i += 1) {
    if (!(await canConnect(WEB_PORT))) return
    await new Promise((r) => setTimeout(r, 250))
  }

  /*
   * 到这里信号没用了，最常见的一种残局：
   * master 被强杀（任务管理器、进程树被整片回收），worker 却还活着占着端口，
   * 而 pid 文件里记的是那个已经消失的 master —— `-s stop` 读不到活进程，静默失败。
   * 判据就是「pid 文件里的进程已经死了，但端口还有人在听」，那这个 listener
   * 一定是自家遗留的 worker，可以直接清掉。
   */
  const masterPid = Number(readFileSync(pidFile, 'utf8').trim())
  const orphan = Number.isFinite(masterPid) && !isAlive(masterPid) ? listeningPid(WEB_PORT) : null

  if (orphan) {
    say(`[web] pid 文件里的 master（${masterPid}）已经没了，${WEB_PORT} 上是遗留的 worker（${orphan}），清掉它`)
    spawnSync('taskkill', ['/PID', String(orphan), '/T', '/F'], { stdio: 'ignore' })
    for (let i = 0; i < 12; i += 1) {
      if (!(await canConnect(WEB_PORT))) return
      await new Promise((r) => setTimeout(r, 250))
    }
  }

  const busy = listeningPid(WEB_PORT)
  throw new Error(
    `${WEB_PORT} 关不掉${busy ? `，占用它的是 PID ${busy}` : ''}。\n` +
      (busy ? `  直接结束它：taskkill /PID ${busy} /F\n` : '') +
      `  或者换个端口：LM_WEB_PORT=9090 npm run dev`,
  )
}

/* ---------------------------- 三步 ---------------------------- */

function build() {
  const vite = join(ROOT, 'node_modules/vite/bin/vite.js')
  if (!existsSync(vite)) throw new Error('还没有安装依赖，先跑一次 npm install')

  say('[web] 构建中（vite build）…')
  const started = Date.now()
  // 直接跑 vite 的入口而不是 npx：省掉一层 npm 查找，报错也不会被 npm 的包装信息淹没
  const result = spawnSync(process.execPath, [vite, 'build'], { cwd: ROOT, stdio: 'inherit' })
  if (result.status !== 0) throw new Error('构建失败，nginx 没有启动（上面是 vite 的原始输出）')
  say(`[web] 构建完成，${((Date.now() - started) / 1000).toFixed(1)}s`)
}

function syncDist() {
  const dist = join(ROOT, 'dist')
  if (!existsSync(join(dist, 'index.html'))) {
    throw new Error('dist 里没有 index.html，构建产物不完整')
  }
  if (WWW_DIR === dist) return

  // 先清空再复制：上一版带 hash 的 js 留着只会占空间，
  // 更糟的是会让人误以为「明明重新构建了却没生效」
  rmSync(WWW_DIR, { recursive: true, force: true })
  copyTree(dist, WWW_DIR)
  say(`[web] 产物已同步到 ${WWW_DIR}`)
}

/** 生成运行时配置：模板里的占位符只换地址与端口，其余原样保留便于对照排查 */
function prepareNginx() {
  mkdirSync(join(RUNTIME_DIR, 'logs'), { recursive: true })
  mkdirSync(join(RUNTIME_DIR, 'tmp'), { recursive: true })

  if (!existsSync(TEMPLATE)) throw new Error('找不到 nginx/life-mind-web.conf.template')

  const conf = readFileSync(TEMPLATE, 'utf8')
    .replaceAll('__PORT__', String(WEB_PORT))
    .replaceAll('__ROOT__', WWW_DIR.replaceAll('\\', '/'))
    .replaceAll('__GATEWAY__', hostPort(process.env.LM_GATEWAY || 'http://127.0.0.1:8001', '80'))
    .replaceAll('__MINIO__', hostPort(process.env.LM_MINIO || 'http://127.0.0.1:9000', '80'))

  writeFileSync(NGINX_CONF, conf, 'utf8')
}

function stopNginx() {
  if (!nginxBin || !nginxRunning) return
  nginxRunning = false
  nginxCmd(['-s', 'stop'])
}

function shutdown(code = 0) {
  if (shuttingDown) return
  shuttingDown = true
  stopNginx()
  process.exit(code)
}

/* ---------------------------- 主流程 ---------------------------- */

async function main() {
  const found = findNginx()
  if (!found) {
    throw new Error(
      '没有找到 nginx。静态文件现在由 nginx 直接提供，它是必需组件，不再是可选项。\n' +
        '  装好之后放这三处之一即可，脚本会自动发现：\n' +
        '    项目内  life-mind-web/tools/nginx/nginx.exe\n' +
        '    系统    C:\\nginx\\nginx.exe\n' +
        '    任意    设环境变量 NGINX_BIN 指向 nginx.exe',
    )
  }

  nginxBin = toAsciiBinary(found)
  if (nginxBin !== found) {
    say(`[web] 项目路径含非 ASCII 字符，nginx 无法原地运行，已改用 ${nginxBin}`)
  }

  await releasePort()

  if (SKIP_BUILD) {
    if (!existsSync(join(ROOT, 'dist', 'index.html'))) throw new Error('还没有构建产物，先跑一次 npm run dev')
    say('[web] 跳过构建，使用现有 dist')
  } else {
    build()
  }
  syncDist()
  prepareNginx()

  say(`[web] 启动 nginx（${WEB_PORT}）…`)
  // 不能用 spawnSync 等 nginx 返回：Windows 没有 fork，nginx.exe 本身就是 master 进程，
  // 启动后不会退出，spawnSync 会永远阻塞在那一行（端口已经监听，但脚本再也不往下走）。
  let errText = ''
  const proc = spawn(nginxBin, ['-p', RUNTIME_DIR, '-c', NGINX_CONF], {
    stdio: ['ignore', 'ignore', 'pipe'],
    windowsHide: true,
  })
  proc.stderr?.on('data', (chunk) => {
    errText += String(chunk)
  })
  proc.on('exit', (code) => {
    if (nginxRunning && !shuttingDown) {
      nginxRunning = false
      warn(`\n[web] nginx 意外退出（code ${code}），${WEB_PORT} 已不可用。`)
      warn(errText.trim() || `查看 ${join(RUNTIME_DIR, 'logs', 'error.log')}`)
    }
  })

  nginxRunning = true
  try {
    await waitForPort(WEB_PORT, `nginx ${WEB_PORT}`, 25)
  } catch {
    nginxRunning = false
    throw new Error(
      `nginx 启动失败：\n${errText.trim() || `没有输出，查看 ${join(RUNTIME_DIR, 'logs', 'error.log')}`}`,
    )
  }

  say('')
  say(`  页面    http://localhost:${WEB_PORT}`)
  say(`  接口    http://localhost:${WEB_PORT}/api/   →  ${hostPort(process.env.LM_GATEWAY || 'http://127.0.0.1:8001', '80')}`)
  say(`  图片    http://localhost:${WEB_PORT}/minio/ →  ${hostPort(process.env.LM_MINIO || 'http://127.0.0.1:9000', '80')}`)
  say(`  静态    ${WWW_DIR}`)
  say('')
  say('  改完代码要重新构建：Ctrl+C 后重跑 npm run dev。')
  say('  只想重启 nginx 不动产物：npm run serve。')
  say('')
}

process.on('SIGINT', () => shutdown(0))
process.on('SIGTERM', () => shutdown(0))

main().catch((error) => {
  warn(`\n[web] ${error.message}\n`)
  shutdown(1)
})
