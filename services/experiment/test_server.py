#!/usr/bin/env python3
"""SLAM 실험 API(services/experiment/server.py)의 에러 경로 테스트.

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
            return err.code, err.read().decode()

    def test_index_and_health(self):
        code, body = self.request('GET', '/')
        self.assertEqual(code, 200)
        self.assertIn('SLAM Lab', body)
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
        self.assertIn('error', json.loads(body))

    def test_oversized_payload_413(self):
        self.wait_idle()
        code, _ = self.request('POST', '/api/start', raw=b'x' * 5000)
        self.assertEqual(code, 413)

    def test_invalid_json_400(self):
        self.wait_idle()
        code, _ = self.request('POST', '/api/start', raw=b'{not json')
        self.assertEqual(code, 400)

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

    def test_evaluate_while_running_409(self):
        self.wait_idle()
        code, _ = self.request('POST', '/api/start', {'duration': 30})
        self.assertEqual(code, 200)
        code, _ = self.request('POST', '/api/runs/20200101-000000/evaluate', {})
        self.assertEqual(code, 409)
        self.request('POST', '/api/stop')
        self.wait_idle()


if __name__ == '__main__':
    unittest.main(verbosity=2)
