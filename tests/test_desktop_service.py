import contextlib
import importlib.util
import io
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


FAKE_SERVER = '''
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json, os
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/':
            if os.getenv('FIXTURE_BROKEN') == 'page':
                self.send_error(503)
                return
            body = b'<!doctype html><title>Radar</title>'
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            self.wfile.write(body)
            return
        elif self.path == '/api/studio/all':
            if os.getenv('FIXTURE_BROKEN') == 'data':
                self.send_error(500)
                return
            doc = {'ok': True, 'library': [], 'accounts': []}
        elif self.path == '/api/health':
            doc = {'app': os.getenv('FIXTURE_APP', 'baokuan-radar'),
                   'version': os.getenv('FIXTURE_VERSION', 'fixture-missing-version')}
        elif self.path.startswith('/api/workbench/state'):
            doc = {} if os.getenv('FIXTURE_JOB') == 'unknown' else {'job': {'name': os.getenv('FIXTURE_JOB') or None}}
        else:
            self.send_error(404)
            return
        body = json.dumps(doc).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass
ThreadingHTTPServer(('127.0.0.1', int(os.environ['BAOKUAN_PORT'])), Handler).serve_forever()
'''


class DesktopServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='radar-start-test-')
        self.root = Path(self.temp.name)
        (self.root / 'server.py').write_text(FAKE_SERVER)
        (self.root / 'other.py').write_text(FAKE_SERVER)
        (self.root / 'ui').mkdir()
        (self.root / 'ui/studio.html').write_text('<!doctype html>')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.port = sock.getsockname()[1]
        path = Path(os.environ.get('BAOKUAN_TEST_RUNTIME') or Path(__file__).resolve().parents[1] / 'runtime') / 'desktop_service.py'
        spec = importlib.util.spec_from_file_location('desktop_service_test', path)
        self.service = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.service)
        self.service.ROOT = self.root
        self.service.PORT = self.port
        self.service.URL = f'http://127.0.0.1:{self.port}'
        self.child = None
        self.started = []

    def tearDown(self):
        # Only the fixture's own verified server can be terminated here.
        pid = self.service.own_server_pid()
        if pid is not None:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGTERM)
        if self.child and self.child.poll() is None:
            self.child.terminate()
        if self.child:
            self.child.wait(timeout=5)
        for child in self.started:
            child.wait(timeout=5)
        self.temp.cleanup()

    def start_fixture(self, *, version='2.3.1', job='', app='baokuan-radar', filename='server.py', broken=''):
        env = dict(os.environ, BAOKUAN_PORT=str(self.port), FIXTURE_VERSION=version,
                   FIXTURE_JOB=job, FIXTURE_APP=app, FIXTURE_BROKEN=broken)
        self.child = subprocess.Popen([sys.executable, str(self.root / filename)], env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if self.service.read_json('/api/health'):
                return
            if self.child.poll() is not None:
                self.fail('The isolated test server exited before starting')
            time.sleep(.1)
        self.fail('The isolated test server did not start')

    def start_service(self):
        original_popen = subprocess.Popen
        def record_popen(*args, **kwargs):
            child = original_popen(*args, **kwargs)
            if args and args[0] == [sys.executable, str(self.root / 'server.py')]:
                self.started.append(child)
            return child
        with patch.object(Path, 'home', return_value=self.root), \
             patch.dict(os.environ, {'FIXTURE_VERSION':self.service.VERSION, 'FIXTURE_JOB':'', 'FIXTURE_APP':'baokuan-radar'}), \
             patch.object(subprocess, 'Popen', side_effect=record_popen), \
             contextlib.redirect_stdout(io.StringIO()):
            self.service.main()

    def test_cold_start_starts_current_server(self):
        self.start_service()
        self.assertTrue(self.service.health())

    def test_current_server_is_reused(self):
        self.start_fixture(version=self.service.VERSION)
        self.start_service()
        self.assertIsNone(self.child.poll())
        self.assertEqual(self.service.own_server_pid(), self.child.pid)

    def test_current_server_with_missing_page_is_restarted(self):
        self.start_fixture(version=self.service.VERSION, broken='page')
        self.assertFalse(self.service.health())
        self.start_service()
        self.child.wait(timeout=5)
        self.assertTrue(self.service.health())

    def test_current_server_with_broken_data_is_restarted(self):
        self.start_fixture(version=self.service.VERSION, broken='data')
        self.assertFalse(self.service.health())
        self.start_service()
        self.child.wait(timeout=5)
        self.assertTrue(self.service.health())

    def test_missing_local_ui_is_reported_before_start(self):
        (self.root / 'ui/studio.html').unlink()
        with self.assertRaisesRegex(RuntimeError, '页面文件不完整'):
            self.start_service()
        self.assertEqual(self.started, [])

    def test_idle_old_server_is_replaced(self):
        self.start_fixture()
        old_pid = self.child.pid
        self.start_service()
        self.child.wait(timeout=5)
        self.assertTrue(self.service.health())
        self.assertNotEqual(self.service.own_server_pid(), old_pid)

    def test_old_server_with_active_job_is_not_stopped(self):
        self.start_fixture(job='正在处理')
        with self.assertRaisesRegex(RuntimeError, '正在处理任务'):
            self.start_service()
        self.assertIsNone(self.child.poll())

    def test_old_server_with_unknown_job_status_is_not_stopped(self):
        self.start_fixture(job='unknown')
        with self.assertRaisesRegex(RuntimeError, '无法确认'):
            self.start_service()
        self.assertIsNone(self.child.poll())

    def test_another_program_is_never_stopped(self):
        self.start_fixture(app='another-app', filename='other.py')
        with self.assertRaisesRegex(RuntimeError, '其他程序占用'):
            self.start_service()
        self.assertIsNone(self.child.poll())

    def test_unverified_radar_process_is_never_stopped(self):
        self.start_fixture(filename='other.py')
        with self.assertRaisesRegex(RuntimeError, '无法确认它属于当前软件'):
            self.start_service()
        self.assertIsNone(self.child.poll())


if __name__ == '__main__':
    unittest.main()
