/* ── 오디오 및 상태 추적 변수 ── */
let isAudioUnlocked = false;
const serverStatusCache = {}; // 서버들의 이전 상태를 기억하는 객체

// 브라우저 자동재생 차단(Autoplay Policy) 해제를 위한 이벤트
// 대시보드 화면을 아무 곳이나 한 번 클릭하면 오디오 권한이 풀림
document.addEventListener('click', () => {
    if (!isAudioUnlocked) {
        // 권한을 얻기 위해 소리 없는 더미 음성 1회 재생
        const unlockUtterance = new SpeechSynthesisUtterance('');
        window.speechSynthesis.speak(unlockUtterance);
        isAudioUnlocked = true;
        console.log("🔊 오디오 알림이 활성화되었습니다.");
    }
}, { once: true });


/* ── 비프음 & TTS 음성 재생 함수 ── */
function playAlert(serverName) {
    if (!isAudioUnlocked) {
        console.warn("오디오 권한이 없습니다. 화면을 한 번 클릭해 주세요.");
        return;
    }

    // 1. 비프음 재생 (0.3초간 삐- 소리)
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    const audioCtx = new AudioContext();
    const oscillator = audioCtx.createOscillator();
    const gainNode = audioCtx.createGain();

    oscillator.type = 'sine';
    oscillator.frequency.setValueAtTime(880, audioCtx.currentTime); // 880Hz (높은 라 음)
    gainNode.gain.setValueAtTime(0.1, audioCtx.currentTime); // 볼륨 10%

    oscillator.connect(gainNode);
    gainNode.connect(audioCtx.destination);

    oscillator.start();
    oscillator.stop(audioCtx.currentTime + 0.3);

    // 2. 비프음 종료 후 TTS 음성 안내
    setTimeout(() => {
        if ('speechSynthesis' in window) {
            const text = `경고. ${serverName} 서버에 문제가 발생했습니다.`;
            const utterance = new SpeechSynthesisUtterance(text);
            utterance.lang = 'ko-KR'; // 한국어
            utterance.rate = 1.1;     // 약간 빠르게
            
            window.speechSynthesis.speak(utterance);
        }
    }, 400); // 비프음 끝나고 0.1초 뒤에 말 시작
}


