"""Bounded TAP/UWS transport with durable job URLs; no automatic POST retries."""

from http.client import IncompleteRead
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import os
import math
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
import xml.etree.ElementTree as ET

from starmaps.catalog_download import RETRYABLE_HTTP_CODES, utc_now
from starmaps.hipparcos_download import file_sha256


def local_name(tag):
    return tag.rsplit('}', 1)[-1]


def retry_after_seconds(value):
    if not value:
        return None
    try:
        seconds = float(value)
        return max(0., seconds) if math.isfinite(seconds) else None
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            return max(0., (date-datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return None


class TapHTTPError(OSError):
    """Bounded public-service diagnostics, without cookies or authorization."""
    def __init__(self, status, *, details):
        super().__init__(f'TAP HTTP {status}')
        self.status = status
        self.details = details


class TapClient:
    def __init__(self, base_url, *, timeout=60, retries=2, token=None, opener=None, sleep=time.sleep):
        parts = urlsplit(base_url)
        if parts.scheme != 'https' or not parts.netloc or parts.query or parts.fragment or parts.username:
            raise ValueError('TAP URL must be HTTPS without credentials/query/fragment')
        if not 0 < timeout <= 120 or not isinstance(retries, int) or not 0 <= retries <= 5:
            raise ValueError('Timeout must be (0,120] and retries an integer from 0 to 5')
        self.base_url = base_url.rstrip('/')
        self.timeout, self.retries = timeout, retries
        self.token, self.sleep = token, sleep
        self.on_job_url = None
        owner = self
        class ScopedRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                owner.check_url(newurl)  # Check before urllib can forward Authorization.
                if req.get_method() == 'POST' and req.full_url == owner.base_url+'/async' and owner.on_job_url:
                    owner.on_job_url(owner.check_job_url(newurl))
                return super().redirect_request(req, fp, code, msg, headers, newurl)
        self.redirect_handler = ScopedRedirect()
        self.opener = opener or build_opener(self.redirect_handler).open

    def check_url(self, url):
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc != urlsplit(self.base_url).netloc or parts.username or parts.fragment:
            raise ValueError('TAP job/result URL must remain on the configured HTTPS host')
        return url

    def check_job_url(self, url):
        self.check_url(url)
        prefix = self.base_url+'/async/'
        if not url.startswith(prefix) or urlsplit(url).query or not url[len(prefix):] or '/' in url[len(prefix):]:
            raise ValueError('Expected a single job ID under the configured TAP /async endpoint')
        return url

    def download(self, url, path, *, max_bytes, form=None):
        """Stream GETs with bounded retries; POSTs are never blindly retried."""
        self.check_url(url)
        path = Path(path)
        if path.exists():
            raise FileExistsError(path)
        partial = path.with_name(path.name + '.part')
        headers = {'User-Agent': 'starmaps-gaia-downloader/1.0', 'Accept-Encoding': 'identity'}
        if form is None:
            # UWS job descriptions are mutable. A cached EXECUTING response
            # must not conceal completion/abortion on a later poll.
            headers.update({'Cache-Control': 'no-cache', 'Pragma': 'no-cache'})
        if self.token:
            headers['Authorization'] = 'Token ' + self.token
        payload = urlencode(form).encode() if form is not None else None
        request = Request(url, data=payload, headers=headers)
        attempts = 1 if form is not None else self.retries + 1
        started = time.monotonic()
        failures = []
        try:
            for attempt in range(attempts):
                try:
                    with self.opener(request, timeout=self.timeout) as response:
                        self.check_url(response.geturl())
                        if response.status != 200 or response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                            raise ValueError('Expected complete HTTP 200 identity-encoded TAP response')
                        length = response.headers.get('Content-Length')
                        length = int(length) if length is not None else None
                        if length is not None and not 0 <= length <= max_bytes:
                            raise ValueError('TAP response exceeds byte budget')
                        total = 0
                        with partial.open('wb') as stream:
                            while True:
                                chunk = response.read(min(1024 * 1024, max_bytes - total + 1))
                                if not chunk:
                                    break
                                total += len(chunk)
                                if total > max_bytes:
                                    raise ValueError('TAP response exceeds byte budget')
                                stream.write(chunk)
                        if length is not None and total != length:
                            raise IncompleteRead(b'', max(0, length - total))
                        info = {'url': url, 'final_url': response.geturl(), 'retrieved_utc': utc_now(),
                                'http_status': response.status, 'attempts': attempt + 1, 'bytes': total,
                                'elapsed_seconds': round(time.monotonic()-started, 6),
                                'retry_history': failures,
                                'sha256': file_sha256(partial), 'headers': {key: response.headers[key] for key in
                                    ('Content-Type', 'Content-Length', 'ETag', 'Last-Modified') if key in response.headers}}
                    os.rename(partial, path)
                    return info
                except HTTPError as error:
                    code = error.code
                    error_headers = error.headers or {}
                    try:
                        excerpt = error.read(2048).decode('utf-8', errors='replace')
                    except (OSError, IncompleteRead):
                        excerpt = 'Error body could not be read completely'
                    details = {'status': code, 'method': request.get_method(), 'attempts': attempt+1,
                               'elapsed_seconds': round(time.monotonic()-started, 6),
                               'headers': {k: error_headers[k] for k in ('Date','Content-Type','Retry-After')
                                           if k in error_headers},
                               'retry_after_seconds': retry_after_seconds(error_headers.get('Retry-After')),
                               'body_excerpt': excerpt}
                    failures.append(details)
                    error.close()
                    if code not in RETRYABLE_HTTP_CODES or attempt + 1 == attempts:
                        raise TapHTTPError(code, details=details) from error
                except (URLError, TimeoutError, IncompleteRead, ConnectionError) as error:
                    if attempt + 1 == attempts:
                        raise OSError(f'TAP transport failed: {type(error).__name__}') from error
                partial.unlink(missing_ok=True)
                self.sleep(min(2 ** attempt, 8))
        finally:
            partial.unlink(missing_ok=True)

    def sync(self, query, path, *, maxrec=1000, max_bytes=1024 * 1024):
        url = self.base_url + '/sync?' + urlencode({'REQUEST': 'doQuery', 'LANG': 'ADQL',
            'QUERY': query, 'FORMAT': 'votable', 'MAXREC': maxrec})
        return self.download(url, path, max_bytes=max_bytes)

    def submit(self, query, path, *, maxrec, run_id, on_job_url=None):
        # Persist Location BEFORE following the 303. The redirected GET may fail
        # even though creation succeeded; repeating that POST could orphan jobs.
        self.on_job_url = on_job_url
        try:
            info = self.download(self.base_url + '/async', path, max_bytes=1024 * 1024,
                form={'REQUEST': 'doQuery', 'LANG': 'ADQL', 'QUERY': query, 'FORMAT': 'votable',
                      'MAXREC': maxrec, 'RUNID': run_id})
            job_url = self.check_job_url(info['final_url'].rstrip('/'))
            if on_job_url:
                on_job_url(job_url)
            return job_url, info
        finally:
            self.on_job_url = None

    def describe(self, job_url, path):
        info = self.download(self.check_url(job_url), path, max_bytes=1024 * 1024)
        root = ET.fromstring(Path(path).read_bytes())
        phase = next((element.text or '' for element in root.iter() if local_name(element.tag) == 'phase'), '').strip()
        query = next((element.text or '' for element in root.iter() if local_name(element.tag) == 'parameter'
                      and element.attrib.get('id', '').lower() == 'query'), None)
        parameters = {element.attrib.get('id', '').lower(): element.text or '' for element in root.iter()
                      if local_name(element.tag) == 'parameter'}
        results = [element for element in root.iter() if local_name(element.tag) == 'result']
        result = None
        if results:
            raw_url = results[0].attrib.get('{http://www.w3.org/1999/xlink}href')
            result = self.check_url(urljoin(job_url + '/', raw_url)) if raw_url else job_url + '/results/result'
        return {'phase': phase, 'query': query, 'parameters': parameters, 'result_url': result, 'http': info}

    def start(self, job_url, path):
        return self.download(job_url + '/phase', path, max_bytes=1024 * 1024, form={'PHASE': 'RUN'})
