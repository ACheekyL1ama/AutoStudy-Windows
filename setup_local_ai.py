"""Install official portable Ollama and pull the local vision model."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import math
import os
import subprocess
import time
import zipfile
import requests

from assistant_core.local_ai import available_models, ensure_server, local_binary, local_session, server_is_running

ROOT = Path(__file__).resolve().parent
VERSION = 'v0.40.14'
MODEL = 'qwen3.5:4b'


def install():
    print('正在检查本地 Ollama…', flush=True)
    if not server_is_running() and local_binary() is None:
        install_runtime()
    ensure_server()
    if MODEL not in available_models():
        print(f'正在连接 Ollama 模型库，准备下载 {MODEL}…', flush=True)
        pull_model()
    else:
        print('已找到模型，直接使用。', flush=True)
    print('安装完成，可以在 AutoStudy 里启用本地 AI。', flush=True)
    print('Local AI model ready: ' + MODEL, flush=True)


def install_runtime():
    print('正在连接 GitHub，准备下载 Ollama 运行库…', flush=True)
    target = ROOT / '.runtime' / 'ollama'
    binary = target / 'ollama.exe'
    if not binary.exists():
        asset_name = 'ollama-windows-amd64.zip'
        download_url = f'https://github.com/ollama/ollama/releases/download/{VERSION}/{asset_name}'
        expected = None
        sums_resp = requests.get(f'https://github.com/ollama/ollama/releases/download/{VERSION}/sha256sum.txt', timeout=40)
        if sums_resp.ok:
            for line in sums_resp.text.splitlines():
                parts_line = line.strip().split()
                if len(parts_line) >= 2 and parts_line[-1].lstrip('./') == asset_name:
                    expected = 'sha256:' + parts_line[0].lower()
                    break
        if not expected:
            release = requests.get(f'https://api.github.com/repos/ollama/ollama/releases/tags/{VERSION}',
                                   headers={'User-Agent': 'AutoStudy'}, timeout=40)
            release.raise_for_status()
            asset = next(a for a in release.json()['assets'] if a['name'] == asset_name)
            download_url = asset['browser_download_url']
            expected = asset.get('digest')
        cache = ROOT / '.bootstrap' / 'ollama-download'
        cache.mkdir(parents=True, exist_ok=True)
        chunk = 8 * 1024 * 1024
        # Resolve the official signed asset URL once. No credentials are involved.
        response = requests.get(download_url, stream=True, timeout=40)
        response.raise_for_status()
        size = int(response.headers['Content-Length'])
        url = response.url
        response.close()

        def part(i):
            path = cache / f'{i:04d}.part'
            start, end = i * chunk, min(size - 1, (i + 1) * chunk - 1)
            if path.exists() and path.stat().st_size == end - start + 1:
                return path
            for retry in range(4):
                try:
                    r = requests.get(url, headers={'Range': f'bytes={start}-{end}'}, timeout=(30, 120))
                    r.raise_for_status()
                    if r.headers.get('Content-Range') != f'bytes {start}-{end}/{size}' or len(r.content) != end - start + 1:
                        raise ValueError('Invalid download range')
                    path.write_bytes(r.content)
                    print(f'Ollama download: part {i + 1}/{math.ceil(size/chunk)}', flush=True)
                    return path
                except Exception:
                    if retry == 3:
                        raise

        with ThreadPoolExecutor(max_workers=16) as pool:
            parts = list(pool.map(part, range(math.ceil(size / chunk))))
        archive = cache / 'ollama.zip'
        digest = hashlib.sha256()
        with archive.open('wb') as out:
            for path in parts:
                data = path.read_bytes()
                digest.update(data)
                out.write(data)
        if not expected or expected != 'sha256:' + digest.hexdigest():
            raise RuntimeError('Official release SHA256 verification failed')
        with zipfile.ZipFile(archive) as z:
            if z.testzip():
                raise RuntimeError('ZIP CRC verification failed')
            z.extractall(target)
        print('Official Ollama SHA256 and ZIP CRC verified', flush=True)
        archive.unlink(missing_ok=True)
        for path in parts:
            path.unlink(missing_ok=True)


def pull_model():
    labels = {
        'pulling manifest': '正在读取模型清单…',
        'verifying sha256 digest': '正在校验模型文件…',
        'writing manifest': '正在保存模型…',
        'success': '模型文件已下载。',
    }
    with local_session() as session:
        for attempt in range(1, 4):
            try:
                with session.post('http://127.0.0.1:11434/api/pull', json={'model': MODEL, 'stream': True},
                                  stream=True, timeout=(5, 75)) as response:
                    response.raise_for_status()
                    layers = {}
                    last = None
                    for line in response.iter_lines(chunk_size=1):
                        if not line:
                            continue
                        event = json.loads(line)
                        if event.get('error'):
                            raise RuntimeError(event['error'])
                        total = event.get('total', 0)
                        status = event.get('status', '')
                        if total:
                            completed = event.get('completed', 0)
                            number = layers.setdefault(event.get('digest', status), len(layers) + 1)
                            percent = completed * 100 // total
                            marker = (number, percent)
                            report = f'模型文件 {number}  {percent:3d}%  {completed / 1024**2:.1f} / {total / 1024**2:.1f} MiB'
                        else:
                            marker = status
                            report = labels.get(status, status)
                        if marker != last and report:
                            print(report, flush=True)
                            last = marker
                if MODEL in available_models():
                    return
                raise RuntimeError('下载连接结束，但 Ollama 还没有登记模型')
            except (requests.RequestException, RuntimeError, ValueError) as error:
                message = str(error)
                if 'redirect target not allowed' in message or 'resolves to non-public 198.18.' in message:
                    raise RuntimeError(
                        '检测到代理软件的 Fake-IP 拦截了 Ollama 模型下载（解析为非公网 IP 198.18.x.x）。\n'
                        '请在代理软件（如 Clash / Mihomo）中临时关闭 Fake-IP（切换为 Redir-Host）、'
                        '或在 fake-ip-filter 加入 +.r2.cloudflarestorage.com、或临时关闭代理直连后重新双击 Install-AI.bat。'
                    ) from error
                print(f'第 {attempt} 次下载中断。{error}', flush=True)
                if attempt == 3:
                    raise RuntimeError('下载暂未完成，请恢复网络后再次运行安装程序。') from error
                print('正在重试，已下载的部分会保留。', flush=True)
                time.sleep(2)


if __name__ == '__main__':
    try:
        install()
    except (OSError, requests.RequestException, RuntimeError, ValueError) as error:
        raise SystemExit(f'安装未完成。{error}') from None
