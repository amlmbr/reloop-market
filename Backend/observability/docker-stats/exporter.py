#!/usr/bin/env python3
"""Exportateur Prometheus des RESSOURCES CONSOMMÉES par chaque conteneur (processeur, mémoire, réseau, disque) et par la machine virtuelle Docker.

Pourquoi ce composant : cAdvisor ne reconnaît pas les conteneurs de Docker Desktop (stockage containerd : « failed to identify the read-write layer ID »), il ne
renvoie que la machine entière sans nom de conteneur. Cet exportateur lit donc les compteurs de Docker lui-même, par un mandataire en LECTURE SEULE
(`docker-socket-proxy` : seuls `GET /containers` et `GET /info` sont autorisés ; jamais de démarrage, d'arrêt ni de création).

Métriques (étiquettes `container` = nom Compose, `service` = service Compose) :
  reloop_container_cpu_percent, reloop_container_memory_bytes, reloop_container_memory_limit_bytes, reloop_container_memory_percent,
  reloop_container_network_receive_bytes, reloop_container_network_transmit_bytes, reloop_container_block_read_bytes, reloop_container_block_write_bytes,
  reloop_container_pids, reloop_container_restarts, reloop_container_running ; reloop_docker_memory_total_bytes, reloop_docker_cpus, reloop_docker_containers_running.
Un conteneur arrêté vaut `reloop_container_running 0` : l'absence de mesure n'est jamais présentée comme zéro de consommation.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DOCKER = os.environ.get("DOCKER_API", "http://docker-proxy:2375")
PORT = int(os.environ.get("PORT", "9323"))
REFRESH_SECONDS = float(os.environ.get("REFRESH_SECONDS", "10"))
PROJECT = os.environ.get("COMPOSE_PROJECT", "reloop-market")

_lock = threading.Lock()
_text = "# en attente de la première mesure\n"


def get(path: str, timeout: float = 20.0):
    with urllib.request.urlopen(DOCKER + path, timeout=timeout) as response:
        return json.load(response)


def esc(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def cpu_percent(stats: dict) -> float:
    cpu, pre = stats.get("cpu_stats", {}), stats.get("precpu_stats", {})
    used = cpu.get("cpu_usage", {}).get("total_usage", 0) - pre.get("cpu_usage", {}).get("total_usage", 0)
    system = cpu.get("system_cpu_usage", 0) - pre.get("system_cpu_usage", 0)
    cpus = cpu.get("online_cpus") or len(cpu.get("cpu_usage", {}).get("percpu_usage") or []) or 1
    return round(used / system * cpus * 100.0, 3) if used >= 0 and system > 0 else 0.0


def memory_bytes(stats: dict) -> int:
    memory = stats.get("memory_stats", {})
    detail = memory.get("stats", {})
    cache = detail.get("inactive_file", detail.get("cache", 0))     # même définition que « docker stats » : utilisation moins le cache récupérable
    return max(int(memory.get("usage", 0)) - int(cache), 0)


def block_bytes(stats: dict, op: str) -> int:
    rows = (stats.get("blkio_stats", {}) or {}).get("io_service_bytes_recursive") or []
    return sum(int(r.get("value", 0)) for r in rows if str(r.get("op", "")).lower() == op)


def one(container: dict) -> list[str]:
    name = (container.get("Names") or ["/?"])[0].lstrip("/")
    labels = container.get("Labels") or {}
    service = labels.get("com.docker.compose.service", name)
    tag = f'container="{esc(name)}",service="{esc(service)}"'
    running = container.get("State") == "running"
    out = [f"reloop_container_running{{{tag}}} {1 if running else 0}"]
    if not running:
        return out
    try:
        stats = get(f"/containers/{container['Id']}/stats?stream=false&one-shot=false", timeout=30)
        detail = get(f"/containers/{container['Id']}/json", timeout=20)
    except Exception:  # noqa: BLE001 : un conteneur qui disparaît pendant la mesure ne doit pas arrêter les autres
        return out
    used, limit = memory_bytes(stats), int(stats.get("memory_stats", {}).get("limit", 0))
    net = stats.get("networks") or {}
    out += [
        f"reloop_container_cpu_percent{{{tag}}} {cpu_percent(stats)}",
        f"reloop_container_memory_bytes{{{tag}}} {used}",
        f"reloop_container_memory_limit_bytes{{{tag}}} {limit}",
        f"reloop_container_memory_percent{{{tag}}} {round(used / limit * 100.0, 3) if limit else 0}",
        f"reloop_container_network_receive_bytes{{{tag}}} {sum(int(n.get('rx_bytes', 0)) for n in net.values())}",
        f"reloop_container_network_transmit_bytes{{{tag}}} {sum(int(n.get('tx_bytes', 0)) for n in net.values())}",
        f"reloop_container_block_read_bytes{{{tag}}} {block_bytes(stats, 'read')}",
        f"reloop_container_block_write_bytes{{{tag}}} {block_bytes(stats, 'write')}",
        f"reloop_container_pids{{{tag}}} {int(stats.get('pids_stats', {}).get('current', 0))}",
        f"reloop_container_restarts{{{tag}}} {int(detail.get('RestartCount', 0))}",
    ]
    return out


def refresh() -> None:
    global _text
    while True:
        started = time.monotonic()
        try:
            containers = [c for c in get("/containers/json?all=1") if (c.get("Labels") or {}).get("com.docker.compose.project") == PROJECT]
            with ThreadPoolExecutor(max_workers=16) as pool:
                lines = [line for part in pool.map(one, containers) for line in part]
            info = get("/info")
            lines += [f"reloop_docker_memory_total_bytes {int(info.get('MemTotal', 0))}", f"reloop_docker_cpus {int(info.get('NCPU', 0))}",
                      f"reloop_docker_containers_running {sum(1 for c in containers if c.get('State') == 'running')}",
                      f"reloop_docker_exporter_duration_seconds {round(time.monotonic() - started, 3)}",
                      f"reloop_docker_exporter_last_success_timestamp_seconds {int(time.time())}"]
            body = "\n".join(lines) + "\n"
        except Exception as error:  # noqa: BLE001 : Docker injoignable = métriques absentes, jamais des zéros
            body = f"# mesure impossible : {type(error).__name__}\nreloop_docker_exporter_up 0\n"
        with _lock:
            _text = body
        time.sleep(max(REFRESH_SECONDS - (time.monotonic() - started), 1.0))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path.split("?")[0] not in ("/metrics", "/"):
            self.send_error(404)
            return
        with _lock:
            data = _text.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):  # silencieux : Prometheus interroge toutes les 10 s
        pass


if __name__ == "__main__":
    threading.Thread(target=refresh, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
