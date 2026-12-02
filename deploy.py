#!/usr/bin/env python3
"""Deploy jBot to remote server via SSH/SFTP."""

import os
import stat
import sys
from pathlib import Path

import paramiko
from dotenv import load_dotenv

LOCAL_DIR = Path(__file__).resolve().parent
load_dotenv(LOCAL_DIR / ".env")

# Server ma'lumotlari .env dan olinadi (repoga tushmaydi). .env.example ga qarang.
HOST = os.getenv("DEPLOY_HOST", "")
PORT = int(os.getenv("DEPLOY_PORT", "22"))
USER = os.getenv("DEPLOY_USER", "")
PASSWORD = os.getenv("DEPLOY_PASSWORD", "")
REMOTE_DIR = os.getenv("DEPLOY_REMOTE_DIR", "/home/youruser/jbot")

if not (HOST and USER and PASSWORD):
    raise SystemExit(
        "DEPLOY_HOST / DEPLOY_USER / DEPLOY_PASSWORD .env da to'ldirilmagan."
    )

SKIP_NAMES = {
    "__pycache__",
    ".git",
    "bot.log",
    "test_acceptance.py",
    "QOLLANMA.txt",
    "deploy.py",
}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def should_upload(path: Path) -> bool:
    if path.name in SKIP_NAMES:
        return False
    if path.suffix in SKIP_SUFFIXES:
        return False
    return True


def collect_files(base: Path) -> list[Path]:
    files = []
    for root, dirs, filenames in os.walk(base):
        dirs[:] = [d for d in dirs if d not in SKIP_NAMES]
        for name in filenames:
            p = Path(root) / name
            if should_upload(p):
                files.append(p)
    return files


def run(ssh: paramiko.SSHClient, cmd: str, sudo: bool = False) -> tuple[int, str, str]:
    """Buyruqni bajaradi. sudo=True bo'lsa parol stdin orqali beriladi —
    buyruq qatoriga ham, ekranga ham yozilmaydi."""
    print(f"$ {'sudo ' if sudo else ''}{cmd}")
    if sudo:
        stdin, stdout, stderr = ssh.exec_command(f"sudo -S -p '' {cmd}")
        stdin.write(PASSWORD + "\n")
        stdin.flush()
    else:
        _, stdout, stderr = ssh.exec_command(cmd, get_pty=True)
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    code = stdout.channel.recv_exit_status()
    if out.strip():
        print(out.strip())
    if err.strip() and code != 0:
        print(err.strip(), file=sys.stderr)
    return code, out, err


def main() -> int:
    print(f"Connecting to {USER}@{HOST}:{PORT}...")
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=30)

    sftp = ssh.open_sftp()

    run(ssh, f"mkdir -p {REMOTE_DIR}/{{database,handlers,keyboards,locales,services,states,utils}}")

    def ensure_remote_dir(sftp_client, remote_file_path: str) -> None:
        remote_dir = os.path.dirname(remote_file_path).replace("\\", "/")
        if not remote_dir or remote_dir == "/":
            return
        is_abs = remote_dir.startswith("/")
        parts = [p for p in remote_dir.split("/") if p]
        built = ""
        for part in parts:
            built = f"{built}/{part}" if built else (f"/{part}" if is_abs else part)
            try:
                sftp_client.stat(built)
            except FileNotFoundError:
                sftp_client.mkdir(built)

    files = collect_files(LOCAL_DIR)
    print(f"Uploading {len(files)} files to {REMOTE_DIR}...")
    for local_path in files:
        rel = local_path.relative_to(LOCAL_DIR).as_posix()
        remote_path = f"{REMOTE_DIR}/{rel}"
        ensure_remote_dir(sftp, remote_path)
        sftp.put(str(local_path), remote_path)
        print(f"  + {rel}")

    sftp.close()

    service = f"""[Unit]
Description=Envato Magnific Telegram Bot (jBot)
After=network.target

[Service]
Type=simple
User={USER}
WorkingDirectory={REMOTE_DIR}
Environment=PYTHONUNBUFFERED=1
ExecStart={REMOTE_DIR}/venv/bin/python main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
"""

    run(ssh, f"cat > /tmp/jbot.service << 'EOFSERVICE'\n{service}EOFSERVICE")

    # Faqat jbot ga tegadi: o'z papkasi, o'z venv'i, o'z systemd xizmati.
    # Serverdagi boshqa ilovalar (boshqa main.py jarayonlari) to'xtatilmaydi —
    # eski bot jarayonini systemctl restart o'zi almashtiradi (pkill ishlatilmaydi).
    commands = [
        ("python3 --version || python --version", False),
        (f"cd {REMOTE_DIR} && python3 -m venv venv", False),
        (f"cd {REMOTE_DIR} && ./venv/bin/pip install --upgrade pip", False),
        (f"cd {REMOTE_DIR} && ./venv/bin/pip install -r requirements.txt", False),
        ("cp /tmp/jbot.service /etc/systemd/system/jbot.service", True),
        ("systemctl daemon-reload", True),
        ("systemctl enable jbot", True),
        ("systemctl restart jbot", True),
        ("sleep 3", False),
        ("systemctl status jbot --no-pager -l", True),
    ]

    for cmd, use_sudo in commands:
        code, _, err = run(ssh, cmd, sudo=use_sudo)
        if code != 0 and "python3 -m venv" not in cmd:
            if "systemctl status" in cmd:
                continue
            print(f"Warning: command failed with {code}", file=sys.stderr)

    ssh.close()
    print("\nDeploy finished.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
