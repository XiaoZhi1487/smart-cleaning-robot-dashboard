<template>
  <div class="camera-container">
    <!-- 页面标题 -->
    <div class="screen-title"><svg class="icon-svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg> {{ $t('camera.pageTitle') }}</div>

    <!-- 主内容区 - 使用 flex 布局 -->
    <div class="content-area">
      <!-- 左侧区域：工业相机视频显示 -->
      <div class="left-section">
        <!-- 工业相机视频流 -->
        <div class="card main-image-card">
          <div class="card-header">
            <span class="card-title"><svg class="icon-svg" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg> {{ $t('camera.cameraView') }}</span>
            <span class="camera-status" :class="{ active: cameraConnected }">
              {{ cameraStatus }}
            </span>
          </div>
          <div class="card-body image-body">
            <!-- 视图切换：彩色 / YOLO识别 / 深度图 / 红外图（全部走 HTTP 直连，不占 rosbridge） -->
            <div class="view-toggle">
              <button v-for="m in viewModes" :key="m.key" class="mini-btn" :class="{ active: viewMode === m.key }" @click="setView(m.key)">{{ m.label }}</button>
            </div>
            <div class="image-wrapper">
              <img 
              v-show="cameraConnected"
              :key="viewMode"
              :src="displayUrl" 
              alt="camera stream"
              class="camera-stream"
              @load="onCameraLoad"
              @error="onCameraError"
              >
              <div v-if="!cameraConnected && cameraRetryCount === 0 " class="no-image">
                <div class="placeholder-icon"><svg class="icon-svg" viewBox="0 0 24 24" width="34" height="34" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg></div>
                <div>{{ $t('camera.waiting') }}</div>
              </div>
              <div v-else-if="!cameraConnected && cameraRetryCount > 0 " class="no-image">
                <div class="placeholder-icon"><svg class="icon-svg spin" viewBox="0 0 24 24" width="34" height="34" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-6.22-8.56"/></svg></div>
                <div >{{ $t('camera.loadRetry', { count: cameraRetryCount, max: maxRetries }) }}</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 右侧区域：工业相机信息 -->
      <div class="right-section">
        <!-- 工业相机信息 -->
        <div class="card stats-card">
          <div class="card-header">
            <span class="card-title"><svg class="icon-svg" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m22 8-6 4 6 4V8z"/><rect x="2" y="6" width="14" height="12" rx="2" ry="2"/></svg> {{ $t('camera.cameraInfo') }}</span>
          </div>
          <div class="card-body">
            <div class="stats-grid">
              <div class="stat-item">
                <div class="stat-label">{{ $t('camera.videoSource') }}</div>
                <div class="stat-value">Orbbec Gemini 336（G40155-180）</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">{{ $t('camera.resolution') }}</div>
                <div class="stat-value">{{ resolution }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">{{ $t('camera.format') }}</div>
                <div class="stat-value">MJPEG</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">{{ $t('camera.deviceStatusLabel') }}</div>
                <div class="stat-value" :class="devOnline ? 'normal' : 'error'">{{ devOnline ? $t('camera.deviceOnline') : $t('camera.deviceOffline') }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">{{ $t('camera.delay') }}</div>
                <div class="stat-value">{{ devDelay }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">{{ $t('camera.connType') }}</div>
                <div class="stat-value">{{ devConnType }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">{{ $t('camera.cpuTemp') }}</div>
                <div class="stat-value">{{ devTempCpu }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">{{ $t('camera.rgbTemp') }}</div>
                <div class="stat-value">{{ devTempRgb }}</div>
              </div>
            </div>
          </div>
        </div>

        <!-- 相机实时运行状态（基于真实 ROS 相机话题数据） -->
        <div class="card clean-card">
          <div class="card-body clean-body">
            <div class="clean-value" :class="{ 'not-qualified': !cameraConnected }">
              {{ fpsDisplay }}
            </div>
            <div class="clean-status" :class="{ 'not-qualified': !cameraConnected }">
              {{ cameraConnected ? $t('camera.liveFps') : $t('camera.noFrame') }}
            </div>
          </div>
        </div>

        <!-- 视觉识别统计（YOLO 检测结果） -->
        <div class="card detect-card">
          <div class="card-header">
            <span class="card-title"><svg class="icon-svg" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/><path d="M8 11h6"/><path d="M11 8v6"/></svg> {{ $t('camera.detectionTitle') }}</span>
          </div>
          <div class="card-body detect-body">
            <div v-if="detectionsReady" class="detect-content">
              <div class="stat-item detect-total">
                <div class="stat-label">{{ $t('camera.detectionTotal') }}</div>
                <div class="stat-value" :class="{ warn: detectionsTotal > 0 }">{{ detectionsTotal }}</div>
              </div>
              <div v-if="detectionsItems.length === 0" class="detect-none">{{ $t('camera.detectionNone') }}</div>
              <div v-else class="detect-list">
                <div v-for="item in detectionsItems" :key="item.name" class="detect-row">
                  <span class="detect-name">{{ item.name }}</span>
                  <span class="detect-count">×{{ item.count }}</span>
                  <span class="detect-conf">{{ Math.round(item.max_conf * 100) }}%</span>
                </div>
              </div>
            </div>
            <div v-else class="empty-log">{{ $t('camera.detectionWait') }}</div>
          </div>
        </div>

      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed, watch, nextTick } from 'vue'
import { useI18n } from 'vue-i18n'
import { rosState, subscribeTopic, connectRos } from '@/store/rosState'

const { t } = useI18n()

// ===== 工业相机（视频直连 HTTP 流，由状态栏 CAM 地址指定）=====
const cameraConnected = ref(false)
const cameraError = ref('')
const cameraUrl = ref(rosState.cameraUrl)
const cameraRetryCount = ref(0)
const maxRetries = 3

// 视频源：全部走 HTTP 直连（不占 rosbridge）。彩色/YOLO/深度/红外按当前视图切换。
// YOLO 标注流 = CAM 地址(状态栏指定，如 http://localhost:8083/camera)
// 彩色原图/深度/红外 = 设备 HTTP 服务(YOLO 后端 /info 返回的原始相机基址，如 http://192.168.0.2:8082)
const deviceBase = ref('')
// 流门控: 切换视图时先置 false 清空 <img> src, 触发浏览器关闭旧的 MJPEG 长连接,
// 避免频繁切换把浏览器并发连接槽(MJPEG 永不结束)占满导致新流连不上、延迟堆积
const streamActive = ref(true)
const displayUrl = computed(() => {
  if (!streamActive.value) return ''
  const mode = viewMode.value
  if (mode === 'yolo') return cameraUrl.value
  const base = deviceBase.value
  if (!base) return ''
  const ep = { color: '/camera', depth: '/depth', ir: '/ir' }[mode] || '/camera'
  // 依赖 cameraRetryCount 使重试时重新生成时间戳强制浏览器刷新
  return `${base}${ep}?t=${Date.now()}&r=${cameraRetryCount.value}`
})

// 从 YOLO 后端 /info 获取原始相机 HTTP 基址(用于彩色原图/深度/红外)
const isLoopbackHost = (h) => h === 'localhost' || h === '127.0.0.1' || h === '::1'
const loadDeviceInfo = async () => {
  const host = getYoloHost()
  if (!host) return
  try {
    const res = await fetch(`${host}/info`)
    const data = await res.json()
    const m = (data.camera_url || '').match(/^(https?:\/\/[^/]+)/)
    let base = m ? m[1] : ''
    // 兼容：若后端返回的原始相机地址是本机回环(127.0.0.1/localhost)，而前端访问的 YOLO 后端不是本机，
    // 则把主机名替换为 YOLO 后端的主机名，保证浏览器能直连彩色/深度/红外流
    if (base) {
      try {
        const camUrl = new URL(base)
        const yoloUrl = new URL(host)
        if (isLoopbackHost(camUrl.hostname) && !isLoopbackHost(yoloUrl.hostname)) {
          camUrl.hostname = yoloUrl.hostname
          base = camUrl.origin
        }
      } catch (e) { /* URL 解析失败则保持原值 */ }
    }
    deviceBase.value = base
  } catch (e) {
    deviceBase.value = ''
  }
}

// ===== 真实相机话题数据（来自 /camera/*）=====
// 分辨率 / 帧率（来自 /camera/color/camera_info）
const resolution = ref('--')
// 各流帧率：由设备 device_status 上报的真实帧率（彩色/深度/红外不同）
const colorFps = ref(0)
const depthFps = ref(0)
const irFps = ref(0)

// 订阅句柄
let cameraInfoListener = null
let deviceStatusListener = null
let diagnosticsListener = null
let cameraRetryTimer = null
let detectPollTimer = null

// ===== 视图切换：彩色 / YOLO识别 / 深度图 / 红外图（全部 HTTP <img> 直连）=====
const viewMode = ref('yolo')
const viewModes = computed(() => [
  { key: 'color', label: t('camera.colorView') },
  { key: 'yolo', label: t('camera.yoloView') },
  { key: 'depth', label: t('camera.depthView') },
  { key: 'ir', label: t('camera.irView') },
])

// 按当前视图模式显示对应流的真实帧率；YOLO 视图本身是本地推理流，无设备帧率，沿用彩色帧率近似
const fpsDisplay = computed(() => {
  const v = viewMode.value === 'depth' ? depthFps.value
    : viewMode.value === 'ir' ? irFps.value
    : colorFps.value
  return v ? v.toFixed(1) + ' fps' : '--'
})

// 切换视图：先清空 <img> src 触发旧 MJPEG 连接关闭, 下一 tick 再建立新视图的连接
const setView = (key) => {
  if (key === viewMode.value && cameraConnected.value) return
  streamActive.value = false          // 清空 src -> 浏览器关闭旧长连接, 释放连接槽
  cameraConnected.value = false
  cameraError.value = ''
  cameraRetryCount.value = 0
  nextTick(() => {
    viewMode.value = key              // 切换视图 -> 生成新 URL -> 建立新连接
    streamActive.value = true
  })
}

// ===== 视觉识别统计（轮询 YOLO 后端 /detections）=====
const detectionsReady = ref(false)
const detectionsTotal = ref(0)
const detectionsItems = ref([])

// 从状态栏 CAM 地址提取后端服务主机（如 http://localhost:8083/camera -> http://localhost:8083）
const getYoloHost = () => {
  const m = rosState.cameraUrl.match(/^(https?:\/\/[^/]+)/)
  return m ? m[1] : ''
}

const pollDetections = async () => {
  const host = getYoloHost()
  if (!host) return
  try {
    const res = await fetch(`${host}/detections`)
    const data = await res.json()
    detectionsReady.value = !!data.model_loaded
    detectionsTotal.value = data.total || 0
    detectionsItems.value = data.items || []
  } catch (e) {
    detectionsReady.value = false
    detectionsTotal.value = 0
    detectionsItems.value = []
  }
}

// ===== 设备健康诊断（订阅真实话题）=====
const devOnline = ref(false)
const devFrameRate = ref('--')
const devDelay = ref('--')
const devConnType = ref('--')
const devTempCpu = ref('--')
const devTempRgb = ref('--')

// 工业相机状态文本
const cameraStatus = computed(() => {
  if (cameraConnected.value) return t('camera.live')
  return t('camera.cameraNotConnected')
})

// ===== 生命周期 =====
// 监听状态栏 CAM 地址变化：重新加载相机 HTTP 流（加时间戳防缓存），并刷新设备基址
watch(() => rosState.cameraUrl, (newUrl) => {
  cameraConnected.value = false
  cameraError.value = ''
  cameraRetryCount.value = 0
  cameraUrl.value = `${newUrl}?t=${Date.now()}`
  loadDeviceInfo()
})

onMounted(() => {
  window.addEventListener('resize', handleResize)
  connectRos()
  subscribeToTopics()
  loadDeviceInfo()
  // 轮询 YOLO 检测统计（后台持续刷新）
  pollDetections()
  detectPollTimer = setInterval(pollDetections, 1500)
})

onUnmounted(() => {
  if (detectPollTimer) { clearInterval(detectPollTimer); detectPollTimer = null }
  if (cameraRetryTimer) clearTimeout(cameraRetryTimer)
  if (cameraInfoListener) { cameraInfoListener.unsubscribe(); cameraInfoListener = null }
  if (deviceStatusListener) { deviceStatusListener.unsubscribe(); deviceStatusListener = null }
  if (diagnosticsListener) { diagnosticsListener.unsubscribe(); diagnosticsListener = null }
  window.removeEventListener('resize', handleResize)
})

// ===== 处理窗口大小变化 =====
const handleResize = () => {}

// ===== 工业相机加载失败 =====
const onCameraError = () => {
  // MJPEG 流加载阶段会触发 error，但连接后忽略（可能是流短暂中断后正常重连）
  if (cameraConnected.value) return

  cameraRetryCount.value++
  if (cameraRetryCount.value <= maxRetries) {
    // cameraRetryCount 是 displayUrl 的依赖，++ 会触发其重算生成新时间戳强制刷新；
    // 仅 YOLO 视图额外刷新 CAM 地址
    if (viewMode.value === 'yolo') {
      cameraRetryTimer = setTimeout(() => {
        cameraUrl.value = `${rosState.cameraUrl}?t=${Date.now()}`
      }, 1000)
    }
  } else {
    cameraConnected.value = false
    cameraError.value = t('camera.loadFail')
  }
}

// ===== 工业相机加载成功 =====
const onCameraLoad = () => {
  cameraConnected.value = true
  cameraError.value = ''
  cameraRetryCount.value = 0
}

// ===== 订阅真实相机话题（使用全局共享连接）=====
const subscribeToTopics = () => {
  // 相机内参：分辨率与消息时间戳（用于实时帧率）
  cameraInfoListener = subscribeTopic('/camera/color/camera_info', 'sensor_msgs/CameraInfo', (msg) => {
    if (msg.width && msg.height) {
      resolution.value = `${msg.width} x ${msg.height}`
    }
  })

  // 相机设备状态（帧率/延迟/在线/连接类型）
  deviceStatusListener = subscribeTopic('/camera/device_status', 'orbbec_camera_msgs/DeviceStatus', (msg) => {
    devOnline.value = !!msg.device_online
    // 分别记录彩色/深度/红外上报的真实帧率（三路不同）
    if (msg.color_frame_rate_cur !== undefined) {
      devFrameRate.value = msg.color_frame_rate_cur.toFixed(1) + ' FPS'
      colorFps.value = msg.color_frame_rate_cur
    }
    if (msg.depth_frame_rate_cur !== undefined) {
      depthFps.value = msg.depth_frame_rate_cur
    }
    if (msg.ir_frame_rate_cur !== undefined) {
      irFps.value = msg.ir_frame_rate_cur
    }
    if (msg.color_delay_ms_cur !== undefined) {
      devDelay.value = msg.color_delay_ms_cur.toFixed(0) + ' ms'
    }
    if (msg.connection_type) devConnType.value = msg.connection_type
  })

  // 相机温度诊断（CPU / RGB 温度）
  diagnosticsListener = subscribeTopic('/diagnostics', 'diagnostic_msgs/DiagnosticArray', (msg) => {
    if (!msg.status || !msg.status.length) return
    const diag = msg.status[0]
    if (!diag.values) return
    diag.values.forEach((v) => {
      if (v.key === 'CPU Temperature') devTempCpu.value = v.value + '°C'
      if (v.key === 'RGB Temperature') devTempRgb.value = v.value + '°C'
    })
  })
}
</script>

<style scoped>
.camera-container {
  width: 100%;
  height: 100%;
  padding: 14px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.screen-title {
  height: 40px;
  line-height: 40px;
  text-align: center;
  font-size: 1.25rem;
  font-weight: 700;
  color: #00E5FF;
  text-shadow: 0 0 10px rgba(0, 229, 255, 0.5);
  letter-spacing: 2px;
  flex-shrink: 0;
}

/* 连接面板（已移除，相机页 ROS 连接改为自动连接） */

/* 主内容区 - flex 布局 */
.content-area {
  display: flex;
  gap: 16px;
  flex: 1;
  min-height: 0;
}

.left-section {
  flex: 1.2;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.main-image-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.main-image-card .card-body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.right-section {
  flex: 0.8;
  min-width: 300px;
  max-width: 400px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* 卡片样式（基础 .card/.card-header/.card-title/.card-body 已上提 common.css） */
.image-body {
  padding: 12px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  gap: 10px;
}

/* 视频源切换按钮 */
.source-toggle {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: center;
  width: 100%;
}

/* 视图切换按钮（彩色识别/深度图/红外图） */
.view-toggle {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: center;
  width: 100%;
}

.view-toggle .mini-btn {
  background: rgba(0, 0, 0, 0.3);
  border: 1px solid rgba(22, 93, 255, 0.3);
  color: #8b9bb4;
  border-radius: 4px;
  padding: 5px 10px;
  font-size: 0.75rem;
  cursor: pointer;
  white-space: nowrap;
}

.view-toggle .mini-btn.active {
  background: rgba(0, 229, 255, 0.15);
  border-color: rgba(0, 229, 255, 0.5);
  color: #00E5FF;
}

.source-toggle .mini-btn {
  background: rgba(0, 0, 0, 0.3);
  border: 1px solid rgba(22, 93, 255, 0.3);
  color: #8b9bb4;
  border-radius: 4px;
  padding: 5px 10px;
  font-size: 0.75rem;
  cursor: pointer;
  white-space: nowrap;
}

.source-toggle .mini-btn.active {
  background: rgba(0, 229, 255, 0.15);
  border-color: rgba(0, 229, 255, 0.5);
  color: #00E5FF;
}

.image-wrapper {
  position: relative;
  display: flex;
  justify-content: center;
  align-items: center;
  width: 100%;
  height: 100%;
  min-height: 0;
  flex: 1;
}

.camera-canvas {
  max-width: 100%;
  max-height: 100%;
  border-radius: 4px;
  box-shadow: 0 0 15px rgba(0, 229, 255, 0.2);
}

.no-image {
  position: absolute;
  inset: 0;
  z-index: 2;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  background: rgba(10, 16, 31, 0.92);
  border: 1px dashed rgba(22, 93, 255, 0.3);
  border-radius: 4px;
  color: #8b9bb4;
  font-size: 0.875rem;
}

/* 工业相机信息卡片：去掉滚动条 */
.stats-card {
  /* 基础 .card 默认 flex:1，这里加大弹性权重让它占据更多高度空间 */
  flex: 2;
}

.stats-card .card-body {
  overflow: hidden;
}

/* 统计信息网格 */
.stats-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-bottom: 15px;
}

.stat-item {
  background: rgba(22, 93, 255, 0.05);
  border-radius: 6px;
  padding: 12px;
  text-align: center;
  border: 1px solid rgba(22, 93, 255, 0.1);
}

.stat-label {
  font-size: 0.6875rem;
  color: #8b9bb4;
  margin-bottom: 6px;
}

.stat-value {
  font-size: 0.9375rem;
  font-weight: bold;
  color: #00E5FF;
}

.stat-value.warning {
  color: #FF3366;
}

.stat-value.warn {
  color: #FFCC00;
}

/* 视觉识别统计卡片 */
.detect-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.detect-content {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.detect-total {
  background: rgba(0, 229, 255, 0.08);
}

.detect-none {
  text-align: center;
  color: #8b9bb4;
  font-size: 0.8125rem;
  padding: 10px 0;
}

.detect-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.detect-row {
  display: flex;
  align-items: center;
  gap: 8px;
  background: rgba(22, 93, 255, 0.05);
  border: 1px solid rgba(22, 93, 255, 0.1);
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 0.8125rem;
}

.detect-name {
  flex: 1;
  color: #e6f7ff;
}

.detect-count {
  color: #00E5FF;
  font-weight: bold;
}

.detect-conf {
  color: #00FF96;
  font-family: var(--font-mono);
}

/* 深度图例 */
.depth-legend {
  margin-top: 10px;
}

.legend-title {
  font-size: 0.6875rem;
  color: #8b9bb4;
  margin-bottom: 6px;
}

.legend-bar {
  background: rgba(0, 0, 0, 0.3);
  border-radius: 4px;
  padding: 8px;
}

.legend-gradient {
  height: 16px;
  background: linear-gradient(to right, 
    rgb(0, 0, 255) 0%,
    rgb(0, 255, 255) 25%,
    rgb(0, 255, 0) 50%,
    rgb(255, 255, 0) 75%,
    rgb(255, 0, 0) 100%
  );
  border-radius: 3px;
  margin-bottom: 4px;
}

.legend-labels {
  display: flex;
  justify-content: space-between;
  font-size: 0.625rem;
  color: #8b9bb4;
}

/* 底部日志区域 */
.bottom-section {
  flex-shrink: 0;
  height: 140px;
}

.bottom-section .card {
  height: 100%;
}

.empty-log {
  text-align: center;
  color: #8b9bb4;
  padding: 30px;
  font-size: 0.8125rem;
}

/* 工业相机样式 */
.camera-status {
  font-size: 0.75rem;
  color: #888;
  margin-left: auto;
}

.camera-status.active {
  color: #00FF96;
}

.camera-stream {
  /* 先按容器宽度铺满，高度按比例自适应且不超过框（与 YOLO 视图一致） */
  width: 100%;
  height: 100%;
  object-fit: contain;
  border-radius: 4px;
  box-shadow: 0 0 15px rgba(0, 229, 255, 0.2);
}

.placeholder-icon {
  font-size: 2.5rem;
  opacity: 0.5;
}

/* 清洁评估（已改为真实相机运行状态） */
.clean-card {
  flex: none;
}

.clean-body {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  padding: 20px 16px;
}

.clean-value {
  font-size: 2.75rem;
  font-weight: 700;
  color: #00FF96;
  text-shadow: 0 0 16px rgba(0, 255, 150, 0.4);
  line-height: 1;
}

.clean-value.not-qualified {
  color: #FF3366;
  text-shadow: 0 0 16px rgba(255, 51, 102, 0.4);
}

.clean-status {
  font-size: 0.8125rem;
  font-weight: 600;
  color: #00FF96;
}

.clean-status.not-qualified {
  color: #FF3366;
}

/* 响应式 */
@media (max-width: 1200px) {
  .content-area {
    flex-direction: column;
  }
  
  .right-section {
    max-width: none;
    flex: none;
  }
  
  .stats-grid {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (max-width: 768px) {
  .stats-grid {
    grid-template-columns: 1fr 1fr;
  }
}

/* ============ 视觉美化增强（覆盖/强化 common.css 基础样式，纯 scoped CSS） ============ */

/* 卡片：玻璃质感渐变背景 + 顶部高光 + 青色边框 + hover 发光 */
.card {
  padding: 0;
  background: linear-gradient(180deg, rgba(13, 20, 33, 0.82) 0%, rgba(10, 16, 31, 0.55) 100%);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border: 1px solid rgba(0, 229, 255, 0.2);
  border-radius: 8px;
  box-shadow: 0 4px 24px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.04);
}

/* 卡片顶部高光 */
.card::after {
  content: "";
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(0, 229, 255, 0.55), transparent);
  opacity: 0.75;
  pointer-events: none;
}

.card:hover {
  border-color: rgba(0, 229, 255, 0.45);
  box-shadow: 0 0 12px rgba(0, 229, 255, 0.2), 0 4px 24px rgba(0, 0, 0, 0.35);
}

/* 卡片标题：加粗青色 + 轻微发光 */
.card-header {
  font-weight: 700;
  color: #00E5FF;
  background: linear-gradient(90deg, rgba(22, 93, 255, 0.16), rgba(22, 93, 255, 0.04));
  text-shadow: 0 0 8px rgba(0, 229, 255, 0.35);
}

.card-title {
  font-weight: 700;
  color: #00E5FF;
}

/* 视频流容器：圆角 + 内发光边框 + hover 轻微发光 */
.image-wrapper {
  border-radius: 8px;
  padding: 6px;
  background: rgba(0, 0, 0, 0.25);
  box-shadow: inset 0 0 0 1px rgba(0, 229, 255, 0.12), inset 0 0 24px rgba(0, 229, 255, 0.06), 0 0 10px rgba(0, 229, 255, 0.08);
  transition: box-shadow 0.3s ease;
}

.image-wrapper:hover {
  box-shadow: inset 0 0 0 1px rgba(0, 229, 255, 0.3), inset 0 0 24px rgba(0, 229, 255, 0.08), 0 0 14px rgba(0, 229, 255, 0.18);
}

.camera-stream {
  border-radius: 6px;
  border: 1px solid rgba(0, 229, 255, 0.15);
  box-shadow: 0 0 16px rgba(0, 229, 255, 0.18);
  transition: box-shadow 0.3s ease, border-color 0.3s ease;
}

.image-wrapper:hover .camera-stream {
  border-color: rgba(0, 229, 255, 0.35);
  box-shadow: 0 0 22px rgba(0, 229, 255, 0.3);
}

.no-image {
  border-radius: 8px;
  border-color: rgba(0, 229, 255, 0.25);
  background: rgba(10, 16, 31, 0.92);
}

/* 状态标签：胶囊样式 + hover 微高亮 */
.camera-status {
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
  letter-spacing: 0.5px;
  color: #8b9bb4;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  transition: all 0.25s ease;
}

.camera-status:hover {
  background: rgba(0, 229, 255, 0.12);
  border-color: rgba(0, 229, 255, 0.35);
  box-shadow: 0 0 8px rgba(0, 229, 255, 0.2);
}

.camera-status.active {
  color: #00FF96;
  border-color: rgba(0, 255, 150, 0.35);
  background: rgba(0, 255, 150, 0.08);
  text-shadow: 0 0 8px rgba(0, 255, 150, 0.4);
  box-shadow: 0 0 8px rgba(0, 255, 150, 0.15);
}

.camera-status.active:hover {
  background: rgba(0, 255, 150, 0.14);
  box-shadow: 0 0 12px rgba(0, 255, 150, 0.25);
}

/* 视频源切换按钮：渐变主色 + hover/active/disabled 反馈 */
.source-toggle .mini-btn {
  border-radius: 6px;
  padding: 6px 14px;
  background: linear-gradient(135deg, rgba(22, 93, 255, 0.12), rgba(0, 229, 255, 0.06));
  border: 1px solid rgba(22, 93, 255, 0.3);
  color: #8b9bb4;
  font-weight: 600;
  letter-spacing: 0.3px;
  transition: all 0.25s ease;
}

.source-toggle .mini-btn:hover {
  color: #e6f7ff;
  border-color: rgba(0, 229, 255, 0.5);
  background: linear-gradient(135deg, rgba(22, 93, 255, 0.35), rgba(0, 229, 255, 0.15));
  box-shadow: 0 0 10px rgba(0, 229, 255, 0.25);
  transform: translateY(-1px);
}

.source-toggle .mini-btn:active {
  transform: scale(0.96);
  box-shadow: none;
}

.source-toggle .mini-btn.active {
  background: linear-gradient(135deg, rgba(22, 93, 255, 0.85), rgba(0, 229, 255, 0.7));
  border-color: rgba(0, 229, 255, 0.6);
  color: #ffffff;
  text-shadow: 0 0 8px rgba(255, 255, 255, 0.4);
  box-shadow: 0 0 12px rgba(0, 229, 255, 0.35);
}

.source-toggle .mini-btn.active:hover {
  background: linear-gradient(135deg, rgba(22, 93, 255, 0.95), rgba(0, 229, 255, 0.85));
  box-shadow: 0 0 16px rgba(0, 229, 255, 0.45);
}

.source-toggle .mini-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
  transform: none;
  box-shadow: none;
}

/* 视图切换按钮：与视频源按钮同风格的强化样式 */
.view-toggle .mini-btn {
  border-radius: 6px;
  padding: 6px 14px;
  background: linear-gradient(135deg, rgba(22, 93, 255, 0.12), rgba(0, 229, 255, 0.06));
  border: 1px solid rgba(22, 93, 255, 0.3);
  color: #8b9bb4;
  font-weight: 600;
  letter-spacing: 0.3px;
  transition: all 0.25s ease;
}

.view-toggle .mini-btn:hover {
  color: #e6f7ff;
  border-color: rgba(0, 229, 255, 0.5);
  background: linear-gradient(135deg, rgba(22, 93, 255, 0.35), rgba(0, 229, 255, 0.15));
  box-shadow: 0 0 10px rgba(0, 229, 255, 0.25);
  transform: translateY(-1px);
}

.view-toggle .mini-btn:active {
  transform: scale(0.96);
  box-shadow: none;
}

.view-toggle .mini-btn.active {
  background: linear-gradient(135deg, rgba(22, 93, 255, 0.85), rgba(0, 229, 255, 0.7));
  border-color: rgba(0, 229, 255, 0.6);
  color: #ffffff;
  text-shadow: 0 0 8px rgba(255, 255, 255, 0.4);
  box-shadow: 0 0 12px rgba(0, 229, 255, 0.35);
}

.view-toggle .mini-btn.active:hover {
  background: linear-gradient(135deg, rgba(22, 93, 255, 0.95), rgba(0, 229, 255, 0.85));
  box-shadow: 0 0 16px rgba(0, 229, 255, 0.45);
}

/* 日志条：hover 微高亮 + 时间戳等宽字体 */
.log-item {
  border-radius: 4px;
  padding: 5px 6px;
  transition: background 0.25s ease, box-shadow 0.25s ease;
}

.log-item:hover {
  background: rgba(0, 229, 255, 0.07);
  box-shadow: inset 0 0 0 1px rgba(0, 229, 255, 0.15);
}

.log-time {
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: 0.6875rem;
  color: #5a6a7f;
  letter-spacing: 0.3px;
}

/* 数值：等宽字体 + 发光青色数字 */
.stat-item {
  background: linear-gradient(180deg, rgba(22, 93, 255, 0.1), rgba(22, 93, 255, 0.03));
  border: 1px solid rgba(22, 93, 255, 0.15);
  border-radius: 8px;
}

.stat-value {
  font-family: 'Consolas', 'Monaco', monospace;
  font-weight: 700;
  color: #00E5FF;
  text-shadow: 0 0 10px rgba(0, 229, 255, 0.5);
}

.clean-value {
  font-family: 'Consolas', 'Monaco', monospace;
}

.live-value {
  color: #00E5FF;
  text-shadow: 0 0 8px rgba(0, 229, 255, 0.3);
}
</style>
