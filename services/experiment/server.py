#!/usr/bin/env python3
"""UbeROS SLAM experiment API (runs inside the ROS container).

The browser panel (/experiment/) calls this narrow HTTP API:
  GET  /              Minimal HTML UI
  GET  /healthz       Health check
  GET  /api/status    Execution state and the last experiment's metrics
  POST /api/start     {"duration": 45} Start an experiment (one at a time)
  POST /api/stop      Send SIGINT to the running experiment
  GET  /api/results   Saved experiments and metrics
  GET  /api/log       Tail of the current/last runner.log
  POST /api/runs/<run_id>/evaluate  Offline bag re-evaluation (bag_eval)

Security: no arbitrary command execution. Duration is limited to 10..600 and
the script path is fixed. Only timestamp-shaped run IDs can be used in paths,
preventing path traversal.

UbeROS SLAM 실험 API (ROS 컨테이너 내부에서 실행).

브라우저 패널(/experiment/)이 호출하는 좁은 HTTP API:
  GET  /              간단한 HTML UI
  GET  /healthz       헬스체크
  GET  /api/status    실행 상태 + 마지막 실험 metrics
  POST /api/start     {"duration": 45} 실험 시작 (동시 1개)
  POST /api/stop      실행 중 실험에 SIGINT
  GET  /api/results   저장된 실험 목록 + metrics
  GET  /api/log       현재/마지막 실행의 runner.log 꼬리
  POST /api/runs/<run_id>/evaluate  bag 오프라인 재평가 (bag_eval)

보안: 임의 명령 실행 없음. duration 은 10..600 으로 제한되고 스크립트 경로는 고정.
run_id 는 타임스탬프 형식만 허용되어 경로 탈출이 불가능하다.
"""
import json
import math
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RESULTS_DIR = os.environ.get('EXPERIMENT_RESULTS_DIR', '/results')
WORKSPACE = os.environ.get('EXPERIMENT_WORKSPACE', '/ros_ws')
SCRIPT = os.path.join(WORKSPACE, 'src/uberos_slam_tools/scripts/slam_experiment.sh')
PORT = int(os.environ.get('EXPERIMENT_PORT', '9100'))
MIN_DURATION, MAX_DURATION = 10, 600
# Run directory names are timestamps only; no other format is used in paths.
# 실행 디렉터리 이름은 타임스탬프뿐이다. 이 형식 외에는 경로에 쓰지 않는다.
RUN_ID_RE = re.compile(r'^\d{8}-\d{6}$')
# Time limit for offline bag re-evaluation.
# bag 오프라인 재평가 상한.
EVAL_TIMEOUT = 300
EVAL_TERMINATION_GRACE = 5

# Resource/timeout guards:
# - Only one run is allowed (ExperimentManager.start rejects duplicates with 409).
# - Run limit = duration + grace (startup/cleanup allowance); then TERM -> KILL.
# 자원/타임아웃 가드:
# - 동시 실행은 1개로 제한된다 (ExperimentManager.start 가 409 로 거부).
# - 실행 상한 = duration + grace(기동·정리 여유). 초과 시 TERM → KILL.
TIMEOUT_GRACE = max(0, int(os.environ.get('EXPERIMENT_TIMEOUT_GRACE', '180')))
# Result count retention: automatically remove older run directories.
# 결과 보존 개수: 오래된 실행 디렉터리는 자동 정리한다.
MAX_RESULTS = max(1, int(os.environ.get('EXPERIMENT_MAX_RESULTS', '20')))
# Result capacity retention (GB): after count pruning, remove oldest runs until
# usage is below this limit. Nonpositive disables it; always keep the newest
# run and the active directory.
# 결과 보존 용량(GB): 개수 정리 후에도 이 용량을 넘으면 오래된 실행부터 삭제한다.
# 0 이하면 용량 정책을 끈다. 가장 최근 실행과 실행 중인 디렉터리는 항상 보존한다.
MAX_RESULT_BYTES = max(0, int(float(os.environ.get('EXPERIMENT_MAX_RESULT_GB', '10')) * 1_000_000_000))
# Result age retention (days): delete runs older than this since modification
# (nonpositive disables it).
# 결과 보존 나이(일): 마지막 수정 후 이 기간이 지난 실행은 삭제한다 (0 이하면 비활성).
MAX_RESULT_AGE_SECONDS = max(
    0, int(float(os.environ.get('EXPERIMENT_MAX_RESULT_AGE_DAYS', '30')) * 86400))


