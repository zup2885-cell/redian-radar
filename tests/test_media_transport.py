import http.client
import importlib
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import unittest
from unittest.mock import patch,MagicMock

RUNTIME=Path(os.environ.get('RADAR_TEST_RUNTIME') or Path(__file__).resolve().parents[1]/'runtime')
sys.path.insert(0,str(RUNTIME))
import media_transport as m


def address(value):return [(socket.AF_INET,socket.SOCK_STREAM,6,'',(value,443))]


class MediaTransport(unittest.TestCase):
    def setUp(self):m._CACHE.clear()

    def test_fake_dns_uses_authenticated_public_resolution(self):
        with patch.object(m.socket,'getaddrinfo',return_value=address('198.18.3.114')),patch.object(m,'doh',return_value=['8.8.8.8']) as doh:
            self.assertEqual(m.target('https://v.douyinvod.com/a.mp4')[1],['8.8.8.8']);doh.assert_called_once()

    def test_private_dns_is_never_silently_allowed(self):
        for private in ['127.0.0.1','10.0.0.1','169.254.169.254','192.168.1.2','0.0.0.0','::1']:
            with patch.object(m.socket,'getaddrinfo',return_value=address(private)),patch.object(m,'doh') as doh:
                with self.assertRaises(ValueError):m.target('https://v.douyinvod.com/video')
                doh.assert_not_called()

    def test_unallowlisted_host_and_credentials_fail_before_dns(self):
        for url in ['https://localhost/a','https://douyinvod.com.evil.test/a','http://v.douyinvod.com/a','https://u:p@v.douyinvod.com/a','https://v.douyinvod.com:444/a','file:///tmp/a','https://v.douyinvod.com/a\nHost:x']:
            with patch.object(m,'resolve') as lookup:
                with self.assertRaises(ValueError):m.target(url)
                lookup.assert_not_called()

    def test_normal_public_dns_is_reused_and_cached(self):
        with patch.object(m.socket,'getaddrinfo',return_value=address('8.8.4.4')) as resolver,patch.object(m,'doh') as doh:
            self.assertEqual(m.resolve('v.douyinvod.com'),['8.8.4.4']);m.resolve('v.douyinvod.com')
            resolver.assert_called_once();doh.assert_not_called()

    def test_mixed_private_public_dns_is_rejected(self):
        with patch.object(m.socket,'getaddrinfo',return_value=address('8.8.8.8')+address('10.0.0.1')):
            with self.assertRaises(ValueError):m.resolve('v.douyinvod.com')

    def test_connection_pins_public_ip_and_keeps_tls_hostname(self):
        connection=m.PinnedHTTPS('v.douyinvod.com','8.8.8.8')
        self.assertTrue(connection._context.check_hostname)
        self.assertEqual(connection._context.verify_mode,ssl.CERT_REQUIRED)
        sock=MagicMock();context=MagicMock();connection._context=context
        with patch.object(m.socket,'create_connection',return_value=sock) as dial:
            connection.connect();dial.assert_called_once_with(('8.8.8.8',443),30)
            context.wrap_socket.assert_called_once_with(sock,server_hostname='v.douyinvod.com')
        with self.assertRaises(ValueError):m.PinnedHTTPS('v.douyinvod.com','127.0.0.1')

    def test_doh_rejects_private_answers_and_wrong_question(self):
        for doc in [{'Status':0,'Question':[{'name':'v.douyinvod.com','type':1}],'Answer':[{'type':1,'data':'127.0.0.1'}]},
                    {'Status':0,'Question':[{'name':'evil.test','type':1}],'Answer':[{'type':1,'data':'8.8.8.8'}]}]:
            con=MagicMock();con.getresponse.return_value.status=200;con.getresponse.return_value.read.return_value=json.dumps(doc).encode()
            with patch.object(m,'PinnedHTTPS',return_value=con):
                with self.assertRaises(ValueError):m.doh('v.douyinvod.com')

    def test_redirect_to_private_or_other_site_is_rejected(self):
        con=MagicMock();con.getresponse.return_value.status=302;con.getresponse.return_value.getheader.return_value='https://evil.test/a'
        with patch.object(m,'resolve',return_value=['8.8.8.8']),patch.object(m,'PinnedHTTPS',return_value=con) as constructor:
            with self.assertRaises(ValueError):
                with m.open_media('https://v.douyinvod.com/a'):pass
            constructor.assert_called_once()

    def test_html_is_not_transcribed_as_video(self):
        from contextlib import contextmanager
        @contextmanager
        def response(*a,**k):
            r=MagicMock();r.getheader.return_value='text/html';yield r
        with patch.object(m,'open_media',response),tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):m.download('https://v.douyinvod.com/a',Path(folder)/'a.mp4')

    def test_streamed_size_limit_is_enforced(self):
        from contextlib import contextmanager
        @contextmanager
        def response(*a,**k):
            r=MagicMock();r.getheader.return_value=None;r.read.side_effect=[b'123456',b'123456',b''];yield r
        with patch.object(m,'open_media',response),tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):m.download('https://v.douyinvod.com/a',Path(folder)/'a.mp4',max_bytes=10)


if __name__=='__main__':unittest.main()
