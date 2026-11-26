# Phase 2: Fault injection mechanisms
import ctypes
import gc
import logging
import os
import random
import socket
import threading
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("demo_app.faults")

# Load libc malloc_trim for Linux glibc memory reclamation
try:
    _libc = ctypes.CDLL("libc.so.6")
    _malloc_trim = _libc.malloc_trim
except Exception:
    _malloc_trim = None


class TcpSinkServer:
    """Internal TCP sink server listening on 127.0.0.1:9099.
    
    Accepts incoming sockets and holds them open without reading or closing.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 9099):
        self.host = host
        self.port = port
        self.server_sock: Optional[socket.socket] = None
        self.accepted_sockets: List[socket.socket] = []
        self.lock = threading.Lock()
        self.running = False
        self.thread: Optional[threading.Thread] = None

    def start(self):
        try:
            self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_sock.bind((self.host, self.port))
            self.server_sock.listen(1024)
            self.server_sock.settimeout(0.5)
            self.running = True
            self.thread = threading.Thread(target=self._accept_loop, daemon=True, name="tcp-sink-server")
            self.thread.start()
            logger.info("TCP sink server started on %s:%d", self.host, self.port)
        except Exception as e:
            logger.error("Failed to start TCP sink server: %s", e)

    def _accept_loop(self):
        while self.running:
            try:
                client_sock, _ = self.server_sock.accept()
                with self.lock:
                    self.accepted_sockets.append(client_sock)
            except socket.timeout:
                continue
            except Exception:
                if self.running:
                    time.sleep(0.02)

    def close_accepted(self):
        with self.lock:
            for s in self.accepted_sockets:
                try:
                    s.close()
                except Exception:
                    pass
            self.accepted_sockets.clear()

    def stop(self):
        self.running = False
        if self.server_sock:
            try:
                self.server_sock.close()
            except Exception:
                pass
        self.close_accepted()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)


class FaultManager:
    """Manages the 6 reproducible demo faults with automatic safety timeouts."""

    def __init__(
        self,
        pool: Any,
        log_emitter: Callable[[str, str], None],
        change_emitter: Callable[[str], None],
        max_fault_seconds: int = 300,
    ):
        self.pool = pool
        self.log_emitter = log_emitter
        self.change_emitter = change_emitter
        self.max_fault_seconds = max_fault_seconds

        # Sink server for tcp_leak
        self.sink_server = TcpSinkServer()
        self.sink_server.start()

        # Fault state variables (RLock prevents recursive lock deadlocks)
        self._lock = threading.RLock()
        self._timers: Dict[str, threading.Timer] = {}

        # 1. CPU fault (2 busy-loop threads)
        self.cpu_active = False
        self.cpu_stop_event = threading.Event()
        self.cpu_threads: List[threading.Thread] = []

        # 2. Memory leak fault (5 MB/sec up to 500 MB)
        self.memleak_active = False
        self.memleak_stop_event = threading.Event()
        self.memleak_thread: Optional[threading.Thread] = None
        self.memleak_chunks: List[bytearray] = []

        # 3. Connection pool exhaustion fault
        self.pool_exhaust_active = False
        self.held_connections: List[Any] = []

        # 4. Bad deploy fault
        self.bad_deploy_active = False

        # 5. Slow DB fault
        self.slow_db_active = False

        # 6. TCP leak fault
        self.tcp_leak_active = False
        self.tcp_leak_stop_event = threading.Event()
        self.tcp_leak_thread: Optional[threading.Thread] = None
        self.tcp_client_sockets: List[socket.socket] = []

    def get_fault_list(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": "cpu",
                "active": self.cpu_active,
                "description": "2 busy-loop threads causing high CPU utilization",
            },
            {
                "name": "memleak",
                "active": self.memleak_active,
                "description": "Allocates 5 MB/sec up to 500 MB (100 entries)",
            },
            {
                "name": "pool_exhaust",
                "active": self.pool_exhaust_active,
                "description": "Acquires all DB connections and holds them",
            },
            {
                "name": "bad_deploy",
                "active": self.bad_deploy_active,
                "description": "60% 500 errors on POST /checkout due to NullPointer",
            },
            {
                "name": "slow_db",
                "active": self.slow_db_active,
                "description": "Injects 1.5s pg_sleep into GET /products",
            },
            {
                "name": "tcp_leak",
                "active": self.tcp_leak_active,
                "description": "Opens 300 sockets to sink server (~600 ESTABLISHED total)",
            },
        ]

    def get_active_fault_names(self) -> List[str]:
        with self._lock:
            active = []
            if self.cpu_active:
                active.append("cpu")
            if self.memleak_active:
                active.append("memleak")
            if self.pool_exhaust_active:
                active.append("pool_exhaust")
            if self.bad_deploy_active:
                active.append("bad_deploy")
            if self.slow_db_active:
                active.append("slow_db")
            if self.tcp_leak_active:
                active.append("tcp_leak")
            return active

    def is_active(self, fault_name: str) -> bool:
        if fault_name == "cpu":
            return self.cpu_active
        elif fault_name == "memleak":
            return self.memleak_active
        elif fault_name == "pool_exhaust":
            return self.pool_exhaust_active
        elif fault_name == "bad_deploy":
            return self.bad_deploy_active
        elif fault_name == "slow_db":
            return self.slow_db_active
        elif fault_name == "tcp_leak":
            return self.tcp_leak_active
        return False

    def toggle_fault(self, fault_name: str, action: str, duration: Optional[int] = None) -> List[str]:
        with self._lock:
            # Cancel any existing auto-revert timer
            if fault_name in self._timers:
                self._timers[fault_name].cancel()
                del self._timers[fault_name]

            if action == "on":
                self._start_fault(fault_name)
                # Auto-revert setup
                eff_duration = self.max_fault_seconds
                if duration and 0 < duration < self.max_fault_seconds:
                    eff_duration = duration

                timer = threading.Timer(eff_duration, self._auto_revert, args=[fault_name])
                timer.daemon = True
                self._timers[fault_name] = timer
                timer.start()
            elif action == "off":
                self._stop_fault(fault_name)
            else:
                raise ValueError(f"Invalid action: {action}. Must be 'on' or 'off'")

            return self.get_active_fault_names()

    def _auto_revert(self, fault_name: str):
        logger.info("Auto-reverting fault %s after timeout", fault_name)
        with self._lock:
            if fault_name in self._timers:
                del self._timers[fault_name]
            self._stop_fault(fault_name)

    # --------------------------------------------------------------------------
    # Individual Fault Handlers
    # --------------------------------------------------------------------------

    def _start_fault(self, fault_name: str):
        if fault_name == "cpu":
            if self.cpu_active:
                return
            self.cpu_active = True
            self.cpu_stop_event.clear()
            self.cpu_threads.clear()

            def _busy_loop():
                # 2 busy-loop threads running pure compute loops
                while not self.cpu_stop_event.is_set():
                    pass

            for _ in range(2):
                t = threading.Thread(target=_busy_loop, daemon=True, name="cpu-fault-worker")
                self.cpu_threads.append(t)
                t.start()

            self.log_emitter("WARNING", "worker threads busy-looping")
            self.change_emitter("cpu saturation fault enabled")

        elif fault_name == "memleak":
            if self.memleak_active:
                return
            self.memleak_active = True
            self.memleak_stop_event.clear()

            def _memleak_loop():
                while not self.memleak_stop_event.is_set():
                    if len(self.memleak_chunks) < 100:  # 100 entries * 5 MB = 500 MB hard cap
                        self.memleak_chunks.append(bytearray(5 * 1024 * 1024))
                        self.log_emitter("WARNING", f"cache size growing entries={len(self.memleak_chunks)}")
                    self.memleak_stop_event.wait(1.0)

            self.memleak_thread = threading.Thread(target=_memleak_loop, daemon=True, name="memleak-worker")
            self.memleak_thread.start()
            self.change_emitter("memory leak fault enabled")

        elif fault_name == "pool_exhaust":
            if self.pool_exhaust_active:
                return
            self.pool_exhaust_active = True
            if self.pool:
                target_count = getattr(self.pool, "max_size", 5)
                for _ in range(target_count * 2):
                    if len(self.held_connections) >= target_count:
                        break
                    try:
                        conn = self.pool.getconn(timeout=1.0)
                        self.held_connections.append(conn)
                    except Exception:
                        time.sleep(0.05)

            self.log_emitter("WARNING", f"long-running report job holding connections count={len(self.held_connections)}")
            self.change_emitter("connection leak introduced in report job")

        elif fault_name == "bad_deploy":
            if self.bad_deploy_active:
                return
            self.bad_deploy_active = True
            self.log_emitter("INFO", "deploy event version=v1.4.2")
            self.change_emitter("deploy v1.4.2 released (checkout refactor)")

        elif fault_name == "slow_db":
            if self.slow_db_active:
                return
            self.slow_db_active = True
            self.change_emitter("DB maintenance: vacuum full started")
            self.log_emitter("INFO", "DB maintenance started: vacuum full")

        elif fault_name == "tcp_leak":
            if self.tcp_leak_active:
                return
            self.tcp_leak_active = True
            self.tcp_leak_stop_event.clear()
            self.tcp_client_sockets.clear()

            def _tcp_leak_loop():
                # Open 300 client sockets to sink server, one every ~20ms
                for _ in range(300):
                    if self.tcp_leak_stop_event.is_set():
                        break
                    try:
                        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                        s.connect(("127.0.0.1", 9099))
                        self.tcp_client_sockets.append(s)
                    except Exception as err:
                        logger.debug("TCP client connect error: %s", err)
                    time.sleep(0.02)

                # Periodically log warning template while active
                while not self.tcp_leak_stop_event.is_set():
                    self.log_emitter("INFO", f"upstream connection opened count={len(self.tcp_client_sockets)}")
                    self.log_emitter("WARNING", "upstream timeout host=sink")
                    self.tcp_leak_stop_event.wait(1.0)

            self.tcp_leak_thread = threading.Thread(target=_tcp_leak_loop, daemon=True, name="tcp-leak-worker")
            self.tcp_leak_thread.start()
            self.change_emitter("upstream network integration enabled (sink)")

        else:
            raise ValueError(f"Unknown fault: {fault_name}")

    def _stop_fault(self, fault_name: str):
        if fault_name == "cpu":
            if not self.cpu_active:
                return
            self.cpu_active = False
            self.cpu_stop_event.set()
            for t in self.cpu_threads:
                if t.is_alive():
                    t.join(timeout=1.0)
            self.cpu_threads.clear()
            self.log_emitter("INFO", "worker threads stopped")
            self.change_emitter("cpu saturation fault disabled")

        elif fault_name == "memleak":
            if not self.memleak_active:
                return
            self.memleak_active = False
            self.memleak_stop_event.set()
            if self.memleak_thread and self.memleak_thread.is_alive():
                self.memleak_thread.join(timeout=1.0)
            self.memleak_chunks.clear()
            gc.collect()
            if _malloc_trim:
                try:
                    _malloc_trim(0)
                except Exception:
                    pass
            self.log_emitter("INFO", "cache cleared entries=0")
            self.change_emitter("memory leak fault disabled")

        elif fault_name == "pool_exhaust":
            if not self.pool_exhaust_active:
                return
            self.pool_exhaust_active = False
            if self.pool:
                for conn in self.held_connections:
                    try:
                        self.pool.putconn(conn)
                    except Exception:
                        pass
            self.held_connections.clear()
            self.log_emitter("INFO", "report job finished holding connections count=0")
            self.change_emitter("connection leak fixed in report job")

        elif fault_name == "bad_deploy":
            if not self.bad_deploy_active:
                return
            self.bad_deploy_active = False
            self.log_emitter("INFO", "deploy event version=v1.4.1 (rollback)")
            self.change_emitter("rollback to v1.4.1")

        elif fault_name == "slow_db":
            if not self.slow_db_active:
                return
            self.slow_db_active = False
            self.log_emitter("INFO", "DB maintenance completed")
            self.change_emitter("DB maintenance: vacuum full completed")

        elif fault_name == "tcp_leak":
            if not self.tcp_leak_active:
                return
            self.tcp_leak_active = False
            self.tcp_leak_stop_event.set()
            if self.tcp_leak_thread and self.tcp_leak_thread.is_alive():
                self.tcp_leak_thread.join(timeout=1.0)
            for s in self.tcp_client_sockets:
                try:
                    s.close()
                except Exception:
                    pass
            self.tcp_client_sockets.clear()
            self.sink_server.close_accepted()
            self.log_emitter("INFO", "upstream connection closed count=0")
            self.change_emitter("upstream network integration disabled")

    def stop_all(self):
        for name in ["cpu", "memleak", "pool_exhaust", "bad_deploy", "slow_db", "tcp_leak"]:
            try:
                self._stop_fault(name)
            except Exception:
                pass
        self.sink_server.stop()