def read_metrics(run_dir):
    path = os.path.join(run_dir, 'metrics.md')
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            parts = [p.strip() for p in line.strip().strip('|').split('|')]
            if len(parts) != 2 or parts[0] in ('metric', '---'):
                continue
            try:
                value = float(parts[1])
                out[parts[0]] = value if math.isfinite(value) else None
            except ValueError:
                out[parts[0]] = parts[1]
    return out


def dir_size(path):
    """Total directory size in bytes; skip files that cannot be read.

    디렉터리 전체 크기(바이트). 읽기 실패한 파일은 건너뛴다.
    """
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def prune_results(results_dir, keep, max_bytes=0, max_age_seconds=0, active_run_id=None):
    """Retain the newest keep runs within max_bytes and max_age_seconds.

    Never delete active_run_id or the newest run, regardless of policy
    (protect newly created results). Nonpositive limits disable that policy.
    Ignore cleanup failures so they cannot break experiment results or the API.

    최신 keep 개 + 총 max_bytes 이하 + max_age_seconds 이내만 남기고 정리한다.

    active_run_id 는 실행 중인 디렉터리라 절대 삭제하지 않고, 가장 최근 실행도
    각 정책과 무관하게 유지한다(방금 만든 결과 보호). 0 이하 값은 해당 정책을
    끈다. 실패는 무시한다(정리 실패가 실험 결과/API 를 망가뜨리면 안 된다).
    """
    try:
        names = sorted(
            (n for n in os.listdir(results_dir)
             if os.path.isdir(os.path.join(results_dir, n))),
            reverse=True)
    except OSError:
        return []
    removed = []

    def remove(name):
        if name == active_run_id or (names and name == names[0]):
            return False
        try:
            shutil.rmtree(os.path.join(results_dir, name))
        except OSError:
            return False
        removed.append(name)
        return True

    for name in names[keep:]:
        remove(name)

    if max_bytes > 0:
        remaining = [n for n in names if os.path.isdir(os.path.join(results_dir, n))]
        total = sum(dir_size(os.path.join(results_dir, n)) for n in remaining)
        for name in reversed(remaining):
            if total <= max_bytes:
                break
            size = dir_size(os.path.join(results_dir, name))
            if remove(name):
                total -= size

    if max_age_seconds > 0:
        now = time.time()
        remaining = [n for n in names if os.path.isdir(os.path.join(results_dir, n))]
        for name in remaining:
            if name == active_run_id:
                continue
            try:
                age = now - os.path.getmtime(os.path.join(results_dir, name))
            except OSError:
                continue
            if age > max_age_seconds:
                remove(name)
    return removed


