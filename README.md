# acTyreRotate v1.1 技术规范与核心算法白皮书

| 项目 | 内容 |
| :--- | :--- |
| **文档编号** | `ATR-SPEC-1.1` |
| **适用版本** | `acTyreRotate v1.1` (CSP Lua) |
| **目标平台** | Assetto Corsa + Custom Shaders Patch (CSP Lua SDK) |
| **核心源码** | [acTyreRotate.lua](apps/lua/acTyreRotate/acTyreRotate.lua) / [manifest.ini](apps/lua/acTyreRotate/manifest.ini) |
| **架构特征** | 独立 Lua 沙盒、零共享内存读取、零原生扩展依赖、实时 $O(1)$ 渲染 |

---

## 安装与局内交互

### 【安装步骤】
1. 将 **`acTyreRotate_v1.1.zip`**（请在 GitHub 右侧 **Releases** 下载）直接拖入 Content Manager 窗口 -> 点击 **Install**；
2. 若曾安装过早期 Python 版，请删除游戏目录下的 `apps/python/acTyreRotate` 文件夹，避免右侧栏出现两个同名图标；
3. 进入赛道后在右侧 App 栏开启 **`acTyreRotate`**（需已安装 CSP）。

### 【局内交互与设置面板】
- **快捷缩放**：点击 HUD 中央 **`-`** / **`+`** 即可在 `50% ~ 250%` 间实时无损缩放，并自动保存。
- **CSP 设置面板**（点击应用设置齿轮）可实时调节：
  - `HUD Scale`：缩放倍率
  - `Background Opacity`：背景透明度（默认 `0.00` 全透明）
  - `Elastic Damping`：弹力条阻尼手感（越低回弹越活泼）
  - `Green Max / Yellow Max / Red`：三档 `ndSlip` 阈值（`0.60 / 1.10 / 2.50`）
  - `1.0 Peak Grip White Glow Hint`：开关 `1.0` 最佳抓地纯白高光提示
  - `Reset Defaults`：一键恢复默认参数

---

## 1. 系统架构与设计目标

`acTyreRotate` 是一款面向模拟赛车高强度驾驶场景的极简透明轮胎遥测 HUD，核心工程目标如下：

1. **进程隔离与零冲突**：完全基于 CSP Lua 沙盒 API（`ac.getCar`、`ac.getSim`、`ac.INIConfig.carData`、`ac.DataLUT11.carData`）获取引擎遥测与车辆数据，**不访问 Windows 共享内存映射文件**，**不加载第三方 DLL 或 FFI 扩展**，与 Python 生态插件（如 Real Penalty）实现物理隔离。
2. **高信息密度与余光可读性**：以 `176 × 238` 逻辑像素的镜面对称布局同时呈现 4 轮实时滑移抓地力、1.0 最佳抓地甜蜜点、核心胎温、胎压、单轮胎耗细条与最差单轮剩余圈数预测。
3. **数值稳定性与物理真实性**：所有滤波、弹性动力学积分、LUT 求逆与里程累计均带严格边界保护、子步长稳定性约束及无数据回退路径。

### 1.1 实时数据流管线

```mermaid
flowchart LR
    A["AC 物理引擎<br/>car.wheels[0..3] / sim"] --> B["静态数据缓存<br/>tyres.ini & LUT 解析"]
    A --> C["滑移信号预处理<br/>离地判定 + 轻载衰减"]
    C --> D["非对称 EMA 抗毛刺滤波<br/>tau_up=45ms / tau_dn=95ms"]
    D --> E["二阶弹簧-阻尼积分<br/>substep <= 8ms"]
    D --> F["色阶映射 & 1.0 甜蜜点门控<br/>Smoothstep 0.86..1.14"]
    B --> G["胎温 7 节点映射<br/>PERFORMANCE_CURVE"]
    B --> H["胎耗 LUT 求逆<br/>v100 / v98 / v96 / v94"]
    A --> I["Stint 里程积分与换胎状态机"]
    H --> J["混合剩余圈数预测<br/>theoLaps <-> liveLaps"]
    I --> J
    E --> K["DirectWrite + 矢量渲染器<br/>176x238 * scale"]
    F --> K
    G --> K
    J --> K
```

