"""Run an isolated Apache 2.4 lab on Windows or Debian/Ubuntu."""

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
STATE = ROOT / ".lab"
CONFIG = STATE / "httpd.conf"
STOP = STATE / "stop.request"
WINDOWS = os.name == "nt"
DEFAULT_PORTS = {"HTTP": 18080, "HTTPS": 18443, "BACKEND": 18081, "SECONDARY": 18082}
MODULES = (
    "authn_core authn_file authz_core authz_host authz_user auth_basic "
    "log_config mime dir alias rewrite headers filter deflate proxy proxy_http "
    "socache_shmcb ssl http2 status slotmem_shm proxy_balancer lbmethod_byrequests"
).split()


def ports():
    values = {key: int(os.getenv(f"LAB_{key}_PORT", default))
              for key, default in DEFAULT_PORTS.items()}
    if len(set(values.values())) != len(values) or any(not 1024 <= n <= 65535 for n in values.values()):
        raise ValueError("Choose distinct LAB_*_PORT values between 1024 and 65535.")
    return values


def executable(name):
    install = os.getenv("HTTPD_ROOT")
    if install:
        path = Path(install) / "bin" / (name + ".exe" if WINDOWS else name)
        if path.is_file():
            return str(path)
    names = ("apache2", "httpd") if name == "httpd" and not WINDOWS else (name,)
    for candidate in names:
        path = shutil.which(candidate)
        if path:
            return path
        standard = Path("/usr/sbin") / candidate
        if not WINDOWS and standard.is_file():
            return str(standard)
    raise RuntimeError(f"Cannot find {name}. See README.md for required packages or HTTPD_ROOT.")


def httpd(*args):
    return [executable("httpd"), "-d", str(STATE), "-f", str(CONFIG), *args]


@contextmanager
def instance_lock():
    # Kernel releases the lock if the foreground runner exits unexpectedly.
    with (STATE / "runner.lock").open("a+b") as f:
        f.seek(0)
        try:
            if WINDOWS:
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise BlockingIOError("This checkout already has a running lab.") from exc
        try:
            yield
        finally:
            if WINDOWS:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def prepare(values):
    binary = executable("httpd")
    module_dir = (Path(binary).resolve().parents[1] / "modules" if WINDOWS
                  else Path("/usr/lib/apache2/modules"))
    compiled = subprocess.check_output([binary, "-l"], text=True)
    modules = MODULES if WINDOWS else ["mpm_event", *MODULES]
    lines = [f'Define LAB_ROOT "{ROOT.as_posix()}"']
    lines.extend(f"Define {key}_PORT {value}" for key, value in values.items())
    for name in modules:
        if f"mod_{name}.c" in compiled or f" {name}.c" in compiled:
            continue
        module = module_dir / f"mod_{name}.so"
        if not module.is_file():
            raise RuntimeError(f"Required Apache module missing: {module}")
        lines.append(f'LoadModule {name}_module "{module.as_posix()}"')
    if not WINDOWS:
        if os.getuid() == 0:
            raise RuntimeError("Run the lab as an ordinary user after installing the packages.")
        lines.extend([f'User "#{os.getuid()}"', f'Group "#{os.getgid()}"'])
    lines.append('Include "${LAB_ROOT}/labs/httpd.conf"')
    CONFIG.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # A newly generated session certificate is trusted only by clients that opt in.
    subprocess.run([executable("openssl"), "req", "-new", "-newkey", "rsa:2048",
                    "-x509", "-nodes", "-days", "7", "-config", str(ROOT / "labs/cert.cnf"),
                    "-keyout", str(STATE / "tls.key"), "-out", str(STATE / "tls.crt")],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for user, flags in (("reader", "-ciB"), ("guest", "-iB")):
        subprocess.run([executable("htpasswd"), flags, str(STATE / "users"), user],
                       input=f"lab-{user}\n", text=True, check=True)
    subprocess.run(httpd("-t"), check=True)


def ensure_ports_free(values):
    for port in values.values():
        with socket.socket() as sock:
            if WINDOWS:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError as exc:
                raise RuntimeError(f"Port {port} is unavailable. See README.md to change ports.") from exc


def start():
    values = ports()
    STATE.mkdir(mode=0o700, exist_ok=True)
    with instance_lock():
        STOP.unlink(missing_ok=True)
        ensure_ports_free(values)
        prepare(values)
        children = []
        with (STATE / "console.log").open("ab", buffering=0) as log:
            try:
                commands = [
                    [sys.executable, str(ROOT / "labs/backend.py"), str(values["BACKEND"])],
                    [sys.executable, str(ROOT / "labs/backend.py"), str(values["SECONDARY"])],
                    httpd("-X" if WINDOWS else "-DFOREGROUND"),
                ]
                for cmd in commands:
                    children.append(subprocess.Popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL))
                for _ in range(100):
                    if any(p.poll() is not None for p in children):
                        raise RuntimeError("Startup failed. See .lab/console.log and .lab/error.log.")
                    try:
                        for port in values.values():
                            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                                pass
                        break
                    except OSError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Startup timed out. See .lab/error.log.")
                print(f"Ready  http://127.0.0.1:{values['HTTP']}  https://127.0.0.1:{values['HTTPS']}",
                      flush=True)
                while not STOP.exists():
                    if any(p.poll() is not None for p in children):
                        raise RuntimeError("A lab process exited. See .lab/console.log and .lab/error.log.")
                    time.sleep(0.15)
            finally:
                for child in reversed(children):
                    if child.poll() is None:
                        child.terminate()
                    try:
                        child.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
                STOP.unlink(missing_ok=True)


def stop():
    if not STATE.is_dir():
        return
    try:
        with instance_lock():
            return
    except BlockingIOError:
        STOP.touch()
    for _ in range(120):
        try:
            with instance_lock():
                return
        except BlockingIOError:
            time.sleep(0.1)
    raise RuntimeError("Lab is still stopping. See the first terminal.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start", "stop", "check", "version", "configtest",
                                           "modules", "vhosts", "keepalive", "graceful"))
    command = parser.parse_args().command
    if command == "start":
        start()
    elif command == "stop":
        stop()
    elif command == "version":
        subprocess.run([executable("httpd"), "-v"], check=True)
    elif command in ("check", "keepalive"):
        from labs.checks import backend, balancing, delivery, foundations, operations, routing
        if not __debug__:
            raise RuntimeError("Run Python without -O to enable assertions.")
        base = f"http://127.0.0.1:{ports()['HTTP']}"
        if command == "keepalive":
            operations.keepalive(base)
        else:
            foundations.main()
            print("PASS configuration", flush=True)
            for title, test in (("logs, MPM and keep-alive", operations.check),
                                ("routing and rewrites", routing.check),
                                ("proxy and authentication", backend.check),
                                ("delivery and TLS", delivery.check),
                                ("load balancing", balancing.check)):
                test(base)
                print("PASS", title, flush=True)
    else:
        if not CONFIG.is_file():
            raise RuntimeError("Initialize the lab with python lab.py start first.")
        if command == "graceful" and WINDOWS:
            raise RuntimeError("Use stop and start in the Windows single-process lab.")
        flags = {"configtest": ["-t"], "modules": ["-M"], "vhosts": ["-S"], "graceful": ["-k", "graceful"]}
        subprocess.run(httpd(*flags[command]), check=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", None)
        if isinstance(detail, bytes):
            print(detail.decode(errors="replace"), file=sys.stderr)
        sys.exit(str(error))
