import re
import threading
import traceback

import paramiko

from app.utils import clean_command, truncate_string

class SSHConnectionPool:
    """서버별 SSH 연결을 유지하고, 끊어졌을 때만 재연결하는 커넥션 풀"""

    def __init__(self):
        self._clients: dict[str, paramiko.SSHClient] = {}
        self._lock = threading.Lock()

    def _is_alive(self, client: paramiko.SSHClient) -> bool:
        transport = client.get_transport()
        if transport is None or not transport.is_active():
            return False
        
        # 💡 핵심 수정 1: 실제로 빈 패킷(ignore)을 보내서 통신이 되는지 확실하게 검사
        try:
            transport.send_ignore()
            return True
        except Exception:
            return False

    def get(self, server_info: dict) -> paramiko.SSHClient:
        key = f"{server_info['host']}:{server_info['port']}"

        with self._lock:
            client = self._clients.get(key)
            if client and self._is_alive(client):
                return client

            # 기존 연결이 죽었으면 정리
            if client:
                try:
                    client.close()
                except Exception:
                    pass

            # 새 연결 생성
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            # 💡 핵심 수정 2: Timeout을 5초 -> 10초로 늘려 간헐적 TimeoutError 방지
            client.connect(
                hostname=server_info["host"],
                port=server_info["port"],
                username=server_info["username"],
                password=server_info["password"],
                timeout=10, 
            )
            
            # 💡 핵심 수정 3: 대상 서버가 유휴 상태로 인식해 끊지 않도록 Keepalive 패킷 전송 (15초 간격)
            client.get_transport().set_keepalive(15)

            self._clients[key] = client
            return client

    def remove(self, server_info: dict):
        key = f"{server_info['host']}:{server_info['port']}"
        with self._lock:
            client = self._clients.pop(key, None)
            if client:
                try:
                    client.close()
                except Exception:
                    pass

                
_pool = SSHConnectionPool()


def _default_status(server_info: dict) -> dict:
    """서버 상태 딕셔너리의 기본값을 생성"""
    return {
        "name": server_info["name"],
        "host": server_info["host"],
        "status": "Offline",
        "gpu": [],
        "cpu_usage": 0,
        "cpu_temp": 0,
        "ram_usage": 0,
        "ram_total": 0,
        "ram_used": 0,
        "net_rx": 0,
        "net_tx": 0,
        "top_cpu_process": "-",
        "top_mem_process": "-",
        "top_cpu_full": "-",
        "top_mem_full": "-",
        "disk_info": [],
    }


def _collect_gpu(client: paramiko.SSHClient) -> list[dict]:
    """GPU 정보 수집 (nvidia-smi)"""
    cmd = (
        "nvidia-smi --query-gpu=index,name,memory.total,memory.used,"
        "utilization.gpu,temperature.gpu --format=csv,noheader,nounits"
    )
    _, stdout, _ = client.exec_command(cmd)
    output = stdout.read().decode("utf-8").strip()

    gpus = []
    for line in output.split("\n"):
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        try:
            mem_total = int(parts[2])
            mem_used = int(parts[3])
            mem_util = round((mem_used / mem_total) * 100, 1) if mem_total > 0 else 0
            gpus.append({
                "index": int(parts[0]),
                "name": parts[1],
                "mem_total": mem_total,
                "mem_used": mem_used,
                "mem_util": mem_util,
                "util": int(parts[4]),
                "temp": int(parts[5]),
            })
        except (IndexError, ValueError):
            pass
    return gpus


def _collect_cpu_usage(client: paramiko.SSHClient) -> float:
    """CPU 사용률 수집"""
    cmd = "top -bn1 | grep 'Cpu(s)' | sed 's/.*, *\\([0-9.]*\\)%* id.*/\\1/' | awk '{print 100 - $1}'"
    _, stdout, _ = client.exec_command(cmd)
    output = stdout.read().decode("utf-8").strip()
    return round(float(output), 2) if output else 0


def _collect_ram(client: paramiko.SSHClient) -> dict:
    """RAM 사용 정보 수집"""
    cmd = "free -m | awk 'NR==2{printf \"%s %s\", $2, $3}'"
    _, stdout, _ = client.exec_command(cmd)
    output = stdout.read().decode("utf-8").strip()

    result = {"ram_total": 0, "ram_used": 0, "ram_usage": 0}
    if " " in output:
        ram_total, ram_used = output.split()
        result["ram_total"] = int(ram_total)
        result["ram_used"] = int(ram_used)
        if result["ram_total"] > 0:
            result["ram_usage"] = round((result["ram_used"] / result["ram_total"]) * 100, 2)
    return result