---

## 2. 车辆静态物理与加密 LUT 解析算法

在首个有效物理帧（`script.update` 延迟初始化阶段），`loadCarTyreData()` 通过 `ac.INIConfig.carData(0, "tyres.ini")` 读取当前车辆（含加密 `data.acd`）的全量轮胎配方配置，并按 `SHORT_NAME` 建立前后轴索引缓存 `compoundCache[compoundName]`，确保运行期查表复杂度为 $O(1)$。

### 2.1 最佳工作温度窗提取（`parseTempRange`）

针对各配方 `THERMAL_<AXLE>` 节的 `PERFORMANCE_CURVE` 查找表（温度 $T \mapsto$ 抓地系数 $g(T)$），算法遍历最多 512 个采样点 $\{(T_k, g_k)\}$，执行峰值平台提取：

1. 求全局峰值抓地力：
   $$g_{\max} = \max_{k} g_k$$
2. 提取抓地力维持在峰值 $99.2\%$ 以上的连续温度区间作为最佳工作窗：
   $$T_{\min} = \min\{T_k \mid g_k \ge 0.992\, g_{\max}\}, \quad T_{\max} = \max\!\left(T_{\min} + 6.0,\; \max\{T_k \mid g_k \ge 0.992\, g_{\max}\}\right)$$
   其中强制保证最小窗宽 $6.0^\circ\text{C}$，避免单点尖峰 LUT 造成色阶闪烁。
3. 计算高温衰减带宽 `fade`：寻找 $T_k > T_{\max}$ 且 $g_k < 0.96\, g_{\max}$ 的首个采样点，得
   $$\text{fade} = \operatorname{clamp}(T_k - T_{\max},\; 10.0,\; 35.0)$$
   若 LUT 缺失或无效，则回退至默认区间 $T_{\min}=78^\circ\text{C},\; T_{\max}=96^\circ\text{C},\; \text{fade}=22^\circ\text{C}$。

### 2.2 磨损曲线求逆与寿命里程碑提取（`parseWearMilestones`）

Assetto Corsa 的 `WEAR_CURVE` 查找表存储的是**正向映射** $f: d_{\text{lut}} \mapsto G(\%)$（虚拟磨损量 $\mapsto$ 剩余抓地力百分比）。为了与 CMRT 的抓地力悬崖评估体系对齐，算法构造单调非增段的逆查找表 $f^{-1}: G(\%) \mapsto d_{\text{lut}}$：

1. 遍历原始点列 $(x_k, y_k)$，仅保留满足单调递减约束 $y_k \le y_{k-1}$ 的点写入逆表 `inv:add(y_k, x_k)`（自动过滤新胎初期的磨合升温上升段，确保逆映射单值可求）。
2. 在 4 个关键抓地力节点采样并统一转换至 AC 实距尺度（$\times 10.0$）：
   $$v_{100} = 10\,f^{-1}(100),\quad v_{98} = 10\,f^{-1}(98),\quad v_{96} = 10\,f^{-1}(96),\quad v_{94} = 10\,f^{-1}(94)$$
   其中 $v_{94}$（抓地力跌至 $94\%$）定义为轮胎有效竞技寿命终点（End of Life, EOL）。

---

## 3. 轮胎滑移与抓地力动态监控算法

### 3.1 核心物理量：`ndSlip` 的摩擦圆定义

Assetto Corsa 物理引擎在每个物理步将单轮的横向侧滑角 $\alpha$ 与纵向滑移率 $\kappa$ 分别以该轮当前垂向载荷下的最佳抓地峰值 $(\alpha_{\text{peak}}, \kappa_{\text{peak}})$ 进行归一化，按摩擦圆合成得到无量纲综合滑移率：

$$\text{ndSlip} = \sqrt{\left(\frac{\alpha}{\alpha_{\text{peak}}(F_z)}\right)^2 + \left(\frac{\kappa}{\kappa_{\text{peak}}(F_z)}\right)^2}$$

