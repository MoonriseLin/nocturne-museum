# 第 25 组 · 器物馆《夜航藏室》

星轨厅的轨环、日晷和望远镜呈现三种观天方式，青花厅把莲口碗、茶壶与方笔筒放在同一组釉色下，潮汐厅以螺形、柱状和波状石雕回应海岸地貌。三个展厅各有七件独立建模的展品，一件对应一个展位。根目录的「21件藏品一览.jpg」收录全馆实拍渲染。课程实验采用普通电脑与鼠标键盘。桌面浏览器已经实测，Unity 随附桌面工程，两端读取同一套展厅与模型数据。

## 打开展览

将压缩包解压，用最新版 Edge 或 Chrome **双击打开同目录的「打开博物馆.html」**。网页内已包含 Three.js、模型、纹理与转码器，演示时无需安装工具或联网。**按 F 或点「第一人称」进入展厅，松开鼠标按键即可随手转动视角。** WASD 或方向键行走，用屏幕中央准星对准展品后点左键拿起，按住 **E**，移动鼠标即可翻看各面，同时按 Shift 可绕视线旋转。松开 E 保留角度，再点左键放回。按 R 前往下一展厅，顺序为星轨厅 → 青花厅 → 潮汐厅 → 星轨厅。切厅时手中展品自动归位。对准地面点左键可传送。按 Esc 释放光标，返回展签、观察台和目录。触屏可直接滑动环顾。「开启声场」可听到各展厅不同的合成泛音，断网可用。中文语音展签另使用系统提供的中文声音。

举起后也可按住右键拖动翻转。如果出现蓝色轨迹和“前进”提示，浏览器或扩展正在处理右键手势。使用 E 即可继续。要用右键，可在 Edge 设置中搜索“鼠标手势”并关闭该功能，或在相应扩展中关闭手势。

在「展厅目录」选择一厅，下方七张藏品卡展示各自的实物图。点击「下载全馆图录」可保存全部 21 件展品的实拍总览。点击卡片可走到该展位并展开专属展签，再点「进入观察台」。观察台内可用编号旁的 ‹ / › 翻阅同厅藏品，每件均有独立的三个细节观察点。

在星轨厅选择星衡天球仪，点击 **「拿起展品」** 或直接点击展品后，原展台会亮起金色半透明吸附轮廓，放下时平滑吸附对齐；点击 **「轨环拆装」**（快捷键 **G**）可将外圈经纬轨环独立拆下翻看并吸附装回。点击 **「进入观察台」→「拆解」**，拖动间距滑块可分开五道轨环、星核和底座。选择编号可对准局部，切换材质、线框、剖切视图，或保存当前视图为 PNG。「自动漫游」会沿弧线带你走过三个展厅，支持暂停与退出。在支持 WebXR 的头显中，靠近天球仪或轨环按住手柄 **Grip（握键）** 可近距抓取、松手吸附归位，**Trigger（扳机）** 在握持时朗读展签、空手时用于远距选择与地面传送，右摇杆支持 ±30° 舒适瞬转，展品旁自动悬浮 3D 展签。无需安装软件即可播放同目录的 **《夜航藏室-实机演示.mp4》**。

**正式测试和部署使用 `web/`**。在本目录执行以下命令打开本地站点。

```bash
python3 scripts/serve.py --open
```

Windows 安装 Python 后可以用 `py -3 scripts/serve.py --open`。默认地址为 `http://127.0.0.1:8025/`。单文件版将全部资源打包在 HTML 内，适合分发与演示，加载评测采用 HTTP 多文件版。

公开部署时将 `web/` 的**全部内容**放在同一个 HTTPS 静态目录，入口为 `index.html`，保留子目录。所有运行依赖均随包，无后端或 API 密钥。静态服务需要正确返回 JS 模块的 MIME 类型。WebXR 沉浸式会话入口在「参观指南」中，使用支持 WebXR 的设备、浏览器与安全来源时可见。此次实测范围为桌面模式。

## 实验与交付

- `docs/性能对比报告.pdf` 可直接阅读，`docs/性能对比报告.md` 为可编辑文本。
- `docs/优化实践指南.md` 包含实现位置、代码模板、实验步骤与答辩演示路线。
- `results/` 包含 11 种条件的逐帧数据、汇总 CSV、无界面截图、观察到的纹理上传格式以及 Chromium 时间线。
- `web/src/` 为浏览器源码，`unity/` 为 Unity 项目，`scripts/` 包含资产生成、采样、统计及离线打包脚本。
- 当前机器完成了浏览器跑分与 Unity C# 引用编译检查。Unity Player 的构建、运行与实测差距需要能启动并授权的 Unity 编辑器。当前没有公网发布地址。