def _collect_cpu_temp(client: paramiko.SSHClient) -> float:
    """CPU 온도 수집 (lm-sensors)"""
    cmd = "sensors | grep 'Core'"
    _, stdout, _ = client.exec_command(cmd)
    output = stdout.read().decode("utf-8").strip()
    core_temps = [float(t) for t in re.findall(r"Core\s*\d+:\s*\+(\d+\.\d+)", output)]
    return round(sum(core_temps) / len(core_temps), 1) if core_temps else 0


def _collect_network(client: paramiko.SSHClient) -> dict:
    """네트워크 속도 수집 (1초 간격 측정)"""
    # awk 명령어 끝에 /proc/net/dev 를 추가해서 뭘 읽을지 명시해 줍니다.
    cmd = (
        "awk 'NR>2 && !/lo:/ {rx+=$2; tx+=$10} END {print rx+0, tx+0}' /proc/net/dev; "
        "sleep 1; "
        "awk 'NR>2 && !/lo:/ {rx+=$2; tx+=$10} END {print rx+0, tx+0}' /proc/net/dev"
    )
    
    # stderr(에러 출력)도 같이 받아서 에러가 났을 때 확인하면 좋습니다.
    _, stdout, stderr = client.exec_command(cmd)
    
    output = stdout.read().decode("utf-8").strip().split()
    error_output = stderr.read().decode("utf-8").strip()
    
    if error_output:
        print(f"네트워크 수집 에러 발생: {error_output}")
    else:
        pass
        # print(f"정상 출력: {output}")
        
    result = {"net_rx": 0, "net_tx": 0}
    
    if len(output) == 4:
        rx1, tx1, rx2, tx2 = map(int, map(float, output))
        result["net_rx"] = round((rx2 - rx1) / (1024 * 1024), 2)
        result["net_tx"] = round((tx2 - tx1) / (1024 * 1024), 2)
        
    return result


def _collect_top_processes(client: paramiko.SSHClient) -> dict:
    """CPU/RAM 상위 프로세스 수집"""
    cmd = (
        "ps -Ao user,pcpu,args --width 500 --sort=-pcpu | head -n 2 | tail -n 1; "
        "ps -Ao user,pmem,args --width 500 --sort=-pmem | head -n 2 | tail -n 1"
    )
    _, stdout, _ = client.exec_command(cmd)
    output = stdout.read().decode("utf-8").strip().split("\n")

    result = {
        "top_cpu_process": "-",
        "top_mem_process": "-",
        "top_cpu_full": "-",
        "top_mem_full": "-",
    }

    if len(output) < 2:
        return result

    # CPU Top
    cpu_parts = output[0].strip().split(maxsplit=2)
    if len(cpu_parts) == 3:
        user, _usage, cmd_str = cpu_parts
        full_str = f"({user}) {clean_command(cmd_str)}"
        result["top_cpu_full"] = full_str
        result["top_cpu_process"] = truncate_string(full_str, 40)
    else:
        result["top_cpu_process"] = output[0][:30]

    # RAM Top
    mem_parts = output[1].strip().split(maxsplit=2)
    if len(mem_parts) == 3:
        user, _usage, cmd_str = mem_parts
        full_str = f"({user}) {clean_command(cmd_str)}"
        result["top_mem_full"] = full_str
        result["top_mem_process"] = truncate_string(full_str, 40)
    else:
        result["top_mem_process"] = output[1][:30]

    return result


def _collect_disk(client: paramiko.SSHClient) -> list[dict]:
    """디스크 사용 정보 수집"""
    cmd = "df -h | grep -E '^/dev/(nvme|sd)' | grep -v '/boot/efi' | awk '{print $3, $2, $5, $6}'"
    _, stdout, _ = client.exec_command(cmd)
    output = stdout.read().decode("utf-8").strip()

    disks = []
    for line in output.split("\n"):
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 4:
            disks.append({
                "used": parts[0],
                "total": parts[1],
                "percent": parts[2].replace("%", ""),
                "mount": parts[3],
            })
    return disks


def get_server_status(server_info: dict) -> dict:
    """서버에 SSH 연결 풀을 통해 접속하여 전체 상태를 수집하고 반환"""
    status = _default_status(server_info)

    try:
        client = _pool.get(server_info)
        status["status"] = "Online"

        status["gpu"] = _collect_gpu(client)
        status["cpu_usage"] = _collect_cpu_usage(client)
        status.update(_collect_ram(client))
        status["cpu_temp"] = _collect_cpu_temp(client)
        status.update(_collect_network(client))
        status.update(_collect_top_processes(client))
        status["disk_info"] = _collect_disk(client)

    except Exception as e:
        status["status"] = f"Error: {type(e).__name__}"
        traceback.print_exc()
        _pool.remove(server_info)

    return status