- $\text{ndSlip} = 0$：纯滚动，无滑移；
- $\text{ndSlip} \approx 1.0$：位于轮胎摩擦圆峰值边缘，抓地力利用率达到 $100\%$；
- $\text{ndSlip} > 1.0$：进入超限滑动区，抓地力随滑移增大而衰减。

### 3.2 离地判定、低速门控与轻载衰减

在 `updatePhysics(dt)` 中，对第 $i \in \{1,2,3,4\}$ 轮（FL/FR/RL/RR）读取垂向载荷 $F_{z,i}$（N）、车速 $v$（km/h）与 $|\text{ndSlip}_i|$，按三级分支处理：

1. **单轮离地（Wheel Lift）**：当 $F_{z,i} < 35.0\text{ N}$ 时，置 $s_{\text{raw},i} = 0$，并在 $v > 15.0\text{ km/h}$ 时置位 `wheelLift[i] = true`（屏蔽悬空轮失真滑移并渲染居中红色空心警告框）。
2. **静止/低速死区**：当 $v < 4.0\text{ km/h}$ 且 $|\text{ndSlip}_i| < 1.20$ 时，置 $s_{\text{raw},i} = 0$，消除起步低速奇异性抖动。
3. **正常行驶与轻载内侧轮衰减**：急弯中几乎失重的内侧轮虽对整车侧向力贡献极小，却常伴随剧烈滑移尖峰；因此在 $F_z \in [35, 450]\text{ N}$ 区间施加线性载荷权重：
   $$w_{\text{load}}(F_z) = \operatorname{clamp}\!\left(\frac{F_z - 35}{415},\; 0.25,\; 1.0\right), \qquad s_{\text{raw},i} = |\text{ndSlip}_i| \cdot w_{\text{load}}(F_{z,i})$$

### 3.3 非对称一阶抗毛刺滤波（EMA）

为滤除单帧 ABS 脉冲与高频路肩冲击而不拖慢整体响应，对 $s_{\text{raw},i}$ 施加帧率无关的非对称指数滑动平均滤波：

$$\tau = \begin{cases} 0.045\text{ s}, & s_{\text{raw}} \ge s_{\text{prev}} \quad (\text{上升沿抗尖峰}) \\ 0.095\text{ s}, & s_{\text{raw}} < s_{\text{prev}} \quad (\text{回落沿平滑}) \end{cases}$$

$$\alpha(\Delta t) = 1 - e^{-\Delta t / \tau}, \qquad s_{\text{filt}}(t) = s_{\text{prev}} + \alpha(\Delta t)\bigl(s_{\text{raw}} - s_{\text{prev}}\bigr)$$

上升时间常数 $\tau_{\text{up}} = 45\text{ ms}$ 对应的 $-3\text{ dB}$ 截止频率为 $f_c = \frac{1}{2\pi \tau_{\text{up}}} \approx 3.54\text{ Hz}$，可有效衰减 $15\text{–}30\text{ Hz}$ 的 ABS 脉动与路肩锯齿噪声，同时在 $100\text{ ms}$ 内完成 $89\%$ 阶跃响应，兼顾稳定性与跟手度。

### 3.4 二阶欠阻尼弹簧-阻尼弹性动力学与子步长积分

为使滑移条伸缩具备直觉化的机械张力反馈，驱动渲染高度的状态量 $x_i$ 由二阶线性时不变（LTI）弹簧-阻尼系统演化：

$$\ddot{x}_i + 2\zeta\omega\,\dot{x}_i + \omega^2(x_i - x_{\text{target},i}) = 0$$

其中：
- 固有角频率 $\omega = 24.0\text{ rad/s}$；
- 阻尼比 $\zeta = \operatorname{clamp}(\text{elasticDamping},\; 0.30,\; 1.00)$，默认 $\zeta = 0.52$（欠阻尼状态，理论阶跃超调量 $M_p = \exp\!\left(-\frac{\pi\zeta}{\sqrt{1-\zeta^2}}\right) \approx 14.8\%$，回弹利落且无持续振荡）；
- 目标值限幅 $x_{\text{target},i} = \min(s_{\text{filt},i},\; \max(\text{ndRed} + 0.5,\; 3.0))$。