/* ── 유틸리티 ── */
function formatNum(value) {
    if (value === undefined || value === null) return '0';
    return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

function getTempClass(temp) {
    if (temp <= 40) return 'temp-cool';
    if (temp <= 75) return 'temp-warm';
    return 'temp-hot';
}

function getDiskBarColor(percent) {
    if (percent > 90) return 'var(--offline-color)'; 
    if (percent > 70) return 'var(--disk-warning)'; 
    // 원래의 --online-color 대신 새로 만든 부드러운 --disk-safe 적용
    return 'var(--disk-safe)';
}

/* ── 섹션별 HTML 빌더 ── */

function buildDiskHtml(diskInfo) {
    if (!diskInfo || diskInfo.length === 0) {
        return '<div style="color: #666; font-size: 0.9em;">No Disk Info</div>';
    }

    return diskInfo.map(disk => {
        const barColor = getDiskBarColor(parseInt(disk.percent));
        const formattedUsed = formatNum(disk.used);
        const formattedTotal = formatNum(disk.total);
        
        return `
            <div class="disk-item">
                <div class="disk-header">
                    <span class="disk-mount"><i class="fas fa-hdd" style="margin-right:8px; color:#aaa;"></i>${disk.mount}</span>
                    <span class="disk-usage-text">${formattedUsed} / ${formattedTotal} (${disk.percent}%)</span>
                </div>
                <div class="disk-bar-bg">
                    <div class="disk-bar-fill" style="width: ${disk.percent}%; background-color: ${barColor};"></div>
                </div>
            </div>`;
    }).join('');
}

function buildGpuHtml(server) {
    if (server.status !== 'Online') {
        return '<p style="color: #aaa; grid-column: span 2;">Checking...</p>';
    }
    if (server.gpu.length === 0) {
        return '<p style="color: #aaa; grid-column: span 2;">No NVIDIA GPU</p>';
    }

    return server.gpu.map(gpu => {
        const gpuTempClass = getTempClass(gpu.temp);
        return `
            <div class="gpu-card">
                <div class="gpu-header">
                    <span>GPU ${gpu.index}</span>
                    <span class="${gpuTempClass}">${gpu.temp}°C</span>
                </div>
                <div class="stat-label">MEM: ${gpu.mem_util}%</div>
                <div class="progress-bar"><div class="progress-bar-inner gpu-vram-bar" style="width: ${gpu.mem_util}%;">&nbsp;${formatNum(gpu.mem_used)} MB</div></div>
                <div class="stat-label" style="margin-top: 5px;">GPU: ${gpu.util}%</div>
                <div class="progress-bar"><div class="progress-bar-inner gpu-stat-bar" style="width: ${gpu.util}%;">&nbsp;${gpu.util}%</div></div>
            </div>`;
    }).join('');
}

function buildServerCard(server) {
    const card = document.createElement('div');
    card.className = 'server-card';

    let statusClass = 'status-offline';
    let statusIcon = '<i class="fas fa-exclamation-triangle"></i>';

    if (server.status === 'Online') {
        statusClass = 'status-online';
        statusIcon = '<i class="fas fa-check-circle" style="color: var(--online-color);"></i>';
    } else {
        card.classList.add('warning');
        if (server.status.startsWith('Error')) statusClass = 'status-error';
    }

    const cpuUsage = server.cpu_usage || 0;
    const ramUsage = server.ram_usage || 0;
    const ramUsed = formatNum(server.ram_used);
    const ramTotal = formatNum(server.ram_total);
    const cpuTemp = server.cpu_temp || 0;
    const cpuTempClass = getTempClass(cpuTemp);
    const netRx = (server.net_rx || 0).toFixed(2);
    const netTx = (server.net_tx || 0).toFixed(2);

    const topCpu = server.status === 'Online' ? (server.top_cpu_process || '-') : '-';
    const topMem = server.status === 'Online' ? (server.top_mem_process || '-') : '-';
    const topCpuFull = server.top_cpu_full || topCpu;
    const topMemFull = server.top_mem_full || topMem;

    card.innerHTML = `
        <div class="server-header">
            <span class="server-name">${statusIcon}${server.name}</span>
            <span class="status-badge ${statusClass}">${server.status}</span>
        </div>

        <div class="content-grid">
            <div class="system-panel">
                <div class="system-stat">
                    <h3><i class="fas fa-microchip"></i>CPU & RAM</h3>
                    <div class="stat-label">CPU Load</div>
                    <div class="progress-bar"><div class="progress-bar-inner cpu-bar" style="width: ${cpuUsage}%;">&nbsp;${cpuUsage}%</div></div>
                    <div class="stat-label" style="margin-top: 5px;">RAM (${ramUsed} / ${ramTotal} MB)</div>
                    <div class="progress-bar"><div class="progress-bar-inner ram-bar" style="width: ${ramUsage}%;">&nbsp;${ramUsage}%</div></div>
                    <div class="stat-label" style="margin-top: 5px;">Temp</div>
                    <div class="cpu-temp-value ${cpuTempClass}">${cpuTemp}°C</div>
                </div>
                <div class="system-stat">
                    <h3><i class="fas fa-network-wired"></i>Network</h3>
                    <div class="network-stat">
                        <span class="rx">▼ ${netRx} MB/s</span>
                        <span class="tx">▲ ${netTx} MB/s</span>
                    </div>
                </div>
            </div>
            <div class="gpu-grid">
                ${buildGpuHtml(server)}
            </div>
        </div>

        <div class="details-divider"></div>

        <div class="details-grid">
            <div class="detail-column">
                <h4>Top Process</h4>
                <div class="proc-item">
                    <div class="proc-header">
                        <span class="proc-label">CPU</span>
                    </div>
                    <div class="proc-name" title="${topCpuFull}">${topCpu}</div>
                </div>
                <div class="proc-item">
                    <div class="proc-header">
                        <span class="proc-label">RAM</span>
                    </div>
                    <div class="proc-name" title="${topMemFull}">${topMem}</div>
                </div>
            </div>
            <div class="detail-column">
                <h4>Storage</h4>
                <div class="disk-list">
                    ${buildDiskHtml(server.disk_info)}
                </div>
            </div>
        </div>
    `;

    return card;
}

/* ── WebSocket 초기화 ── */

let socket;
let reconnectInterval = 3000;

function initDashboard() {
    const dashboard = document.getElementById('dashboard');
    const socketUrl = "ws://" + (window.location.host || "localhost") + "/ws";
    
    socket = new WebSocket(socketUrl);

    socket.onopen = () => {
        console.log("✅ WebSocket 연결 성공");
        dashboard.style.opacity = "1";
    };

    socket.onmessage = (event) => {
        try {
            const servers = JSON.parse(event.data);
            
            if (!Array.isArray(servers)) return;

            dashboard.innerHTML = '';
            
            const fragment = document.createDocumentFragment(); 
            servers.forEach(server => {
                
                // 💡 추가된 로직: 상태 변화 감지 및 알림 발생
                const prevStatus = serverStatusCache[server.name];
                
                // 이전 상태가 Online(혹은 최초 수집)이었는데, 현재 Online이 아니게 된 경우 딱 한 번만 울림
                if (server.status !== 'Online') {
                    if (prevStatus === 'Online' || prevStatus === undefined) {
                        playAlert(server.name);
                    }
                }
                
                // 다음 비교를 위해 현재 상태를 캐시에 저장
                serverStatusCache[server.name] = server.status;

                fragment.appendChild(buildServerCard(server));
            });
            dashboard.appendChild(fragment);

        } catch (error) {
            console.error("❌ 데이터 파싱 에러:", error);
        }
    };

    socket.onclose = (e) => {
        console.log(`ℹ️ 연결이 끊겼습니다. ${reconnectInterval/1000}초 후 재연결을 시도합니다.`);
        dashboard.style.opacity = "0.5"; 
        setTimeout(initDashboard, reconnectInterval);
    };

    socket.onerror = (err) => {
        console.error("⚠️ 소켓 에러 발생:", err);
        socket.close(); 
    };
}

document.addEventListener("DOMContentLoaded", initDashboard);