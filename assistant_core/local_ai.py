import os
from pathlib import Path
import shutil
import subprocess
import time
import requests

ROOT = Path(__file__).resolve().parent.parent


def local_session():
    session = requests.Session()
    session.trust_env = False
    return session


def available_models():
    try:
        with local_session() as session:
            response = session.get('http://127.0.0.1:11434/api/tags', timeout=2)
            response.raise_for_status()
            return [model['name'] for model in response.json()['models']]
    except (requests.RequestException, ValueError, KeyError):
        return []


def server_is_running():
    try:
        with local_session() as session:
            response = session.get('http://127.0.0.1:11434/api/version', timeout=1)
            return response.ok and isinstance(response.json().get('version'), str)
    except (requests.RequestException, ValueError, AttributeError):
        return False


def local_binary():
    for folder in ('ollama', 'ollama-cpu'):
        binary = ROOT / '.runtime' / folder / 'ollama.exe'
        if binary.is_file():
            return binary
    system_ollama = shutil.which('ollama')
    if system_ollama:
        return Path(system_ollama)
    return None


def ensure_server():
    if server_is_running():
        return
    binary = local_binary()
    if binary is None:
        raise ValueError('本地模型运行时尚未安装，请先运行模型安装程序')
    models_dir = ROOT / 'data' / 'models'
    models_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    # Keep unfinished model downloads across restarts of the portable server.
    env.update(OLLAMA_HOST='127.0.0.1:11434', OLLAMA_MODELS=str(models_dir),
               OLLAMA_CONTEXT_LENGTH='8192', OLLAMA_NO_CLOUD='1', OLLAMA_NOPRUNE='1', OLLAMA_NUM_PARALLEL='1')
    # Keep prompt logging disabled; stdout/stderr are not written to disk.
    subprocess.Popen([str(binary), 'serve'], env=env, cwd=ROOT, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    for _ in range(60):
        if server_is_running():
            return
        time.sleep(0.5)
    raise ValueError('本地 AI 服务启动失败，请检查模型运行时和显卡驱动')