**数值稳定性保障（自适应子步长）**：
主帧间隔首先限幅 $\Delta t \in [0, 0.15]\text{ s}$，再按最大允许步长 $8\text{ ms}$ 划分 $N = \max(1, \lceil \Delta t / 0.008 \rceil)$ 个子步 $\delta t = \Delta t / N$，采用半隐式欧拉法（Symplectic Euler）更新：

$$a^{(k)} = \omega^2\bigl(x_{\text{target}} - x^{(k)}\bigr) - 2\zeta\omega\,v^{(k)}$$
$$v^{(k+1)} = v^{(k)} + a^{(k)}\,\delta t, \qquad x^{(k+1)} = x^{(k)} + v^{(k+1)}\,\delta t$$

因为 $\omega\,\delta t \le 24 \times 0.008 = 0.192 \ll 2$，半隐式欧拉格式在任意帧率（即使卡顿掉帧至 7 FPS）下均绝对稳定，且在 $x^{(k+1)} < 0$ 时执行非负反射钳位（$x=0, v=0$）。

### 3.5 分段几何映射、色阶插值与 1.0 甜蜜点门控

#### (1) 分段线性对称半高映射（`satToHalfH`）

在高度 $h_{\text{tyre}} = 66 s$ 的最外层透明槽内，以垂直中线 $y_c$ 为轴上下对称展开半高 $h_h \in [4.5s,\; 33.0s]$（设默认三档阈值为 $g=0.60,\; y=1.10,\; r=2.50$）：

$$h_h(x) = \begin{cases} \operatorname{lerp}(4.5s,\; 15.5s,\; x / g), & 0 \le x \le g \\ \operatorname{lerp}(15.5s,\; 22.5s,\; (x - g)/(y - g)), & g < x \le y \\ \min\!\bigl(\operatorname{lerp}(22.5s,\; 33.0s,\; (x - y)/(r - y)),\; 33.0s\bigr), & x > y \end{cases}$$

该设计刻意压缩了 $x > 1.1$ 的斜率，将宽广的 `1.1 ~ 2.5` 可控滑动区间映射到 $68\% \to 100\%$ 的完整视觉行程，防止极限附近条高骤满。

#### (2) 十节点直接 `ndSlip` 色阶表（`mapSlipColor`）

默认阈值（$g=0.60,\; y=1.10,\; r=2.50$）下的颜色分段控制点如下（相邻节点间执行线性 RGB 插值）：

| `ndSlip` 节点 | RGB 值 | 视觉语义 |
| :---: | :---: | :--- |
| `0.00 ~ 0.60` | `(0.14,0.82,0.30)` → `(0.22,0.94,0.24)` | **纯亮绿**：线性可控抓地 |
| `0.60 ~ 1.00` | `(0.22,0.94,0.24)` → `(0.86,0.96,0.08)` | **亮绿 → 荧光黄绿交界**（`1.00` 为峰值拐点） |
| `1.00 ~ 1.10` | `(0.86,0.96,0.08)` → `(0.98,0.82,0.05)` | **亮黄**：抓地峰值上限 |
| `1.10 ~ 2.50` | `(0.98,0.48,0.04)` → `(0.94,0.30,0.04)` | **鲜橙 → 深橙**：可控推头/甩尾滑动区 |
| `>= 2.50` | `(0.92,0.08,0.08)` → `(0.96,0.04,0.12)` | **满高鲜红**：抱死/空转/失控 |

#### (3) `ndSlip = 1.00` 最佳抓地甜蜜点三次平滑门控（`peakSweetSpotIntensity`）

为让车手在弯心余光中瞬间识别 $100\%$ 峰值抓地锁定状态，定义以 $1.00$ 为中心、半宽 $0.14$（即 $[0.86, 1.14]$）的 $C^1$ 光滑钟形门控函数：

$$t = \operatorname{clamp}\!\left(1 - \frac{|s_{\text{filt}} - 1.00|}{0.14},\; 0,\; 1\right), \qquad I_{\text{peak}} = 3t^2 - 2t^3$$