class ExperimentManager:
    """Serialize the lifecycle of a single experiment process.

    단일 실험 프로세스의 생명주기를 직렬화한다.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.eval_lock = threading.Lock()
        self.eval_proc = None
        self.stopping = False
        self.proc = None
        self.run_id = None
        self.started_at = None
        self.duration = None
        self.log_file = None
        self.deadline = None
        self.timed_out = False

    def _running(self):
        return bool(self.proc and self.proc.poll() is None)

    def status(self):
        with self.lock:
            running = self._running()
            run_dir = os.path.join(RESULTS_DIR, self.run_id) if self.run_id else None
            elapsed = None
            if running and self.deadline is not None:
                started = self.deadline - (self.duration or 0) - TIMEOUT_GRACE
                elapsed = round(time.monotonic() - started, 1)
            return {
                'state': 'running' if running else ('finished' if self.proc else 'idle'),
                'run_id': self.run_id,
                'started_at': self.started_at,
                'duration': self.duration,
                'elapsed_s': elapsed,
                'timed_out': self.timed_out,
                'exit_code': None if running else (self.proc.returncode if self.proc else None),
                'metrics': {} if running or not run_dir else read_metrics(run_dir),
            }

    def start(self, duration):
        if not os.path.exists(SCRIPT):
            raise RuntimeError(f'Experiment script not found / 실험 스크립트가 없습니다: {SCRIPT}')
        if not os.path.exists(os.path.join(WORKSPACE, 'install/setup.bash')):
            raise RuntimeError('Workspace has not been built / 워크스페이스가 빌드되지 않았습니다 '
                               '(colcon build --symlink-install --packages-select uberos_slam_tools)')
        with self.lock:
            if self.stopping:
                raise RuntimeError('The experiment API is shutting down / 실험 API가 종료 중입니다')
            if self.eval_lock.locked():
                raise RuntimeError('Re-evaluation is in progress / 재평가가 진행 중입니다')
            if self._running():
                raise RuntimeError('An experiment is already running / 이미 실험이 실행 중입니다')
            self.run_id = datetime.now().strftime('%Y%m%d-%H%M%S')
            run_dir = os.path.join(RESULTS_DIR, self.run_id)
            os.makedirs(run_dir, exist_ok=True)
            env = dict(os.environ)
            for key in ('ROS_DISCOVERY_SERVER', 'FASTDDS_DEFAULT_PROFILES_FILE'):
                env.pop(key, None)
            env['ROS_DOMAIN_ID'] = os.environ.get('EXPERIMENT_ROS_DOMAIN_ID', '77')
            env['OUT'] = run_dir
            self.log_file = open(os.path.join(run_dir, 'runner.log'), 'w', encoding='utf-8')
            self.proc = subprocess.Popen(
                ['bash', SCRIPT, str(duration)],
                cwd=WORKSPACE, env=env, stdout=self.log_file,
                stderr=subprocess.STDOUT, start_new_session=True)
            self.started_at = datetime.now().isoformat(timespec='seconds')
            self.duration = duration
            self.deadline = time.monotonic() + duration + TIMEOUT_GRACE
            self.timed_out = False
            threading.Thread(target=self._monitor, args=(self.proc, self.log_file),
                             daemon=True).start()
            return {'run_id': self.run_id, 'duration': duration}

    def _monitor(self, proc, log_file):
        """Monitor timeout and prune results after exit (background thread).

        타임아웃 감시 + 종료 후 결과 보존 정리 (백그라운드 스레드).
        """
        while proc.poll() is None:
            if self.deadline is not None and time.monotonic() > self.deadline:
                self.timed_out = True
                self._terminate(proc, signal.SIGTERM)
                for _ in range(30):
                    if proc.poll() is not None:
                        break
                    time.sleep(0.5)
                if proc.poll() is None:
                    self._terminate(proc, signal.SIGKILL)
                    self._force_cleanup()
                break
            time.sleep(0.5)
        proc.wait()
        try:
            log_file.close()
        except OSError:
            pass
        prune_results(RESULTS_DIR, MAX_RESULTS, MAX_RESULT_BYTES, MAX_RESULT_AGE_SECONDS)

    @staticmethod
    def _terminate(proc, sig):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            pass

    @staticmethod
    def _terminate_process_group(proc, grace=EVAL_TERMINATION_GRACE):
        ExperimentManager._terminate(proc, signal.SIGTERM)
        deadline = time.monotonic() + grace
        group_alive = True
        while time.monotonic() < deadline:
            try:
                os.killpg(proc.pid, 0)
            except ProcessLookupError:
                group_alive = False
                break
            except PermissionError:
                pass
            time.sleep(0.1)
        if group_alive:
            try:
                os.killpg(proc.pid, 0)
            except ProcessLookupError:
                group_alive = False
            except PermissionError:
                pass
        if group_alive:
            ExperimentManager._terminate(proc, signal.SIGKILL)
        proc.wait(timeout=5)

    def shutdown(self):
        with self.lock:
            self.stopping = True
            processes = []
            if self._running():
                processes.append(self.proc)
            if self.eval_proc is not None:
                processes.append(self.eval_proc)
        for proc in processes:
            self._terminate_process_group(proc, grace=EVAL_TERMINATION_GRACE)

    @staticmethod
    def _force_cleanup():
        """Reap simulator children left after KILL (inside this container only).

        KILL 이후 남은 시뮬레이터 자식들을 회수한다 (이 컨테이너 내부 한정).
        """
        for pattern in ('tb3_simulation_launch.py', 'gz sim -r -s',
                        'nav2_container', 'slam_toolbox'):
            subprocess.run(['pkill', '-KILL', '-f', pattern],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self):
        with self.lock:
            if not self._running():
                raise RuntimeError('No experiment is running / 실행 중인 실험이 없습니다')
            # Noninteractive background jobs inherit SIGINT as ignored, so send
            # TERM instead (the script's INT/TERM trap cleans up and exits).
            # 비대화형 background job 은 SIGINT 가 무시 상태로 상속되므로 TERM 을
            # 보낸다 (스크립트의 INT/TERM 트랩이 정리 후 종료한다).
            os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            threading.Thread(target=self._escalate, args=(self.proc.pid,), daemon=True).start()
            return {'stopping': self.run_id}

    def _escalate(self, pid, grace=30):
        """Use KILL to reap a process that does not exit after TERM.

        TERM 으로 끝나지 않으면 KILL 로 회수한다.
        """
        for _ in range(grace * 2):
            time.sleep(0.5)
            try:
                os.kill(pid, 0)
            except OSError:
                return
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except OSError:
            pass

    def log_tail(self, lines=60):
        with self.lock:
            if not self.run_id:
                return ''
            path = os.path.join(RESULTS_DIR, self.run_id, 'runner.log')
        try:
            with open(path, encoding='utf-8', errors='replace') as handle:
                return ''.join(handle.readlines()[-lines:])
        except OSError:
            return ''

    def results(self):
        runs = []
        if not os.path.isdir(RESULTS_DIR):
            return runs
        for name in sorted(os.listdir(RESULTS_DIR), reverse=True):
            run_dir = os.path.join(RESULTS_DIR, name)
            if os.path.isdir(run_dir):
                runs.append({
                    'run_id': name,
                    'metrics': read_metrics(run_dir),
                    'offline_metrics': read_metrics(os.path.join(run_dir, 'offline')),
                })
        return runs

    def evaluate(self, run_id, delta=1.0, max_dt=0.05):
        """Re-evaluate a saved bag with bag_eval into <run>/offline metrics.

        저장된 bag 을 bag_eval 로 재평가해 <run>/offline 에 지표를 남긴다.
        """
        if not RUN_ID_RE.match(run_id):
            raise RuntimeError('Invalid run ID / 잘못된 실행 ID 입니다')
        if not (0 < delta <= 60) or not (0 < max_dt <= 1):
            raise ValueError('delta must be in (0,60] and max_dt in (0,1] / '
                             'delta 는 (0,60], max_dt 는 (0,1] 범위여야 합니다')
        if not self.eval_lock.acquire(blocking=False):
            raise RuntimeError('Re-evaluation is already in progress / 재평가가 이미 진행 중입니다')
        proc = None
        try:
            with self.lock:
                if self.stopping:
                    raise RuntimeError('The experiment API is shutting down / 실험 API가 종료 중입니다')
                if self._running():
                    raise RuntimeError('An experiment is running; re-evaluate after it finishes / '
                                       '실험이 실행 중입니다. 종료 후 재평가하세요')
                if not os.path.exists(os.path.join(WORKSPACE, 'install/setup.bash')):
                    raise RuntimeError('Workspace has not been built / 워크스페이스가 빌드되지 않았습니다')
                run_dir = os.path.join(RESULTS_DIR, run_id)
                bag = os.path.join(run_dir, 'bag')
                if not os.path.exists(os.path.join(bag, 'metadata.yaml')):
                    raise RuntimeError('Bag not found (check the run results) / bag 이 없습니다 (실행 결과 확인)')
                out = os.path.join(run_dir, 'offline')
                args = ['ros2', 'run', 'uberos_slam_tools', 'bag_eval',
                        '--bag', bag, '--out', out,
                        '--delta', str(delta), '--max-dt', str(max_dt)]
                gt = os.path.join(run_dir, 'gt.tum')
                if os.path.isfile(gt) and os.path.getsize(gt) > 0:
                    args += ['--gt', gt, '--ref-label', 'Gazebo ground truth (model pose)']
                env = dict(os.environ)
                for key in ('ROS_DISCOVERY_SERVER', 'FASTDDS_DEFAULT_PROFILES_FILE'):
                    env.pop(key, None)
                env['ROS_DOMAIN_ID'] = os.environ.get('EXPERIMENT_ROS_DOMAIN_ID', '77')
                cmd = ['bash', '-c', 'source "$1/install/setup.bash" && shift && exec "$@"',
                       'uberos-evaluate', WORKSPACE, *args]
                proc = subprocess.Popen(cmd, cwd=WORKSPACE, env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        text=True, start_new_session=True)
                self.eval_proc = proc
            try:
                stdout, stderr = proc.communicate(timeout=EVAL_TIMEOUT)
            except subprocess.TimeoutExpired:
                self._terminate_process_group(proc, grace=EVAL_TERMINATION_GRACE)
                proc.communicate()
                raise RuntimeError(f'Re-evaluation timed out / 재평가 타임아웃 ({EVAL_TIMEOUT}s)') from None
            if proc.returncode != 0:
                detail = (stderr or stdout or '').strip()[-500:]
                raise RuntimeError(f'Re-evaluation failed / 재평가 실패: {detail}')
            return {'run_id': run_id, 'offline_metrics': read_metrics(out)}
        finally:
            with self.lock:
                if self.eval_proc is proc:
                    self.eval_proc = None
            self.eval_lock.release()


INDEX_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>UbeROS SLAM Lab</title>
<style>
body{font-family:system-ui,sans-serif;margin:1.2rem;background:#111;color:#ddd}
button{padding:.4rem .8rem;margin-right:.5rem}input{width:5rem}
table{border-collapse:collapse;margin-top:1rem}td,th{border:1px solid #444;padding:.2rem .6rem}
pre{background:#000;padding:.6rem;max-height:16rem;overflow:auto}
</style></head><body>
<h2>SLAM Lab</h2>
<label>Language <select id="language">
<option value="en">English</option><option value="ko">한국어 (Korean)</option>
</select></label>
<p data-i18n="description">Run TB3 + Nav2 + SLAM Toolbox experiments inside the ROS container.</p>
<p><span data-i18n="duration">Duration (s):</span> <input id="duration" type="number" min="10" max="600" value="45">
<button onclick="start()">Start</button>
<button onclick="stop()">Stop</button></p>
<p id="status">Loading…</p>
<table id="metrics"></table>
<h3>Log</h3><pre id="log"></pre>
<script>
const translations = {
  en: {
    description: 'Run TB3 + Nav2 + SLAM Toolbox experiments inside the ROS container.',
    duration: 'Duration (s):',
    loading: 'Loading…',
    error: 'Error: ',
  },
  ko: {
    description: 'TB3 + Nav2 + SLAM Toolbox 실험을 ROS 컨테이너 안에서 실행합니다.',
    duration: '길이(초):',
    loading: '불러오는 중…',
    error: '오류: ',
  },
};
const languageKey = 'uberos.language';
let savedLanguage;
try { savedLanguage = localStorage.getItem(languageKey); }
catch (error) {
  if (!(error instanceof DOMException) || error.name !== 'SecurityError') throw error;
  console.warn('Language preference storage is unavailable; using browser language.', error);
}
let language = ['en', 'ko'].includes(savedLanguage) ? savedLanguage :
  (/^ko(?:-|$)/i.test(navigator.language) ? 'ko' : 'en');
function renderLanguage() {
  document.documentElement.lang = language;
  document.getElementById('language').value = language;
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    el.textContent = translations[language][el.dataset.i18n];
  });
}
document.getElementById('language').addEventListener('change', (event) => {
  language = event.target.value;
  try { localStorage.setItem(languageKey, language); }
  catch (error) {
    if (!(error instanceof DOMException) ||
        !['SecurityError', 'QuotaExceededError'].includes(error.name)) throw error;
    console.warn('Language preference could not be saved; it applies to this page only.', error);
  }
  renderLanguage();
  refresh();
});
renderLanguage();
document.getElementById('status').textContent = translations[language].loading;
async function call(path, init) {
  const r = await fetch(path, init); const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || r.status); return body;
}
function renderMetrics(m) {
  const rows = Object.entries(m || {}).map(([k, v]) => `<tr><th>${k}</th><td>${v}</td></tr>`).join('');
  document.getElementById('metrics').innerHTML = rows;
}
async function refresh() {
  try {
    const s = await call('api/status');
    document.getElementById('status').textContent =
      `${s.state}${s.run_id ? ' — ' + s.run_id : ''}${s.exit_code !== null && s.exit_code !== undefined ? ' (exit ' + s.exit_code + ')' : ''}`;
    renderMetrics(s.metrics);
    const log = await call('api/log');
    document.getElementById('log').textContent = log.log ?? '';
  } catch (e) { document.getElementById('status').textContent = translations[language].error + e.message; }
}
async function start() {
  const duration = Number(document.getElementById('duration').value);
  try { await call('api/start', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({duration})}); }
  catch (e) { alert(e.message); }
  refresh();
}
async function stop() { try { await call('api/stop', {method: 'POST'}); } catch (e) { alert(e.message); } refresh(); }
setInterval(refresh, 2000); refresh();
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    manager = None

    def _send(self, code, body, ctype='application/json; charset=utf-8'):
        data = body if isinstance(body, bytes) else body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, payload):
        self._send(code, json.dumps(payload, ensure_ascii=False, allow_nan=False))

    def _path(self):
        return self.path.split('?', 1)[0].rstrip('/') or '/'

    def do_GET(self):
        path = self._path()
        if path == '/':
            return self._send(200, INDEX_HTML, 'text/html; charset=utf-8')
        if path == '/healthz':
            return self._json(200, {'status': 'ok'})
        if path == '/api/status':
            return self._json(200, self.manager.status())
        if path == '/api/results':
            return self._json(200, {'runs': self.manager.results()})
        if path == '/api/log':
            return self._json(200, {'log': self.manager.log_tail()})
        return self._json(404, {'error': 'not found'})

    def do_POST(self):
        path = self._path()
        try:
            if path == '/api/start':
                body = self._read_json_object()
                duration = int(self._number(body, 'duration', 45))
                duration = max(MIN_DURATION, min(MAX_DURATION, duration))
                return self._json(200, self.manager.start(duration))
            if path == '/api/stop':
                return self._json(200, self.manager.stop())
            run_eval = re.match(r'^/api/runs/([0-9]{8}-[0-9]{6})/evaluate$', path)
            if run_eval:
                body = self._read_json_object()
                delta = self._number(body, 'delta', 1.0)
                max_dt = self._number(body, 'max_dt', 0.05)
                return self._json(200, self.manager.evaluate(run_eval.group(1), delta, max_dt))
            return self._json(404, {'error': 'not found'})
        except RuntimeError as err:
            return self._json(409, {'error': str(err)})
        except ValueError as err:
            code = 413 if 'payload too large' in str(err) else 400
            return self._json(code, {'error': str(err)})

    def _read_json(self):
        length = int(self.headers.get('Content-Length') or 0)
        if length < 0:
            raise ValueError('invalid content length')
        if not length:
            return {}
        if length > 4096:
            # Keep the client from blocking on a write while we reject: drain a
            # bounded amount, then answer 413.
            self.rfile.read(min(length, 65536))
            raise ValueError('payload too large')
        return json.loads(self.rfile.read(length).decode('utf-8'))

    def _read_json_object(self):
        body = self._read_json()
        if not isinstance(body, dict):
            raise ValueError('JSON body must be an object')
        return body

    @staticmethod
    def _number(body, key, default):
        value = body.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f'{key} must be a finite number')
        try:
            value = float(value)
        except OverflowError:
            raise ValueError(f'{key} must be a finite number') from None
        if not math.isfinite(value):
            raise ValueError(f'{key} must be a finite number')
        return value

    def log_message(self, *args):
        pass


def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    prune_results(RESULTS_DIR, MAX_RESULTS, MAX_RESULT_BYTES, MAX_RESULT_AGE_SECONDS)
    Handler.manager = ExperimentManager()
    server = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    print(f'uberos experiment API listening on :{PORT} (results: {RESULTS_DIR})', flush=True)

    def request_shutdown(_signum, _frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)
    try:
        server.serve_forever()
    finally:
        Handler.manager.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