## Unity 桌面版

用 Unity Hub 的 Add from disk 选择 `unity` 目录。推荐 Unity 2022.3.62f1 与本机桌面构建模块。打开 `Assets/Museum.unity` 并按 Play 即可调试。选择 File → Build Settings 中的桌面目标，再执行 **Museum → Build Desktop Player**。生成文件位于工程的 `Build/`。窗口预设为 960 × 540，开启 Frame Timing Stats。正式测量请运行导出的 Player。

按 R 循环切换到下一厅，数字键 1–3 可直达指定展厅。WASD 或方向键移动，按 F 开启第一人称，移动鼠标环顾，准星对准展品或地面后点左键拿放或传送。举起后按住 E 或右键移动鼠标可向任意方向翻转，同时按 Shift 可绕视线旋转。Esc 返回菜单。在顶栏打开「展签」可定位本厅任一件藏品。顶栏可进入观察台、切换材质/线框/剖切、分解天球仪或启动自动漫游。**F9** 开始 24 秒固定路线采样。**F8** 保存 960 × 540 无界面截图，先切换至目标厅可恢复和 Web 一致的相机位置。也可向 Player 传入 `-museumBench -screen-width 960 -screen-height 540 -screen-fullscreen 0`，首次进馆一秒后会自动跑采样并退出。

桌面 Player 保存数据到 Unity 的 `Application.persistentDataPath`，运行结束时会显示文件路径。Windows 通常是 `%USERPROFILE%/AppData/LocalLow/Group25/NocturneMuseum`，Linux 通常是 `~/.config/unity3d/Group25/NocturneMuseum`，macOS 通常在 `~/Library/Application Support` 下。每次重启 Player 采一轮，收集三份 `native-*.json` 后，在项目根目录运行下例。脚本输出各端指标和可比项的相对差值。

```bash
python3 scripts/compare_native.py /path/to/native-*.json
```

Windows PowerShell 可用 `py -3 scripts/compare_native.py (Get-ChildItem .\native-*.json).FullName`。

## 复现实验

浏览器中打开「性能实验」，「实时监测」会绘出最近 120 帧的 CPU/GPU 曲线，支持运行「固定路线」（24 秒三厅）与「交互拾取路线」（星轨厅真实射线拾取 + 旋转 + 展台吸附 + 轨环拆装，输出帧间隔 P95、72/90 Hz 超预算率与误抓次数）。「优化开关」可更改对照条件或开启「压力对照预设」（2× DPR + 双目立体渲染模拟），按「应用并重载」后回到实时页采样。在「画质对照」中可滑动同机位实拍分界线。结束后可导出 JSON。自动化测试使用 Node 22、`playwright-core@1.48.2` 和已安装的 Chromium 系浏览器；若主机性能较强，可附加 `CPU_THROTTLE=4`、`NET_PROFILE=fast3g`、`STRESS=1`、`UNTHROTTLED=1` 环境变量模拟移动 XR/受限网络条件，并运行 `node scripts/bench.cjs interact` 采集真实拾取交互数据。以下为 Linux 示例，`EDGE` 可替换为 Chrome 或 Edge 的绝对路径。自动化使用当前工作站的有效图形会话，记录在输出内的渲染器名称可确认硬件路径。

```bash
npm install --no-save playwright-core@1.48.2
export EDGE=/usr/bin/microsoft-edge
node scripts/bench.cjs check
node scripts/bench.cjs record
node scripts/bench.cjs trace
node scripts/audit.cjs
python3 scripts/report.py
```

统计脚本依赖 NumPy、Pillow、Matplotlib 与 Markdown。Markdown 与打印版 HTML 会随统计更新，可用浏览器打印 HTML 为 PDF。时间线和原始数据使用 gzip 压缩，解压后的 trace JSON 可在 DevTools Performance 的 Load profile 中查看。重跑会更新同名实验结果，建议复制项目再测试。

若修改了源码，执行 `npm install --no-save esbuild@0.25.12` 和 `node scripts/pack_offline.cjs` 可重新生成单文件版。原创模型和纹理由 `scripts/make_assets.py` 生成，需要重新编码 KTX2 时传入 `--basisu /path/to/basisu`。用 `python3 scripts/assembly.py` 重建天球仪部件分组，用 `python3 scripts/murals.py` 生成展厅版画与石材纹理，在本地站点运行时执行 `node scripts/bench.cjs portraits` 拍摄 21 张藏品图，`node scripts/bench.cjs art` 更新三厅缩略图及首屏实拍。`python3 scripts/contact_sheet.py` 使用 Pillow 和 Fontconfig 将藏品照片合成为全馆图录。第三方库与许可证位于 `web/vendor/`。