当 $I_{\text{peak}} > 0$ 且未离地时，同步驱动两项零干扰提示：
1. 最外层边框颜色向纯白 `(1,1,1,1)` 插值，线宽由 $1.2s$ 平滑增粗至 $2.2s$；
2. 彩条几何中心淡入一颗 $8.0s \times 3.2s$ 的纯白圆角微光核（透明度 $0.92\,I_{\text{peak}}$）。

---

## 4. 胎温热力学色阶与胎压形变可视化

### 4.1 相对最佳温窗的 7 节点映射（`mapTyreTempColor`）

基于第 2.1 节提取的 $(T_{\min}, T_{\max}, \text{fade})$，构建以最佳温窗为中心的 7 节点热力学色表：

| 温度节点 | RGB 值 | 视觉色阶与物理含义 |
| :--- | :---: | :--- |
| $T_{\min} - 1.35\,\text{fade}$ | `(0.05, 0.30, 0.76)` | 深冷蓝（严重冷胎） |
| $T_{\min} - 0.58\,\text{fade}$ | `(0.02, 0.54, 0.62)` | 深青蓝（升温中） |
| $T_{\min} \sim T_{\max}$ | `(0.14, 0.84, 0.28)` → `(0.18, 0.88, 0.22)` | **亮绿（最佳工作温窗）** |
| $T_{\max} + 0.48\,\text{fade}$ | `(0.78, 0.60, 0.04)` | 深琥珀黄（偏热预警） |
| $T_{\max} + 0.95\,\text{fade}$ | `(0.82, 0.32, 0.04)` | 焦橙（过热掉抓地） |
| $T_{\max} + 1.45\,\text{fade}$ | `(0.76, 0.08, 0.08)` | 深红（严重过热） |

### 4.2 中层胎压微偏移

中层胎面块通过垂向高度偏移直观呈现相对理想胎压 $P_{\text{ideal}}$ 的充气状态：

$$\Delta h_{\text{mid}} = \operatorname{clamp}\bigl(-(P - P_{\text{ideal}}) \times 2.2,\; -2.0,\; 4.5\bigr) \cdot s$$

欠压（$P < P_{\text{ideal}}$）时中层略微内缩，过压（$P > P_{\text{ideal}}$）时中层略微外凸；上下 PSI 读数固定纯白 `(1,1,1,1)` 显示，彻底解耦胎压与色阶混淆。

---

## 5. 胎耗监测与混合式剩余圈数预测算法

### 5.1 单轮外侧竖直胎耗细条（`computeWheelWear`）

对单轮 $i$ 优先使用 `WEAR_CURVE` 逆表里程碑 $(v_{100}, v_{98}, v_{96}, v_{94})$，记当前虚拟磨损里程 $v_{\text{km}} = \max(0,\; \text{tyreVirtualKM} \times 10)$：

- **爆胎或寿命耗尽守卫**：若 `isBlown == true` 或 `tyreWear >= 0.999`，返回剩余比例 `0.0` 并以 $1.5\text{ Hz}$ 频率（$\lfloor 3\,t_{\text{sim}} \rfloor \bmod 2$）闪烁红色警报。
- **LUT 有效模式**：
  $$\text{remFrac}_i = \operatorname{clamp}\!\left(1 - \frac{v_{\text{km}}}{v_{94}},\; 0,\; 1\right)$$
  色阶严格分段对齐 4 个抓地力区间：$v_{\text{km}} \le v_{100}$ 为亮绿，$(v_{100}, v_{98}]$ 为亮绿→黄，$(v_{98}, v_{96}]$ 为黄→橙，$(v_{96}, v_{94}]$ 为橙→红，$v_{\text{km}} > v_{94}$ 触发红灯闪烁。
- **无 LUT 回退模式**：直接取 $\text{remFrac}_i = \operatorname{clamp}(1 - \max(0, \text{tyreWear}),\; 0,\; 1)$，经 5 节点线性色谱映射，低于 $8\%$ 触发红灯闪烁。

### 5.2 连续 Stint 里程积分与换胎/会话重置状态机

