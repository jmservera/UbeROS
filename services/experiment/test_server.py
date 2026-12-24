#!/usr/bin/env python3
"""Error-path tests for the SLAM experiment API (services/experiment/server.py).

Verify the HTTP contract using a fake workspace (sleep script), without ROS/Gazebo:
  - Successful responses (/, /healthz, /api/status)
  - 404 for unknown paths
  - 409 for duplicate starts and stopping while idle
  - 409 for an unbuilt workspace
  - 413 for oversized payloads, 400 for malformed JSON
  - Duration upper-bound clamping

Run inside the ROS container with /experiment mounted:
  python3 /experiment/test_server.py

SLAM 실험 API(services/experiment/server.py)의 에러 경로 테스트.

실제 ROS/Gazebo 없이 가짜 워크스페이스(sleep 스크립트)로 HTTP 계약만 검증한다:
  - 정상 응답(/, /healthz, /api/status)
  - 404 알 수 없는 경로
  - 409 실행 중 중복 시작 / 실행 중이 아닐 때 stop
  - 409 워크스페이스 미빌드
  - 413 과대 payload, 400 잘못된 JSON
  - duration 상한 클램프

실행 (ROS 컨테이너 안, /experiment 가 마운트된 곳):
  python3 /experiment/test_server.py
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

BASE = tempfile.mkdtemp(prefix='exp-api-test-')
RESULTS = os.path.join(BASE, 'results')
WS = os.path.join(BASE, 'ws')
os.makedirs(os.path.join(WS, 'install'))
open(os.path.join(WS, 'install/setup.bash'), 'w').close()
SCRIPT_DIR = os.path.join(WS, 'src/uberos_slam_tools/scripts')
os.makedirs(SCRIPT_DIR)
with open(os.path.join(SCRIPT_DIR, 'slam_experiment.sh'), 'w', encoding='utf-8') as _h:
    _h.write('#!/usr/bin/env bash\nsleep 30\n')

os.environ['EXPERIMENT_RESULTS_DIR'] = RESULTS
os.environ['EXPERIMENT_WORKSPACE'] = WS
os.environ['EXPERIMENT_TIMEOUT_GRACE'] = '60'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Import after configuring the environment.
import server  # noqa: E402  (env 설정 후 import)


class ExperimentApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.Handler.manager = server.ExperimentManager()
        cls.manager = server.Handler.manager
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.base = f'http://127.0.0.1:{cls.httpd.server_address[1]}'
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        if cls.manager.status()['state'] == 'running':
            try:
                cls.manager.stop()
            except RuntimeError:
                pass
            cls.wait_idle()
        cls.httpd.shutdown()
        cls.httpd.server_close()
        shutil.rmtree(BASE, ignore_errors=True)

    @classmethod
    def wait_idle(cls, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            if cls.manager.status()['state'] != 'running':
                return
            time.sleep(0.5)
        raise AssertionError('experiment did not stop in time')

    def request(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        req = urllib.request.Request(
            self.base + path, data=data, method=method,
            headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=15) as res:
                return res.status, res.read().decode()
        except urllib.error.HTTPError as err:
            try:
                return err.code, err.read().decode()
            finally:
                err.close()

    def make_evaluable_run(self, run_id):
        run_dir = os.path.join(RESULTS, run_id)
        bag = os.path.join(run_dir, 'bag')
        os.makedirs(bag, exist_ok=True)
        with open(os.path.join(bag, 'metadata.yaml'), 'w', encoding='utf-8') as handle:
            handle.write('rosbag2_bagfile_information: {}\n')
        return run_dir

    def test_index_and_health(self):
        code, body = self.request('GET', '/')
        self.assertEqual(code, 200)
        self.assertIn('SLAM Lab', body)
        self.assertIn("log.log ?? ''", body)
        code, body = self.request('GET', '/healthz')
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {'status': 'ok'})

    def test_status_shape(self):
        code, body = self.request('GET', '/api/status')
        self.assertEqual(code, 200)
        status = json.loads(body)
        self.assertIn(status['state'], ('idle', 'running', 'finished'))
        for key in ('run_id', 'started_at', 'duration', 'elapsed_s',
                    'timed_out', 'exit_code', 'metrics'):
            self.assertIn(key, status)

    def test_unknown_path_404(self):
        self.assertEqual(self.request('GET', '/api/nope')[0], 404)

    def test_stop_when_idle_409(self):
        self.wait_idle()
        self.assertEqual(self.request('POST', '/api/stop')[0], 409)

    def test_double_start_409_then_stop(self):
        self.wait_idle()
        code, body = self.request('POST', '/api/start', {'duration': 30})
        self.assertEqual(code, 200)
        self.assertIn('run_id', json.loads(body))
        self.assertEqual(self.request('POST', '/api/start', {'duration': 30})[0], 409)
        self.assertEqual(self.request('POST', '/api/stop')[0], 200)
        self.wait_idle()

    def test_start_rejected_while_evaluation_is_active(self):
        self.wait_idle()
        self.manager.eval_lock.acquire()
        try:
            code, body = self.request('POST', '/api/start', {'duration': 30})
        finally:
            self.manager.eval_lock.release()
        self.assertEqual(code, 409)
        self.assertIn('Re-evaluation is in progress', json.loads(body)['error'])

    def test_duration_clamped(self):
        self.wait_idle()
        code, body = self.request('POST', '/api/start', {'duration': 9999})
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)['duration'], 600)
        self.assertEqual(self.request('POST', '/api/stop')[0], 200)
        self.wait_idle()

    def test_missing_workspace_409(self):
        self.wait_idle()
        original = server.WORKSPACE
        server.WORKSPACE = os.path.join(BASE, 'does-not-exist')
        try:
            code, body = self.request('POST', '/api/start', {'duration': 10})
        finally:
            server.WORKSPACE = original
        self.assertEqual(code, 409)
        error = json.loads(body)['error']
        self.assertIn('Workspace has not been built', error)
        self.assertIn('워크스페이스가 빌드되지 않았습니다', error)

    def test_oversized_payload_413(self):
        self.wait_idle()
        code, _ = self.request('POST', '/api/start', raw=b'x' * 5000)
        self.assertEqual(code, 413)

    def test_invalid_json_400(self):
        self.wait_idle()
        code, _ = self.request('POST', '/api/start', raw=b'{not json')
        self.assertEqual(code, 400)

    def test_non_object_and_invalid_numeric_bodies_return_400(self):
        cases = [
            ('/api/start', b'[]'),
            ('/api/start', b'null'),
            ('/api/start', b'{"duration": null}'),
            ('/api/start', b'{"duration": true}'),
            ('/api/start', b'{"duration": 1e10000}'),
            ('/api/runs/20200101-000000/evaluate', b'[]'),
            ('/api/runs/20200101-000000/evaluate', b'{"delta": null}'),
            ('/api/runs/20200101-000000/evaluate', b'{"delta": 1e10000}'),
        ]
        for path, raw in cases:
            with self.subTest(path=path, raw=raw):
                code, _ = self.request('POST', path, raw=raw)
                self.assertEqual(code, 400)

    def test_non_finite_metrics_are_json_null(self):
        run_id = '20261221-120000'
        run_dir = os.path.join(RESULTS, run_id)
        os.makedirs(run_dir, exist_ok=True)
        with open(os.path.join(run_dir, 'metrics.md'), 'w', encoding='utf-8') as handle:
            handle.write('| metric | value |\n|---|---|\n| rpe_trans_rmse_m | nan |\n')
        with self.manager.lock:
            previous_run_id = self.manager.run_id
            self.manager.run_id = run_id
        try:
            code, body = self.request('GET', '/api/status')
        finally:
            with self.manager.lock:
                self.manager.run_id = previous_run_id
        self.assertEqual(code, 200)
        self.assertIsNone(json.loads(body)['metrics']['rpe_trans_rmse_m'])

    def test_evaluate_unknown_run_409(self):
        self.wait_idle()
        code, _ = self.request('POST', '/api/runs/20200101-000000/evaluate', {})
        self.assertEqual(code, 409)

    def test_evaluate_invalid_run_id_404(self):
        code, _ = self.request('POST', '/api/runs/not-a-run/evaluate', {})
        self.assertEqual(code, 404)

    def test_evaluate_bad_params_400(self):
        self.wait_idle()
        code, _ = self.request('POST', '/api/runs/20200101-000000/evaluate', {'delta': 0})
        self.assertEqual(code, 400)

    def test_evaluate_sources_overlay_and_ignores_empty_ground_truth(self):
        self.wait_idle()
        run_id = '20261221-120001'
        run_dir = self.make_evaluable_run(run_id)
        with open(os.path.join(run_dir, 'gt.tum'), 'w', encoding='utf-8'):
            pass
        with open(os.path.join(WS, 'install/setup.bash'), 'w', encoding='utf-8') as handle:
            handle.write('export TEST_OVERLAY_VALUE=loaded\n')
        fake_bin = os.path.join(BASE, 'fake-bin')
        os.makedirs(fake_bin, exist_ok=True)
        executable = os.path.join(fake_bin, 'ros2')
        with open(executable, 'w', encoding='utf-8') as handle:
            handle.write(
                '#!/usr/bin/env bash\n'
                'printf "%s\\n" "${TEST_OVERLAY_VALUE:-missing}" > "$OVERLAY_CAPTURE"\n'
                'printf "%s\\n" "$@" > "$ARGS_CAPTURE"\n')
        os.chmod(executable, 0o755)
        overlay_capture = os.path.join(BASE, 'overlay.txt')
        args_capture = os.path.join(BASE, 'args.txt')
        with patch.dict(os.environ, {
            'PATH': fake_bin + os.pathsep + os.environ.get('PATH', ''),
            'OVERLAY_CAPTURE': overlay_capture,
            'ARGS_CAPTURE': args_capture,
        }):
            self.manager.evaluate(run_id)
        with open(overlay_capture, encoding='utf-8') as handle:
            self.assertEqual(handle.read().strip(), 'loaded')
        with open(args_capture, encoding='utf-8') as handle:
            self.assertNotIn('--gt', handle.read().splitlines())

    def test_evaluate_timeout_kills_the_process_group(self):
        self.wait_idle()
        run_id = '20261221-120002'
        self.make_evaluable_run(run_id)
        fake_bin = os.path.join(BASE, 'timeout-bin')
        os.makedirs(fake_bin, exist_ok=True)
        marker = os.path.join(BASE, 'surviving-child')
        child_code = (
            'import pathlib, signal, sys, time; '
            'signal.signal(signal.SIGTERM, signal.SIG_IGN); '
            'time.sleep(2); pathlib.Path(sys.argv[1]).write_text("survived")')
        executable = os.path.join(fake_bin, 'ros2')
        with open(executable, 'w', encoding='utf-8') as handle:
            handle.write(
                '#!/usr/bin/env python3\n'
                'import os, subprocess, sys, time\n'
                f'subprocess.Popen([sys.executable, "-c", {child_code!r}, '
                'os.environ["CHILD_MARKER"]])\n'
                'time.sleep(30)\n')
        os.chmod(executable, 0o755)
        original_timeout = server.EVAL_TIMEOUT
        original_grace = server.EVAL_TERMINATION_GRACE
        server.EVAL_TIMEOUT = 0.3
        server.EVAL_TERMINATION_GRACE = 0.1
        try:
            with patch.dict(os.environ, {
                'PATH': fake_bin + os.pathsep + os.environ.get('PATH', ''),
                'CHILD_MARKER': marker,
            }):
                with self.assertRaisesRegex(RuntimeError, 'timed out'):
                    self.manager.evaluate(run_id)
        finally:
            server.EVAL_TIMEOUT = original_timeout
            server.EVAL_TERMINATION_GRACE = original_grace
        time.sleep(2.1)
        self.assertFalse(os.path.exists(marker))

    def test_evaluate_while_running_409(self):
        self.wait_idle()
        code, _ = self.request('POST', '/api/start', {'duration': 30})
        self.assertEqual(code, 200)
        code, _ = self.request('POST', '/api/runs/20200101-000000/evaluate', {})
        self.assertEqual(code, 409)
        self.request('POST', '/api/stop')
        self.wait_idle()

    def test_shutdown_stops_an_active_experiment(self):
        manager = server.ExperimentManager()
        manager.start(30)
        manager.shutdown()
        self.assertIsNotNone(manager.proc.poll())


class PruneResultsTest(unittest.TestCase):
    """Unit tests for result retention policies (count and capacity).

    결과 보존 정책(개수 + 용량) 단위 테스트.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='exp-prune-')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _make_run(self, name, size):
        path = os.path.join(self.dir, name)
        os.makedirs(path)
        with open(os.path.join(path, 'blob'), 'wb') as handle:
            handle.write(b'x' * size)
        return path

    def test_count_policy(self):
        for i in range(5):
            self._make_run(f'2026010{i}-000000', 10)
        removed = server.prune_results(self.dir, 2)
        self.assertEqual(len(removed), 3)
        self.assertEqual(sorted(os.listdir(self.dir)),
                         ['20260103-000000', '20260104-000000'])

    def test_size_policy(self):
        names = [f'2026010{i}-000000' for i in range(4)]
        for name in names:
            self._make_run(name, 1000)
        removed = server.prune_results(self.dir, 10, max_bytes=2500)
        # Keep only the newest two (2000B); delete the older two.
        # 최신 2개(2000B)만 유지, 오래된 2개 삭제.
        self.assertEqual(sorted(os.listdir(self.dir)), names[-2:])
        self.assertEqual(len(removed), 2)

    def test_newest_and_active_are_kept(self):
        names = [f'2026010{i}-000000' for i in range(3)]
        for name in names:
            self._make_run(name, 1000)
        server.prune_results(self.dir, 1, max_bytes=1, active_run_id=names[0])
        # Keep the newest run and the active directory even above the size limit.
        # 크기 초과여도 최신 실행과 실행 중 디렉터리는 남는다.
        self.assertEqual(sorted(os.listdir(self.dir)), [names[0], names[2]])

    def test_size_policy_disabled(self):
        for i in range(3):
            self._make_run(f'2026010{i}-000000', 1000)
        server.prune_results(self.dir, 10, max_bytes=0)
        self.assertEqual(len(os.listdir(self.dir)), 3)

    def test_age_policy(self):
        names = [f'2026010{i}-000000' for i in range(3)]
        for name in names:
            self._make_run(name, 10)
        old = time.time() - 10 * 86400
        for name in names[:2]:
            os.utime(os.path.join(self.dir, name), (old, old))
        removed = server.prune_results(self.dir, 10, max_age_seconds=7 * 86400)
        self.assertEqual(sorted(os.listdir(self.dir)), [names[2]])
        self.assertEqual(len(removed), 2)

    def test_age_policy_keeps_newest(self):
        self._make_run('20260101-000000', 10)
        old = time.time() - 100 * 86400
        os.utime(os.path.join(self.dir, '20260101-000000'), (old, old))
        server.prune_results(self.dir, 10, max_age_seconds=86400)
        self.assertEqual(os.listdir(self.dir), ['20260101-000000'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