为了准确度量“当前这套轮胎”的真实磨损速率，系统维护独立状态 `stint`：

```mermaid
stateDiagram-v2
    [*] --> Init : 首帧或 sessionIndex 变化
    Init --> Tracking : resetStint() 记录 startVkm / startWear
    Tracking --> Tracking : 正常行驶\ndsp in (0, 0.25) 且 not isInPit\nstintDistLaps += dsp
    Tracking --> Init : 检测到换胎\nmaxWear 下降 > 0.015\n或 maxVkm 下降 > 0.3
    Tracking --> Init : 联机 currentSessionTime 回退\n或离线 onSessionStart 回调
```

**跨起终点线连续性处理**：
记当前样条位置 $p \in [0, 1)$，单帧位移增量 $\Delta p = p - p_{\text{prev}}$；若跨过起终点线（$\Delta p < -0.5$），修正为 $\Delta p \leftarrow \Delta p + 1.0$。仅当 $0 < \Delta p < 0.25$ 且车辆不在维修区（`not car.isInPit`）时累加至有效行驶圈数 $L_{\text{stint}}$，从而彻底过滤传送回维修区（Teleport）和倒车造成的里程污染。

### 5.3 理论-实测混合剩余圈数预测模型

设房间胎耗倍率为 $R = \text{sim.tyreConsumptionRate}$，单圈赛道长度为 $D_{\text{track}} = \text{trackLengthM} / 1000\text{ (km)}$：

1. **零胎耗会话短路**：若 $R \le 10^{-4}$，直接返回 `predictedLaps = -1`（显示 `NO WEAR`）。
2. **理论 LUT 预测（出站第 1 帧立即可用）**：
   $$L_{\text{theo},i} = \frac{\max(0,\; v_{94} - v_{\text{km},i}) / R}{D_{\text{track}}}$$
3. **实测驾驶速率预测（当 $L_{\text{stint}} \ge 0.35$ 圈且有效掉耗 $\Delta v_i > 0.02$ 时激活）**：
   $$L_{\text{live},i} = \frac{\max(0,\; v_{94} - v_{\text{km},i})}{(v_{\text{km},i} - v_{\text{start},i}) / L_{\text{stint}}}$$
   （无 LUT 时改以 `tyreWear` 增量 $\Delta w_i > 5\times 10^{-4}$ 计算 $L_{\text{live},i} = \frac{\max(0, 1 - w_i)}{\Delta w_i / L_{\text{stint}}}$。）
4. **线性平滑融合**：
   $$\beta = \operatorname{clamp}\!\left(\frac{L_{\text{stint}} - 0.35}{0.85},\; 0,\; 1\right), \qquad \hat{L}_i = (1 - \beta)\,L_{\text{theo},i} + \beta\,L_{\text{live},i}$$
   - $L_{\text{stint}} < 0.35$ 圈：$\beta = 0$，100% 输出 CMRT 理论曲线预测，避免刚出维修区显示空白；
   - $0.35 \le L_{\text{stint}} < 1.20$ 圈：平滑过渡，避免估算值突变跳动；
   - $L_{\text{stint}} \ge 1.20$ 圈：$\beta = 1$，完全反映当前车手真实驾驶风格（重刹滑胎或省胎节油）与赛道负荷。
5. **短板原则（全车进站窗口）**：
   $$\hat{L}_{\text{car}} = \min_{i \in \{1,2,3,4\}} \hat{L}_i$$
   按 $\ge 10$ 圈显示整数、$3.0\text{–}9.9$ 圈显示纯白 1 位小数、$1.0\text{–}2.9$ 圈亮黄预警、$< 1.0$ 圈鲜红警报输出。

---

## 6. 无损矢量几何与渲染工程保障

### 6.1 镜面对称坐标系（逻辑尺寸 `176 × 238` @ `scale = 1.0`）

| 区域 | 水平坐标范围（× `s`） | 垂直坐标范围（× `s`） | 说明 |
| :--- | :---: | :---: | :--- |
| 左轮外侧胎耗细条 | `10.0 ~ 15.0` | 前 `26~92` / 后 `146~212` | 宽 `5.0`，距轮胎 `4.5` |
| 左侧三段轮胎 (FL/RL) | `19.5 ~ 79.5` | 前 `26~92` / 后 `146~212` | 三段等宽各 `19.0`，缝隙 `1.5` |
| 右侧三段轮胎 (FR/RR) | `96.5 ~ 156.5` | 前 `26~92` / 后 `146~212` | 与左侧镜像对称，中轴间距 `17.0` |
| 右轮外侧胎耗细条 | `161.0 ~ 166.0` | 前 `26~92` / 后 `146~212` | 宽 `5.0`，右侧留白 `10.0` |
| 上/下 PSI 胎压 | 居中 `49.5` / `126.5` | 上 `12.5` / 下 `225.0` | Century Gothic Medium 纯白 |
| 剩余圈数预测 | 居中 `88.0` | `106.0` | 位于轮胎与缩放条之间 |
| 实时缩放控制 `- 1.0x +` | `58.0 ~ 118.0` | `121.0 ~ 137.0` | `50% ~ 250%` 步进 `10%` |

### 6.2 弹力条圆角零溢出证明

设最外层透明槽高度为 $H$、外侧圆角半径为 $R = 7.5s$；当居中对称弹力条以半高 $h_h \in (0, H/2]$ 填充时，取其外侧圆角半径 $r_c = \min(R, h_h)$。
对槽体顶部圆角弧（纵坐标 $y \in [y_0, y_0 + R]$），设弹力条顶边距槽顶为 $d = H/2 - h_h \ge 0$。在任意高度 $y = y_0 + d + u$（$u \in [0, r_c]$）处，由于 $d + u \ge u$，有：

$$R - \sqrt{R^2 - \bigl(R - \min(R, d + u)\bigr)^2} \;\le\; r_c - \sqrt{r_c^2 - (r_c - u)^2}$$

由此严格保证：在任意展开比例 $0\% \sim 100\%$ 下，弹力条外边缘**恒处于最外层透明槽轮廓线以内**，且在 $h_h = H/2$（满红状态）时与槽体外圆角像素级重合。

### 6.3 渲染精度与性能特征

- **DirectWrite 字号换算**：遵循 CSP DirectWrite 点-像素换算系数 $\text{fs} = \text{px} \times \frac{4}{3}$，确保跨 DPI 缩放文字精确居中。
- **窗口自适应**：`manifest.ini` 启用 `NO_TITLE_BAR, NO_BACKGROUND, NO_SCROLLBAR, AUTO_RESIZE`，每帧调用 `ui.dummy(vec2(176*s, 238*s))`，缩放时自动贴合无裁切。
- **时间与空间复杂度**：初始化阶段一次性缓存 LUT，单帧 `update` 与 `windowMain` 均为固定常数级迭代（4 轮循环，无动态文件 I/O，每帧耗时 $< 0.05\text{ ms}$）。

---

## 7. 持久化配置参数表（`ac.storage`）

| 键名 | 类型 | 默认值 | 可调范围 | 作用说明 |
| :--- | :---: | :---: | :---: | :--- |
| `scale` | `number` | `1.00` | `0.50 ~ 2.50` | HUD 整体无损缩放倍率 |
| `bgOpacity` | `number` | `0.00` | `0.00 ~ 1.00` | 可选背景底板透明度（默认全透明） |
| `elasticDamping` | `number` | `0.52` | `0.30 ~ 1.00` | 二阶弹力条阻尼比 $\zeta$ |
| `ndGreen` | `number` | `0.60` | `0.30 ~ 0.90` | 亮绿区间上限 `ndSlip` 阈值 |
| `ndYellowMax` | `number` | `1.10` | `1.02 ~ 1.80` | 亮黄区间上限 `ndSlip` 阈值 |
| `ndRed` | `number` | `2.50` | `1.50 ~ 4.00` | 满高鲜红 `ndSlip` 阈值 |
| `peakHint` | `boolean` | `true` | `true / false` | 是否启用 `ndSlip = 1.0` 纯白高光甜蜜点提示 |
