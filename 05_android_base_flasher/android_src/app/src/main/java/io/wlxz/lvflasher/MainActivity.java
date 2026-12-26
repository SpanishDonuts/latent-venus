package io.wlxz.lvflasher;

import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.res.ColorStateList;
import android.graphics.PorterDuff;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.FileWriter;
import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Latent Venus Base Flasher —— Material Design 3 中英双语版（v2.2.0）。
 *
 * 三段式 M3 导航架构：
 * - 连接 / Connect：Hero 实时状态卡 + 三节点 USB 拓扑图 + 串口开/关控制 + 交互式四步引导
 * - 底座 / Base：九节点 State 0→8 进度轨道 + 只读探测/备份 + 底座刷入/原厂还原 + 白名单规格
 * - 日志 / Logs：全屏语义着色控制台日志 + M3 Action Chips（复制 / 清空 / 自动滚动）
 */
public class MainActivity extends Activity {

    private static final String VERSION = "2.2.0";
    private static final Pattern STATE_LOG_RE = Pattern.compile("State\\s+([0-8])");

    // 跨语言切换（recreate）保留的会话日志与运行状态
    private static final StringBuilder SESSION_LOG = new StringBuilder();
    private static int savedTab = 0;
    private static int savedSelector = -1;
    private static String savedModel = "";
    private static int savedFlashState = -1;

    private enum PendingAction { NONE, PROBE, OPEN_SERIAL, CLOSE_SERIAL, FLASH_PROBE, FLASH_BACKUP, FLASH_INSTALL, FLASH_UNINSTALL }
    private enum ReplugGoal { NONE, TO_CONSOLE, TO_NORMAL }

    private UsbManager mgr;
    private Plan plan;
    private String loadError;
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final SimpleDateFormat ts = new SimpleDateFormat("HH:mm:ss", Locale.US);

    // ---- 运行态 ----
    private volatile boolean busy;
    private volatile boolean cancel;
    private volatile boolean stopped;
    private volatile ServiceLink activeService;
    private volatile ConsoleLink activeConsole;
    private PendingAction pendingPermAction = PendingAction.NONE;
    private ReplugGoal replugGoal = ReplugGoal.NONE;
    private int lastSelector = -1;
    private String lastModel = "";
    private int lastFlashStateNum = -1;

    // ---- UI 引用 ----
    private Ui ui;
    private M3NavBar navBar;
    private View[] pages;
    private LogPanel logPanel;
    private TextView topStatusChip;
    private ProgressBar topProgress;

    private LinearLayout liveBar;
    private TextView liveText;
    private Ui.PillButton liveCancelBtn;
    private Ui.PillButton liveLogBtn;

    // Tab 0：连接与串口
    private LinearLayout connHeroCard;
    private FrameLayout connHeroBadge;
    private ImageView connHeroIcon;
    private TextView connHeroTitle;
    private TextView connHeroSub;
    private TextView chipPerm;
    private TextView chipSelector;
    private LinearLayout connGuideBox;
    private ImageView connGuideIcon;
    private TextView connGuideText;
    private Ui.PillButton btnGrantPerm;
    private StateViews.UsbFlowView usbFlowView;
    private Ui.PillButton btnOpenSerial;
    private Ui.PillButton btnCloseSerial;
    private Ui.PillButton btnProbeConn;
    private final TextView[] stepBadges = new TextView[4];

    // Tab 1：底座刷写
    private LinearLayout flashHeroCard;
    private FrameLayout flashHeroBadge;
    private ImageView flashHeroIcon;
    private TextView flashHeroTitle;
    private TextView flashHeroSub;
    private TextView flashPlanChip;
    private StateViews.FlashTrackView flashTrackView;
    private LinearLayout flashNeedConsoleBox;
    private Ui.PillButton btnFlashProbe;
    private Ui.PillButton btnFlashBackup;
    private Ui.PillButton btnFlashInstall;
    private Ui.PillButton btnFlashUninstall;

    private File logFile;

    private final SerialOps.HandleHook handleHook = new SerialOps.HandleHook() {
        @Override public void onServiceOpen(ServiceLink link) { activeService = link; }
        @Override public void onConsoleOpen(ConsoleLink link) { activeConsole = link; }
        @Override public void onClosed() {
            activeService = null;
            activeConsole = null;
        }
    };

    private final BroadcastReceiver usbReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context ctx, Intent intent) {
            String action = intent.getAction();
            UsbDevice dev = getUsbExtra(intent);
            if (CameraUsb.ACTION_PERMISSION.equals(action)) {
                boolean granted = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false);
                log((granted
                        ? L.t("✔ USB 权限已授予：", "✔ USB permission granted: ")
                        : L.t("✘ USB 权限被拒绝：", "✘ USB permission denied: "))
                        + CameraUsb.formatId(dev));
                if (granted && pendingPermAction != PendingAction.NONE) {
                    PendingAction next = pendingPermAction;
                    pendingPermAction = PendingAction.NONE;
                    main.post(() -> dispatchAction(next));
                } else if (!granted) {
                    pendingPermAction = PendingAction.NONE;
                }
            } else if (UsbManager.ACTION_USB_DEVICE_ATTACHED.equals(action)) {
                log(L.t("插入：", "Attached: ") + CameraUsb.describeDevice(dev));
                handleAttached(dev);
            } else if (UsbManager.ACTION_USB_DEVICE_DETACHED.equals(action)) {
                log(L.t("拔出：", "Detached: ") + CameraUsb.describeDevice(dev));
                if (dev != null && dev.getVendorId() == CameraUsb.VID) {
                    if (dev.getProductId() == CameraUsb.PID_CONSOLE || dev.getProductId() == CameraUsb.PID_SERVICE) {
                        if (replugGoal == ReplugGoal.NONE) {
                            lastSelector = -1;
                            savedSelector = -1;
                        }
                    }
                }
            }
            refreshUi();
        }
    };

    @SuppressWarnings("deprecation")
    private static UsbDevice getUsbExtra(Intent intent) {
        if (Build.VERSION.SDK_INT >= 33) {
            return intent.getParcelableExtra(UsbManager.EXTRA_DEVICE, UsbDevice.class);
        }
        return intent.getParcelableExtra(UsbManager.EXTRA_DEVICE);
    }

    // ------------------------------------------------------------ 生命周期 ---

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        L.init(this);
        mgr = (UsbManager) getSystemService(Context.USB_SERVICE);
        File dir = getExternalFilesDir(null);
        logFile = new File(dir != null ? dir : getFilesDir(), "lvflasher.log");

        lastSelector = savedSelector;
        lastModel = savedModel;
        lastFlashStateNum = savedFlashState;

        try {
            plan = Plan.load(getAssets());
        } catch (Throwable e) {
            plan = null;
            StringBuilder st = new StringBuilder();
            for (StackTraceElement el : e.getStackTrace()) {
                if (el.getClassName().startsWith("io.wlxz.lvflasher")) {
                    st.append(el.getMethodName()).append(':').append(el.getLineNumber()).append(' ');
                }
                if (st.length() > 160) break;
            }
            loadError = e.getClass().getSimpleName() + ": " + e.getMessage() + " @stage=" + Plan.stage + " " + st;
        }

        buildUi();
        registerUsb();

        String existing;
        synchronized (SESSION_LOG) {
            existing = SESSION_LOG.toString();
        }
        if (existing.isEmpty()) {
            log(L.t("Latent Venus 底座 v" + VERSION + "（Material Design 3 · 中英双语）已启动",
                    "Latent Venus Base Flasher v" + VERSION + " (Material Design 3 · Bilingual) started"));
            if (plan != null) {
                log(L.t("底座载荷 OK：lv-plan/1 · " + plan.install.size() + " 步安装链 · " + plan.SECTORS.length + " 扇区",
                        "Payload OK: lv-plan/1 · " + plan.install.size() + " install steps · " + plan.SECTORS.length + " sectors"));
            } else {
                log(L.t("⚠ 底座载荷未加载（串口开关功能仍可正常使用）：",
                        "⚠ Payload failed to load (serial switch still works): ") + loadError);
            }
            log(L.t("日志文件：", "Log file: ") + logFile.getAbsolutePath());
        } else if (logPanel != null) {
            logPanel.replayAll(existing);
        }

        if (savedTab >= 0 && savedTab < 3) {
            navBar.select(savedTab, true);
        }
        refreshUi();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        UsbDevice dev = getUsbExtra(intent);
        if (dev != null) {
            log(L.t("USB 唤醒：", "USB wake: ") + CameraUsb.describeDevice(dev));
            handleAttached(dev);
        }
        refreshUi();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshUi();
    }

    @Override
    protected void onDestroy() {
        stopped = true;
        cancel = true;
        closeActiveHandles();
        try {
            unregisterReceiver(usbReceiver);
        } catch (Throwable ignored) { }
        io.shutdownNow();
        super.onDestroy();
    }

    private void registerUsb() {
        IntentFilter f = new IntentFilter();
        f.addAction(UsbManager.ACTION_USB_DEVICE_ATTACHED);
        f.addAction(UsbManager.ACTION_USB_DEVICE_DETACHED);
        f.addAction(CameraUsb.ACTION_PERMISSION);
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(usbReceiver, f, Context.RECEIVER_NOT_EXPORTED);
        } else {
            registerReceiver(usbReceiver, f);
        }
    }

    private void handleAttached(UsbDevice dev) {
        if (dev == null || dev.getVendorId() != CameraUsb.VID) return;
        int pid = dev.getProductId();
        if (pid == CameraUsb.PID_CONSOLE && replugGoal == ReplugGoal.TO_CONSOLE) {
            replugGoal = ReplugGoal.NONE;
            log(L.t("✔ 已检测到串口控制台（04DA:FFFE），准备自动握手…",
                    "✔ Serial console (04DA:FFFE) detected, starting auto-handshake..."));
            main.postDelayed(() -> {
                if (!stopped && !busy) ensurePermAndRun(dev, PendingAction.PROBE);
            }, 350);
        } else if (pid != CameraUsb.PID_CONSOLE && pid != CameraUsb.PID_SERVICE) {
            if (replugGoal == ReplugGoal.TO_NORMAL) {
                replugGoal = ReplugGoal.NONE;
                lastSelector = 0;
                savedSelector = 0;
                log(L.t("✔ 已恢复正常 USB 连接（", "✔ Normal USB restored (") + CameraUsb.formatId(dev) + ")");
                if (logPanel != null) logPanel.setState(L.t("正常 USB 已连接", "Normal USB"), false);
            }
        }
    }

    // ------------------------------------------------------------ 权限与调度 ---

    private void ensurePermAndRun(UsbDevice dev, PendingAction action) {
        if (dev == null) {
            refreshUi();
            log(L.t("✘ 未检测到对应模式的相机", "✘ Camera not found in expected USB mode"));
            return;
        }
        if (mgr.hasPermission(dev)) {
            dispatchAction(action);
            return;
        }
        pendingPermAction = action;
        log(L.t("申请 USB 权限：", "Requesting USB permission: ") + CameraUsb.formatId(dev)
                + L.t("（请在弹窗中点允许）", " (tap Allow in system dialog)"));
        CameraUsb.requestPermission(this, mgr, dev);
    }

    private void requestAllPerms() {
        CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        if (snap.allDevices.isEmpty()) {
            log(L.t("当前未检测到任何 USB 设备（确认手机支持 OTG 且数据线可传数据）",
                    "No USB devices detected (check OTG support and data-capable cable)"));
            toast(L.t("未检测到 USB 设备", "No USB device detected"));
            refreshUi();
            return;
        }
        int requested = 0;
        for (UsbDevice d : snap.allDevices) {
            if (d.getVendorId() == CameraUsb.VID) {
                if (!mgr.hasPermission(d)) {
                    log(L.t("申请 USB 权限：", "Requesting USB permission: ") + CameraUsb.describeDevice(d));
                    CameraUsb.requestPermission(this, mgr, d);
                    requested++;
                } else {
                    log(L.t("已授权：", "Already granted: ") + CameraUsb.describeDevice(d));
                }
            }
        }
        if (requested == 0 && snap.mode == CameraUsb.Mode.NONE) {
            StringBuilder sb = new StringBuilder(L.t("检测到非松下 USB 设备：", "Non-Panasonic USB device(s): "));
            for (UsbDevice d : snap.allDevices) sb.append(CameraUsb.formatId(d)).append(' ');
            log(sb.toString());
        }
        refreshUi();
    }

    private void dispatchAction(PendingAction action) {
        switch (action) {
            case PROBE: doSerialProbe(); break;
            case OPEN_SERIAL: doOpenSerial(); break;
            case CLOSE_SERIAL: doCloseSerial(); break;
            case FLASH_PROBE: doFlashProbe(); break;
            case FLASH_BACKUP: doFlashBackup(); break;
            case FLASH_INSTALL: doFlashInstall(); break;
            case FLASH_UNINSTALL: doFlashUninstall(); break;
            default: break;
        }
    }

    private void closeActiveHandles() {
        ServiceLink sl = activeService;
        if (sl != null) {
            try { sl.close(); } catch (Throwable ignored) { }
        }
        ConsoleLink cl = activeConsole;
        if (cl != null) {
            try { cl.close(); } catch (Throwable ignored) { }
        }
    }

    private interface Job {
        void run() throws Exception;
    }

    private void runSerialJob(String title, Job job) {
        if (busy) {
            log(L.t("忙：请等待当前操作结束或点「取消」", "Busy: wait for current task or tap Cancel"));
            return;
        }
        busy = true;
        cancel = false;
        main.post(() -> {
            if (topProgress != null) {
                topProgress.setIndeterminate(true);
                topProgress.setVisibility(View.VISIBLE);
            }
            if (logPanel != null) logPanel.setState(title, true);
            showLiveBar(title + "…", true);
            refreshUi();
        });
        log("▶ " + title);
        io.execute(() -> {
            boolean ok = false;
            String errMsg = null;
            try {
                job.run();
                ok = true;
                log("✔ " + title + L.t(" 完成", " complete"));
            } catch (Throwable e) {
                errMsg = e.getMessage();
                log("✘ " + title + L.t(" 失败：", " failed: ") + errMsg);
            } finally {
                closeActiveHandles();
                activeService = null;
                activeConsole = null;
                final boolean finishedOk = ok;
                final String finalErr = errMsg;
                main.post(() -> {
                    busy = false;
                    if (topProgress != null) {
                        topProgress.setVisibility(View.INVISIBLE);
                    }
                    if (logPanel != null) {
                        logPanel.setState(finishedOk ? L.t("就绪", "Ready") : L.t("上次操作失败", "Last task failed"), false);
                    }
                    if (!finishedOk) {
                        showLiveBar("✘ " + title + L.t("失败：", " failed: ") + (finalErr == null ? "" : finalErr), false);
                        if (navBar != null && navBar.current() != 2) {
                            navBar.setBadge(2, true, R.color.md_error);
                        }
                    } else {
                        showLiveBar("✔ " + title + L.t("完成", " complete"), false);
                    }
                    refreshUi();
                });
            }
        });
    }

    // ------------------------------------------------------------ 串口开关动作（不依赖 Plan） ---

    private void onClickProbe() {
        CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        if (snap.mode == CameraUsb.Mode.NONE) {
            requestAllPerms();
            return;
        }
        if (snap.mode == CameraUsb.Mode.NORMAL) {
            replugGoal = ReplugGoal.NONE;
            lastSelector = 0;
            savedSelector = 0;
            log(L.t("当前已是正常 USB 连接：", "Already in normal USB mode: ") + CameraUsb.describeDevice(snap.normal));
            toast(L.t("当前已是正常 USB 连接", "Already in normal USB mode"));
            refreshUi();
            return;
        }
        ensurePermAndRun(snap.primary(), PendingAction.PROBE);
    }

    private void onClickOpenSerial() {
        CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        if (snap.mode == CameraUsb.Mode.NONE) {
            log(L.t("未检测到相机。请先关机，按住【回放 + AF-ON + ↓】开机进入服务模式并插线",
                    "No camera detected. Power off, hold [Playback + AF-ON + Down], power on into Service Mode, then plug USB."));
            toast(L.t("请先进入服务模式并插线", "Enter Service Mode & plug USB first"));
            refreshUi();
            return;
        }
        if (snap.mode == CameraUsb.Mode.NORMAL) {
            log(L.t("当前是正常 USB（" + CameraUsb.formatId(snap.normal) + "），无法直接开串口。请先进入服务模式再插线",
                    "Camera is in Normal USB (" + CameraUsb.formatId(snap.normal) + "). Enter Service Mode first."));
            toast(L.t("请先进入服务模式再打开串口", "Enter Service Mode first"));
            refreshUi();
            return;
        }
        ensurePermAndRun(snap.primary(), PendingAction.OPEN_SERIAL);
    }

    private void onClickCloseSerial() {
        CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        if (snap.mode == CameraUsb.Mode.NONE) {
            log(L.t("未检测到相机", "No camera detected"));
            toast(L.t("未检测到相机", "No camera detected"));
            refreshUi();
            return;
        }
        if (snap.mode == CameraUsb.Mode.NORMAL) {
            replugGoal = ReplugGoal.NONE;
            lastSelector = 0;
            savedSelector = 0;
            log(L.t("当前已是正常 USB 连接（" + CameraUsb.formatId(snap.normal) + "），无需关闭串口",
                    "Already in Normal USB (" + CameraUsb.formatId(snap.normal) + "); no need to close serial."));
            toast(L.t("当前已是正常 USB 连接", "Already in Normal USB"));
            refreshUi();
            return;
        }
        ui.showDialog(
                R.drawable.ic_m3_usb_off, R.color.md_on_warning_container, R.color.md_warning_container,
                L.t("关闭串口并恢复正常 USB", "Close Serial & Restore Normal USB"),
                L.t("将把相机 RAM 开关 0x9340 写回 0x0000 并回读确认（不改 EEPROM）。\n\n"
                                + "• 完成后拔插一次 USB 线即可恢复正常 USB 连接\n"
                                + "• 若刚刚刷入底座，请先拆电池静置 30 秒再正常开机生效",
                        "This writes 0x0000 back to volatile RAM selector 0x9340 and verifies read-back (EEPROM untouched).\n\n"
                                + "• Unplug and replug USB afterward to restore normal USB\n"
                                + "• If you just flashed the base, remove the battery for 30s before normal boot"),
                L.t("取消", "Cancel"), L.t("关闭串口", "Close Serial"), false,
                () -> ensurePermAndRun(snap.primary(), PendingAction.CLOSE_SERIAL));
    }

    private void doSerialProbe() {
        final CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        runSerialJob(L.t("检测连接与串口状态", "Probe USB & Serial"), () -> {
            SerialOps.Report r = SerialOps.probe(mgr, snap, this::log, () -> cancel, handleHook);
            applySerialReport(r);
        });
    }

    private void doOpenSerial() {
        final CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        runSerialJob(L.t("打开串口（9340=1）", "Enable Serial (9340=1)"), () -> {
            SerialOps.Report r = SerialOps.openSerial(mgr, snap, this::log, () -> cancel, handleHook);
            applySerialReport(r);
        });
    }

    private void doCloseSerial() {
        final CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        runSerialJob(L.t("关闭串口（9340=0）", "Disable Serial (9340=0)"), () -> {
            SerialOps.Report r = SerialOps.closeSerial(mgr, snap, this::log, () -> cancel, handleHook);
            applySerialReport(r);
        });
    }

    private void applySerialReport(SerialOps.Report r) {
        if (r.selector9340 >= 0) {
            lastSelector = r.selector9340;
            savedSelector = r.selector9340;
        }
        if (r.modelInfo != null && !r.modelInfo.isEmpty()) {
            lastModel = r.modelInfo;
            savedModel = r.modelInfo;
        }
        if (r.status == SerialOps.ActionStatus.NEED_REPLUG_TO_CONSOLE) {
            replugGoal = ReplugGoal.TO_CONSOLE;
        } else if (r.status == SerialOps.ActionStatus.NEED_REPLUG_TO_NORMAL) {
            replugGoal = ReplugGoal.TO_NORMAL;
        } else {
            replugGoal = ReplugGoal.NONE;
        }
        log(r.message);
        main.post(() -> {
            if (logPanel != null) {
                String st = r.status == SerialOps.ActionStatus.CONSOLE_READY ? L.t("串口已就绪", "Serial Ready")
                        : r.status == SerialOps.ActionStatus.NEED_REPLUG_TO_CONSOLE ? L.t("请拔插 USB 进串口", "Replug USB -> Serial")
                        : r.status == SerialOps.ActionStatus.NEED_REPLUG_TO_NORMAL ? L.t("请拔插 USB 恢复", "Replug USB -> Normal")
                        : L.t("正常 USB", "Normal USB");
                logPanel.setState(st, false);
            }
            refreshUi();
        });
    }

    // ------------------------------------------------------------ 底座刷写动作（需 Plan + 串口） ---

    private interface FlashJob {
        void run(Engine engine) throws Exception;
    }

    private void requestFlashAction(PendingAction action) {
        if (plan == null) {
            log(L.t("✘ 底座载荷未加载，无法执行刷写：", "✘ Base payload not loaded: ") + loadError);
            toast(L.t("底座载荷未加载", "Payload not loaded"));
            return;
        }
        CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        if (snap.mode != CameraUsb.Mode.CONSOLE) {
            if (snap.mode == CameraUsb.Mode.SERVICE) {
                log(L.t("✘ 当前在服务模式（04DA:2370），请先在「连接」页点「打开串口」，再保持开机拔插 USB 线",
                        "✘ Camera is in Service Mode (04DA:2370). Tap Enable Serial on Connect tab, then replug USB while powered ON."));
                toast(L.t("请先打开串口并拔插 USB 线", "Enable Serial & replug USB first"));
            } else {
                log(L.t("✘ 未检测到串口控制台（04DA:FFFE）", "✘ CDC serial console (04DA:FFFE) not detected"));
                toast(L.t("未检测到串口（04DA:FFFE）", "Serial console (04DA:FFFE) not found"));
            }
            return;
        }
        ensurePermAndRun(snap.console, action);
    }

    private void runFlashJob(String title, FlashJob job) {
        if (plan == null) {
            log(L.t("✘ 底座载荷未加载：", "✘ Payload not loaded: ") + loadError);
            return;
        }
        CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        if (snap.mode != CameraUsb.Mode.CONSOLE || snap.console == null) {
            log(L.t("✘ 未检测到串口控制台（04DA:FFFE）", "✘ CDC serial console (04DA:FFFE) not detected"));
            return;
        }
        final UsbDevice consoleDev = snap.console;
        runSerialJob(title, () -> {
            ConsoleLink link = new ConsoleLink(mgr, consoleDev);
            activeConsole = link;
            try {
                ConsoleProbe.Handshake hs = ConsoleProbe.openAndHandshake(link, 12000, this::log, () -> cancel);
                if (!hs.isS9 || !hs.isFw0210) {
                    throw new IOException(L.t(
                            "机型/固件闸门不通过：未识别到 DC-S9 FW 0210（" + Engine.brief(hs.versionRaw) + "）",
                            "Model/firmware gate failed: expected DC-S9 FW 0210 (got: " + Engine.brief(hs.versionRaw) + ")"));
                }
                lastSelector = 1;
                savedSelector = 1;
                Engine.Log engineLog = msg -> {
                    log(msg);
                    if (msg.contains("State ")) {
                        Matcher m = STATE_LOG_RE.matcher(msg);
                        if (m.find()) {
                            int st = Integer.parseInt(m.group(1));
                            lastFlashStateNum = st;
                            savedFlashState = st;
                            main.post(this::refreshFlashCard);
                        }
                    }
                };
                Engine engine = new Engine(this, plan, link, engineLog);
                job.run(engine);
            } finally {
                link.close();
                activeConsole = null;
            }
        });
    }

    private void doFlashProbe() {
        runFlashJob(L.t("只读探测 Flash 状态", "Probe Flash State (Read-Only)"), engine -> {
            int st = engine.probeState();
            lastFlashStateNum = st >= 0 ? st : -2;
            savedFlashState = lastFlashStateNum;
            String txt = st >= 0 ? ("State " + st) : L.t("不可识别（未匹配 0..8）", "Unrecognized (not State 0..8)");
            log(L.t("探查结果 → Flash 状态：", "Probe result -> Flash state: ") + txt);
            main.post(this::refreshUi);
        });
    }

    private void doFlashBackup() {
        runFlashJob(L.t("只读备份七个白名单扇区", "Backup 7 Whitelisted Sectors"), engine -> {
            int n = engine.backupOnly();
            log(L.t("备份完成：本次新备份 " + n + " 个扇区 → " + engine.backupDir.getAbsolutePath(),
                    "Backup complete: " + n + " new sector(s) saved -> " + engine.backupDir.getAbsolutePath()));
        });
    }

    private void onClickInstall() {
        if (plan == null) {
            log(L.t("✘ 底座载荷未加载：", "✘ Payload not loaded: ") + loadError);
            return;
        }
        ui.showDialog(
                R.drawable.ic_m3_bolt, R.color.md_on_primary_container, R.color.md_primary_container,
                L.t("刷入底座 → State 8", "Flash Base -> State 8"),
                L.t("请确认相机为 LUMIX DC-S9（FW 0210）且已进入串口模式（04DA:FFFE）。\n\n"
                                + "• 写前自动备份七个白名单扇区\n"
                                + "• 每步写后整页回读 + 三块持久区 FNV 复核\n"
                                + "• 完成后请点「关闭串口」，再拆电池静置 30 秒重新开机生效",
                        "Confirm camera is LUMIX DC-S9 (FW 0210) in CDC serial mode (04DA:FFFE).\n\n"
                                + "• Auto-backs up all 7 whitelisted sectors before writing\n"
                                + "• Full page read-back + 3-block FNV verification after every step\n"
                                + "• Afterward, close serial and remove the battery for 30s before booting"),
                L.t("取消", "Cancel"), L.t("开始刷入", "Flash Base"), false,
                () -> requestFlashAction(PendingAction.FLASH_INSTALL));
    }

    private void doFlashInstall() {
        runFlashJob(L.t("刷入底座（0→8）", "Flash Base (0 -> 8)"), engine -> {
            Engine.Result r = engine.install();
            lastFlashStateNum = r.stateAfter;
            savedFlashState = r.stateAfter;
            String msg = "State " + r.stateBefore + " → " + r.stateAfter
                    + L.t("（" + r.stepsDone + " 步）", " (" + r.stepsDone + " steps)");
            log(L.t("刷入完成：", "Flash complete: ") + msg);
            log(L.t("重要：请切回「连接」页点「关闭串口（9340=0）」，然后拆电池静置 30 秒再正常开机生效。",
                    "Important: switch to Connect tab, tap Disable Serial (9340=0), then remove battery for 30s before normal boot."));
            main.post(this::refreshUi);
        });
    }

    private void onClickUninstall() {
        if (plan == null) {
            log(L.t("✘ 底座载荷未加载：", "✘ Payload not loaded: ") + loadError);
            return;
        }
        ui.showDialog(
                R.drawable.ic_m3_restore, R.color.md_on_error_container, R.color.md_error_container,
                L.t("还原原厂 → State 0", "Restore Stock -> State 0"),
                L.t("确认把七个白名单扇区逐步回退至原厂 State 0？\n\n"
                                + "• 若当前为 State 8，先执行 revert-1 回到 State 7，再逐级 restore\n"
                                + "• 每步写后整页回读并校验整块 FNV 指纹",
                        "Roll back all 7 whitelisted sectors step-by-step to factory State 0?\n\n"
                                + "• From State 8, runs revert-1 -> State 7, then restore steps -> State 0\n"
                                + "• Full page read-back + block FNV verification at every step"),
                L.t("取消", "Cancel"), L.t("开始还原", "Restore Stock"), true,
                () -> requestFlashAction(PendingAction.FLASH_UNINSTALL));
    }

    private void doFlashUninstall() {
        runFlashJob(L.t("还原原厂（n→0）", "Restore Stock (n -> 0)"), engine -> {
            Engine.Result r = engine.uninstall();
            lastFlashStateNum = r.stateAfter;
            savedFlashState = r.stateAfter;
            String msg = "State " + r.stateBefore + " → " + r.stateAfter
                    + L.t("（" + r.stepsDone + " 步）", " (" + r.stepsDone + " steps)");
            log(L.t("还原完成：", "Restore complete: ") + msg);
            log(L.t("提示：如需正常使用相机，请切回「连接」页点「关闭串口（9340=0）」并拔插 USB 线。",
                    "Tip: switch to Connect tab, tap Disable Serial (9340=0), and replug USB to resume normal use."));
            main.post(this::refreshUi);
        });
    }

    // ------------------------------------------------------------ UI 状态同步 ---

    private void refreshUi() {
        if (mgr == null || connHeroTitle == null) return;
        CameraUsb.Snapshot snap = CameraUsb.inspect(mgr);
        UsbDevice primary = snap.primary();
        boolean hasPerm = primary != null && mgr.hasPermission(primary);
        boolean inServiceOrConsole = (snap.mode == CameraUsb.Mode.SERVICE || snap.mode == CameraUsb.Mode.CONSOLE);
        boolean inConsole = (snap.mode == CameraUsb.Mode.CONSOLE);
        boolean planOk = (plan != null);

        // ---- 1. Top App Bar 胶囊状态 ----
        switch (snap.mode) {
            case SERVICE:
                ui.styleChip(topStatusChip, L.t("服务模式", "Service"), R.color.md_warning_container, R.color.md_on_warning_container);
                break;
            case CONSOLE:
                ui.styleChip(topStatusChip, L.t("串口就绪", "Serial OK"), R.color.md_tertiary_container, R.color.md_on_tertiary_container);
                break;
            case NORMAL:
                ui.styleChip(topStatusChip, L.t("正常 USB", "Normal"), R.color.md_primary_container, R.color.md_on_primary_container);
                break;
            default:
                ui.styleChip(topStatusChip, L.t("未连接", "Idle"), R.color.md_surface_container_high, R.color.md_on_surface_variant);
                break;
        }

        // ---- 2. 连接页 Hero Card 与引导状态 ----
        int heroBg, badgeBg, badgeTint, heroIconRes, guideIconRes, guideBg, guideFg;
        String heroTitle, heroSub, guideMsg;

        switch (snap.mode) {
            case SERVICE:
                heroBg = R.color.md_warning_container;
                badgeBg = R.color.md_warning;
                badgeTint = R.color.md_on_primary;
                heroIconRes = R.drawable.ic_m3_usb;
                heroTitle = L.t("已进入服务模式", "Service Mode Active");
                heroSub = "04DA:2370 · " + (hasPerm ? L.t("USB 已授权", "USB Authorized") : L.t("等待授权", "Permission Needed"));
                if (!hasPerm) {
                    guideIconRes = R.drawable.ic_m3_key;
                    guideBg = R.color.md_surface_container_lowest;
                    guideFg = R.color.md_on_surface;
                    guideMsg = L.t("请先点击下方「授予 USB 权限」，在系统弹窗中允许访问相机。",
                            "Tap Grant USB Permission below and accept the Android system prompt.");
                } else if (replugGoal == ReplugGoal.TO_CONSOLE || lastSelector == 1) {
                    guideIconRes = R.drawable.ic_m3_warning;
                    guideBg = R.color.md_surface_container_lowest;
                    guideFg = R.color.md_primary;
                    guideMsg = L.t("串口开关已开（9340=1）！请保持相机开机，拔下 USB 线再重新插上。",
                            "Serial enabled (9340=1)! Keep camera powered ON, then unplug and replug USB.");
                } else if (replugGoal == ReplugGoal.TO_NORMAL) {
                    guideIconRes = R.drawable.ic_m3_check_circle;
                    guideBg = R.color.md_surface_container_lowest;
                    guideFg = R.color.md_tertiary;
                    guideMsg = L.t("串口开关已关（9340=0）！拔下 USB 线再重新插上即可恢复正常连接。",
                            "Serial disabled (9340=0)! Unplug and replug USB to return to normal mode.");
                } else {
                    guideIconRes = R.drawable.ic_m3_arrow_forward;
                    guideBg = R.color.md_surface_container_lowest;
                    guideFg = R.color.md_on_surface;
                    guideMsg = L.t("下一步：点下方「打开串口」写入 9340=1，或点「关闭串口」归零恢复正常 USB。",
                            "Next: tap Enable Serial (writes 9340=1) or Disable Serial to restore normal USB.");
                }
                break;
            case CONSOLE:
                heroBg = R.color.md_tertiary_container;
                badgeBg = R.color.md_tertiary;
                badgeTint = R.color.md_on_tertiary;
                heroIconRes = R.drawable.ic_m3_terminal;
                heroTitle = L.t("CDC 串口已就绪", "CDC Serial Ready");
                heroSub = "04DA:FFFE · " + (lastModel.isEmpty()
                        ? (hasPerm ? L.t("已授权", "Authorized") : L.t("等待授权", "Permission Needed"))
                        : lastModel);
                if (!hasPerm) {
                    guideIconRes = R.drawable.ic_m3_key;
                    guideBg = R.color.md_surface_container_lowest;
                    guideFg = R.color.md_on_surface;
                    guideMsg = L.t("请先点击下方「授予 USB 权限」，授权后即可与串口通信。",
                            "Tap Grant USB Permission below to communicate with the serial console.");
                } else if (replugGoal == ReplugGoal.TO_NORMAL || lastSelector == 0) {
                    guideIconRes = R.drawable.ic_m3_check_circle;
                    guideBg = R.color.md_surface_container_lowest;
                    guideFg = R.color.md_tertiary;
                    guideMsg = L.t("9340 已归零！拔下 USB 线再重新插上，即可恢复正常 USB 连接。",
                            "9340 cleared to 0! Unplug and replug USB to restore normal camera USB.");
                } else {
                    guideIconRes = R.drawable.ic_m3_check_circle;
                    guideBg = R.color.md_surface_container_lowest;
                    guideFg = R.color.md_tertiary;
                    guideMsg = L.t("串口通信就绪！可前往「底座」页探测与刷入；完成后点「关闭串口」恢复正常连接。",
                            "Serial ready! Switch to the Base tab to probe/flash, then tap Disable Serial when done.");
                }
                break;
            case NORMAL:
                heroBg = R.color.md_primary_container;
                badgeBg = R.color.md_primary;
                badgeTint = R.color.md_on_primary;
                heroIconRes = R.drawable.ic_m3_check_circle;
                heroTitle = L.t("正常 USB 已连接", "Normal USB Connected");
                heroSub = CameraUsb.formatId(snap.normal) + L.t(" · 常规相机模式", " · Standard Camera Mode");
                guideIconRes = R.drawable.ic_m3_check_circle;
                guideBg = R.color.md_surface_container_lowest;
                guideFg = R.color.md_on_surface;
                guideMsg = L.t("当前处于正常 USB 模式，可直接正常使用。如需进串口，请关机按住三键重新开机。",
                        "Camera is in standard USB mode. To enter Service Mode, power off and boot holding the 3-key combo.");
                break;
            default:
                heroBg = R.color.md_surface_container_low;
                badgeBg = R.color.md_surface_container_high;
                badgeTint = R.color.md_on_surface_variant;
                heroIconRes = R.drawable.ic_m3_camera;
                heroTitle = L.t("等待连接相机", "Waiting for Camera");
                heroSub = "LUMIX DC-S9 · USB OTG";
                guideBg = R.color.md_surface_container_lowest;
                if (replugGoal == ReplugGoal.TO_CONSOLE) {
                    guideIconRes = R.drawable.ic_m3_usb;
                    guideFg = R.color.md_primary;
                    guideMsg = L.t("正在等待重新插线…保持相机开机，把 USB 线插回手机即可自动识别串口（04DA:FFFE）。",
                            "Waiting for USB replug... Keep camera ON and reconnect USB for 04DA:FFFE serial.");
                } else if (replugGoal == ReplugGoal.TO_NORMAL) {
                    guideIconRes = R.drawable.ic_m3_usb;
                    guideFg = R.color.md_tertiary;
                    guideMsg = L.t("正在等待重新插线…把 USB 线插回手机即可恢复正常 USB 连接。",
                            "Waiting for USB replug... Reconnect USB to restore normal camera mode.");
                } else {
                    guideIconRes = R.drawable.ic_m3_camera;
                    guideFg = R.color.md_on_surface_variant;
                    guideMsg = L.t("请先将相机关机，按住【回放 + AF-ON + ↓】拨至开机，再用数据线连接手机。",
                            "Power off the camera, hold [Playback + AF-ON + Down], switch ON, then connect USB OTG.");
                }
                break;
        }

        connHeroCard.setBackground(ui.rounded(ui.col(heroBg), 0, 0, 28));
        connHeroBadge.setBackground(ui.rounded(ui.col(badgeBg), 0, 0, 999f));
        connHeroIcon.setImageResource(heroIconRes);
        connHeroIcon.setColorFilter(ui.col(badgeTint), PorterDuff.Mode.SRC_IN);
        connHeroTitle.setText(heroTitle);
        connHeroSub.setText(heroSub);

        if (snap.mode == CameraUsb.Mode.NONE) {
            ui.styleChip(chipPerm, L.t("USB：未插入", "USB: None"), R.color.md_surface_container_lowest, R.color.md_on_surface_variant);
        } else if (hasPerm) {
            ui.styleChip(chipPerm, L.t("USB：已授权", "USB: Granted"), R.color.md_surface_container_lowest, R.color.md_tertiary);
        } else {
            ui.styleChip(chipPerm, L.t("USB：待授权", "USB: Pending"), R.color.md_error_container, R.color.md_on_error_container);
        }

        if (lastSelector == 1) {
            ui.styleChip(chipSelector, L.t("9340：0x0001 (开)", "9340: 0x0001 (ON)"), R.color.md_surface_container_lowest, R.color.md_tertiary);
        } else if (lastSelector == 0) {
            ui.styleChip(chipSelector, L.t("9340：0x0000 (关)", "9340: 0x0000 (OFF)"), R.color.md_surface_container_lowest, R.color.md_primary);
        } else {
            ui.styleChip(chipSelector, L.t("9340：未读取", "9340: Unread"), R.color.md_surface_container_lowest, R.color.md_on_surface_variant);
        }

        connGuideBox.setBackground(ui.rounded(ui.col(guideBg), 0, 0, 16));
        connGuideIcon.setImageResource(guideIconRes);
        connGuideIcon.setColorFilter(ui.col(guideFg), PorterDuff.Mode.SRC_IN);
        connGuideText.setText(guideMsg);
        connGuideText.setTextColor(ui.col(guideFg));

        btnGrantPerm.setVisibility(inServiceOrConsole && !hasPerm ? View.VISIBLE : View.GONE);
        btnGrantPerm.setEnabled(!busy);

        int activeNode = snap.mode == CameraUsb.Mode.SERVICE ? StateViews.UsbFlowView.NODE_SERVICE
                : snap.mode == CameraUsb.Mode.CONSOLE ? StateViews.UsbFlowView.NODE_CONSOLE
                : snap.mode == CameraUsb.Mode.NORMAL ? StateViews.UsbFlowView.NODE_NORMAL
                : StateViews.UsbFlowView.NODE_NONE;
        int targetNode = replugGoal == ReplugGoal.TO_CONSOLE ? StateViews.UsbFlowView.NODE_CONSOLE
                : replugGoal == ReplugGoal.TO_NORMAL ? StateViews.UsbFlowView.NODE_NORMAL
                : StateViews.UsbFlowView.NODE_NONE;
        usbFlowView.setNodes(activeNode, targetNode);

        updateStepBadges(snap.mode);

        btnOpenSerial.setEnabled(!busy && inServiceOrConsole);
        btnCloseSerial.setEnabled(!busy && inServiceOrConsole);
        btnProbeConn.setEnabled(!busy);

        btnFlashProbe.setEnabled(!busy && inConsole && planOk);
        btnFlashBackup.setEnabled(!busy && inConsole && planOk);
        btnFlashInstall.setEnabled(!busy && inConsole && planOk);
        btnFlashUninstall.setEnabled(!busy && inConsole && planOk);
        flashNeedConsoleBox.setVisibility(inConsole ? View.GONE : View.VISIBLE);

        refreshFlashCard();
    }

    private void updateStepBadges(CameraUsb.Mode mode) {
        int currentStep;
        if (mode == CameraUsb.Mode.NORMAL && lastFlashStateNum == 8) {
            currentStep = 4;
        } else if (mode == CameraUsb.Mode.CONSOLE) {
            currentStep = (lastFlashStateNum == 8) ? 3 : 2;
        } else if (mode == CameraUsb.Mode.SERVICE) {
            currentStep = 1;
        } else {
            currentStep = (replugGoal == ReplugGoal.TO_CONSOLE) ? 1
                    : (replugGoal == ReplugGoal.TO_NORMAL) ? 3 : 0;
        }

        for (int i = 0; i < 4; i++) {
            TextView b = stepBadges[i];
            if (b == null) continue;
            if (i < currentStep) {
                b.setText("✓");
                b.setTextColor(ui.col(R.color.md_on_tertiary));
                b.setBackground(ui.rounded(ui.col(R.color.md_tertiary), 0, 0, 999f));
            } else if (i == currentStep) {
                b.setText(String.valueOf(i + 1));
                b.setTextColor(ui.col(R.color.md_on_primary));
                b.setBackground(ui.rounded(ui.col(R.color.md_primary), 0, 0, 999f));
            } else {
                b.setText(String.valueOf(i + 1));
                b.setTextColor(ui.col(R.color.md_on_surface_variant));
                b.setBackground(ui.rounded(ui.col(R.color.md_surface_container_high), 0, 0, 999f));
            }
        }
    }

    private void refreshFlashCard() {
        if (flashHeroTitle == null) return;
        flashTrackView.setState(lastFlashStateNum >= 0 ? lastFlashStateNum : -1);

        if (lastFlashStateNum == 8) {
            flashHeroCard.setBackground(ui.rounded(ui.col(R.color.md_tertiary_container), 0, 0, 28));
            flashHeroBadge.setBackground(ui.rounded(ui.col(R.color.md_tertiary), 0, 0, 999f));
            flashHeroIcon.setImageResource(R.drawable.ic_m3_check_circle);
            flashHeroIcon.setColorFilter(ui.col(R.color.md_on_tertiary), PorterDuff.Mode.SRC_IN);
            flashHeroTitle.setText(L.t("State 8 · 底座已就绪", "State 8 · Base Ready"));
            flashHeroSub.setText(L.t("持久化底座已完整写入并校验通过", "Persistent State 8 base verified on camera"));
        } else if (lastFlashStateNum == 0) {
            flashHeroCard.setBackground(ui.rounded(ui.col(R.color.md_primary_container), 0, 0, 28));
            flashHeroBadge.setBackground(ui.rounded(ui.col(R.color.md_primary), 0, 0, 999f));
            flashHeroIcon.setImageResource(R.drawable.ic_m3_memory);
            flashHeroIcon.setColorFilter(ui.col(R.color.md_on_primary), PorterDuff.Mode.SRC_IN);
            flashHeroTitle.setText(L.t("State 0 · 原厂状态", "State 0 · Stock Firmware"));
            flashHeroSub.setText(L.t("七个白名单扇区与原厂指纹一致，可刷入底座", "All 7 whitelisted sectors match stock; ready to flash"));
        } else if (lastFlashStateNum > 0) {
            flashHeroCard.setBackground(ui.rounded(ui.col(R.color.md_warning_container), 0, 0, 28));
            flashHeroBadge.setBackground(ui.rounded(ui.col(R.color.md_warning), 0, 0, 999f));
            flashHeroIcon.setImageResource(R.drawable.ic_m3_memory);
            flashHeroIcon.setColorFilter(ui.col(R.color.md_on_primary), PorterDuff.Mode.SRC_IN);
            flashHeroTitle.setText(L.t("State " + lastFlashStateNum + " · 中间状态", "State " + lastFlashStateNum + " · Partial"));
            flashHeroSub.setText(L.t("可继续推进至 State 8 或还原至原厂 State 0", "Resume flashing to State 8 or roll back to State 0"));
        } else if (lastFlashStateNum == -2) {
            flashHeroCard.setBackground(ui.rounded(ui.col(R.color.md_error_container), 0, 0, 28));
            flashHeroBadge.setBackground(ui.rounded(ui.col(R.color.md_error), 0, 0, 999f));
            flashHeroIcon.setImageResource(R.drawable.ic_m3_warning);
            flashHeroIcon.setColorFilter(ui.col(R.color.md_on_error), PorterDuff.Mode.SRC_IN);
            flashHeroTitle.setText(L.t("状态不可识别", "Unrecognized State"));
            flashHeroSub.setText(L.t("未匹配 State 0..8 任一指纹，安全闸门已拒绝盲写", "FNV triplet does not match State 0..8; writes blocked"));
        } else {
            flashHeroCard.setBackground(ui.rounded(ui.col(R.color.md_surface_container_low), 0, 0, 28));
            flashHeroBadge.setBackground(ui.rounded(ui.col(R.color.md_surface_container_high), 0, 0, 999f));
            flashHeroIcon.setImageResource(R.drawable.ic_m3_memory);
            flashHeroIcon.setColorFilter(ui.col(R.color.md_on_surface_variant), PorterDuff.Mode.SRC_IN);
            flashHeroTitle.setText(L.t("Flash 状态未探测", "Flash State Unknown"));
            flashHeroSub.setText(L.t("连接串口后点下方「探测状态」读取三块 FNV 指纹", "Connect serial console and tap Probe State to read FNV fingerprints"));
        }

        if (plan != null) {
            ui.styleChip(flashPlanChip,
                    L.t("lv-plan/1 · " + plan.install.size() + " 步已校验", "lv-plan/1 · " + plan.install.size() + " steps verified"),
                    R.color.md_surface_container_lowest, R.color.md_tertiary);
        } else {
            ui.styleChip(flashPlanChip, L.t("载荷加载异常", "Payload Error"), R.color.md_error_container, R.color.md_on_error_container);
        }
    }

    private void showLiveBar(String message, boolean isBusy) {
        if (liveBar == null) return;
        liveText.setText(message);
        liveCancelBtn.setVisibility(isBusy ? View.VISIBLE : View.GONE);
        liveLogBtn.setVisibility(isBusy ? View.GONE : View.VISIBLE);
        boolean onLogTab = (navBar != null && navBar.current() == 2);
        liveBar.setVisibility(onLogTab ? View.GONE : View.VISIBLE);
    }

    // ------------------------------------------------------------ 日志与剪贴板 ---

    private void log(String s) {
        final String line = ts.format(new Date()) + "  " + s + "\n";
        synchronized (SESSION_LOG) {
            SESSION_LOG.append(line);
        }
        appendFile(line);
        main.post(() -> {
            if (logPanel != null) logPanel.append(line);
            if (busy && liveText != null) {
                liveText.setText(s);
            }
        });
    }

    private void appendFile(String line) {
        try (FileWriter w = new FileWriter(logFile, true)) {
            w.write(line);
        } catch (IOException ignored) { }
    }

    private void clearLog() {
        synchronized (SESSION_LOG) {
            SESSION_LOG.setLength(0);
        }
        if (logPanel != null) logPanel.clear();
        log(L.t("日志已清空", "Log cleared")
                + (plan == null ? (L.t("（底座载荷异常：", " (payload error: ") + loadError + ")") : ""));
        toast(L.t("日志已清空", "Log cleared"));
    }

    private void copyLog() {
        String s;
        synchronized (SESSION_LOG) {
            s = SESSION_LOG.toString();
        }
        copyText("lvflasher", s, L.t("已复制日志（" + s.length() + " 字符）", "Copied log (" + s.length() + " chars)"));
    }

    private void copyText(String label, String text, String okToast) {
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) {
            cm.setPrimaryClip(ClipData.newPlainText(label, text));
            toast(okToast);
        }
    }

    private void toast(String msg) {
        main.post(() -> Toast.makeText(this, msg, Toast.LENGTH_SHORT).show());
    }

    private void toggleLanguage() {
        if (busy) {
            toast(L.t("任务运行中，请稍后切换语言", "Finish current task before switching language"));
            return;
        }
        savedTab = navBar != null ? navBar.current() : 0;
        L.toggle(this);
        recreate();
    }

    private void showHelpDialog() {
        ui.showDialog(
                R.drawable.ic_m3_help, R.color.md_on_primary_container, R.color.md_primary_container,
                L.t("使用说明与安全原则", "Guide & Safety Rules"),
                L.t("1. 进服务模式：关机状态下按住【回放 + AF-ON + ↓】不放并拨至开机，再插入 USB 线（识别为 04DA:2370）。\n\n"
                                + "2. 打开串口：写入 RAM 开关 9340=1（不触碰 EEPROM），随后保持相机开机拔插一次 USB 线，即可切换为 CDC 串口 04DA:FFFE。\n\n"
                                + "3. 底座刷写：仅读写 7 个白名单扇区，每次写前自动备份，写后逐字节回读并校验三块 FNV 指纹。\n\n"
                                + "4. 恢复正常 USB：点击「关闭串口」将 9340 写回 0 并拔插 USB 线；若刚刷入底座，请先拆电池静置 30 秒再正常开机。",
                        "1. Service Mode: power OFF, hold [Playback + AF-ON + Down], switch ON, and connect USB OTG (enumerates as 04DA:2370).\n\n"
                                + "2. Enable Serial: writes RAM selector 9340=1 (EEPROM untouched). Keep camera ON and replug USB to enumerate CDC serial 04DA:FFFE.\n\n"
                                + "3. Flash Base: only touches 7 whitelisted sectors with pre-write backup, full byte read-back, and 3-block FNV verification.\n\n"
                                + "4. Restore Normal USB: tap Disable Serial (9340=0) and replug USB. After flashing State 8, remove battery for 30s before normal boot."),
                null, L.t("知道了", "Got it"), false, null);
    }

    // ------------------------------------------------------------ M3 主界面构建 ---

    private void buildUi() {
        ui = new Ui(this);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(ui.col(R.color.md_surface));

        root.addView(buildTopBar());

        topProgress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        topProgress.setIndeterminate(true);
        topProgress.setIndeterminateTintList(ColorStateList.valueOf(ui.col(R.color.md_primary)));
        topProgress.setProgressTintList(ColorStateList.valueOf(ui.col(R.color.md_primary)));
        topProgress.setProgressBackgroundTintList(ColorStateList.valueOf(ui.col(R.color.md_primary_container)));
        topProgress.setVisibility(View.INVISIBLE);
        root.addView(topProgress, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ui.dp(3.5f)));

        FrameLayout host = new FrameLayout(this);
        pages = new View[]{
                buildConnectPage(),
                buildFlashPage(),
                buildLogPage()
        };
        for (int i = 0; i < pages.length; i++) {
            pages[i].setVisibility(i == 0 ? View.VISIBLE : View.GONE);
            host.addView(pages[i], new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        root.addView(host, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        root.addView(buildLiveBar());

        navBar = new M3NavBar(this, ui,
                new int[]{R.drawable.ic_m3_usb, R.drawable.ic_m3_memory, R.drawable.ic_m3_log},
                new String[]{L.t("连接", "Connect"), L.t("底座", "Base"), L.t("日志", "Logs")},
                this::switchTab);
        root.addView(navBar.root, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        setContentView(root);
    }

    private void switchTab(int idx) {
        savedTab = idx;
        if (pages == null) return;
        for (int i = 0; i < pages.length; i++) {
            pages[i].setVisibility(i == idx ? View.VISIBLE : View.GONE);
        }
        if (idx == 2) {
            navBar.setBadge(2, false, 0);
            if (liveBar != null) liveBar.setVisibility(View.GONE);
        } else if (busy && liveBar != null) {
            liveBar.setVisibility(View.VISIBLE);
        }
    }

    private View buildTopBar() {
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setBackgroundColor(ui.col(R.color.md_surface));
        bar.setMinimumHeight(ui.dp(60));
        bar.setPadding(ui.dp(16), ui.dp(8), ui.dp(10), ui.dp(8));

        ImageView logo = new ImageView(this);
        logo.setImageResource(R.drawable.ic_launcher);
        logo.setClipToOutline(true);
        logo.setBackground(ui.rounded(ui.col(R.color.md_primary), 0, 0, 10));
        LinearLayout.LayoutParams llp = new LinearLayout.LayoutParams(ui.dp(32), ui.dp(32));
        llp.rightMargin = ui.dp(10);
        bar.addView(logo, llp);

        TextView title = ui.titleLarge("Latent Venus");
        bar.addView(title);

        bar.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1f));

        topStatusChip = ui.statusChip(L.t("未连接", "Idle"), R.color.md_surface_container_high, R.color.md_on_surface_variant);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        clp.rightMargin = ui.dp(6);
        bar.addView(topStatusChip, clp);

        // 中/EN 一键语言切换胶囊
        TextView langChip = ui.text(L.isZh() ? "EN" : "中", 12, R.color.md_primary, ui.fontMedium);
        langChip.setGravity(Gravity.CENTER);
        langChip.setPadding(ui.dp(10), ui.dp(5), ui.dp(10), ui.dp(5));
        langChip.setClickable(true);
        langChip.setFocusable(true);
        langChip.setContentDescription("Switch language");
        langChip.setBackground(ui.rippleRounded(
                ui.col(R.color.md_surface_container_lowest),
                ui.col(R.color.md_disabled_container),
                ui.col(R.color.md_outline_variant), 1f, 999f, ui.col(R.color.md_ripple_dark)));
        langChip.setOnClickListener(v -> toggleLanguage());
        LinearLayout.LayoutParams langLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        langLp.rightMargin = ui.dp(2);
        bar.addView(langChip, langLp);

        bar.addView(ui.iconButton(R.drawable.ic_m3_refresh, L.t("检测刷新", "Refresh"), R.color.md_on_surface_variant,
                v -> onClickProbe()));
        bar.addView(ui.iconButton(R.drawable.ic_m3_help, L.t("使用说明", "Help"), R.color.md_on_surface_variant,
                v -> showHelpDialog()));
        return bar;
    }

    private View buildLiveBar() {
        liveBar = new LinearLayout(this);
        liveBar.setOrientation(LinearLayout.HORIZONTAL);
        liveBar.setGravity(Gravity.CENTER_VERTICAL);
        liveBar.setBackgroundColor(ui.col(R.color.md_surface_container_high));
        liveBar.setPadding(ui.dp(16), ui.dp(8), ui.dp(12), ui.dp(8));
        liveBar.setVisibility(View.GONE);

        liveText = ui.text("", 12.5f, R.color.md_on_surface, ui.fontMedium);
        liveText.setSingleLine(true);
        liveText.setEllipsize(TextUtils.TruncateAt.END);
        liveBar.addView(liveText, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        liveCancelBtn = ui.textPillButton(L.t("取消", "Cancel"), R.color.md_error, v -> {
            cancel = true;
            log(L.t("正在取消…", "Cancelling..."));
            closeActiveHandles();
        });
        liveLogBtn = ui.textPillButton(L.t("查看日志", "Logs"), R.color.md_primary, v -> navBar.select(2, true));

        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        blp.leftMargin = ui.dp(8);
        liveBar.addView(liveCancelBtn, blp);
        liveBar.addView(liveLogBtn, blp);
        return liveBar;
    }

    // ------------------------------------------------------------ Tab 0：连接与串口 ---

    private View buildConnectPage() {
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(ui.dp(16), ui.dp(10), ui.dp(16), ui.dp(24));

        connHeroCard = ui.heroCard();

        LinearLayout heroTop = new LinearLayout(this);
        heroTop.setOrientation(LinearLayout.HORIZONTAL);
        heroTop.setGravity(Gravity.CENTER_VERTICAL);

        connHeroBadge = new FrameLayout(this);
        connHeroBadge.setBackground(ui.rounded(ui.col(R.color.md_surface_container_high), 0, 0, 999f));
        connHeroIcon = new ImageView(this);
        connHeroIcon.setImageResource(R.drawable.ic_m3_camera);
        FrameLayout.LayoutParams ilp = new FrameLayout.LayoutParams(ui.dp(24), ui.dp(24));
        ilp.gravity = Gravity.CENTER;
        connHeroBadge.addView(connHeroIcon, ilp);
        heroTop.addView(connHeroBadge, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));

        LinearLayout heroTexts = new LinearLayout(this);
        heroTexts.setOrientation(LinearLayout.VERTICAL);
        connHeroTitle = ui.headlineSmall(L.t("等待连接相机", "Waiting for Camera"));
        connHeroSub = ui.bodySmall("LUMIX DC-S9 · USB OTG");
        connHeroSub.setPadding(0, ui.dp(3), 0, 0);
        heroTexts.addView(connHeroTitle);
        heroTexts.addView(connHeroSub);
        LinearLayout.LayoutParams htlp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        htlp.leftMargin = ui.dp(14);
        heroTop.addView(heroTexts, htlp);
        connHeroCard.addView(heroTop);

        LinearLayout chipRow = new LinearLayout(this);
        chipRow.setOrientation(LinearLayout.HORIZONTAL);
        chipPerm = ui.statusChip(L.t("USB：未插入", "USB: None"), R.color.md_surface_container_lowest, R.color.md_on_surface_variant);
        chipSelector = ui.statusChip(L.t("9340：未读取", "9340: Unread"), R.color.md_surface_container_lowest, R.color.md_on_surface_variant);
        LinearLayout.LayoutParams c1lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        c1lp.rightMargin = ui.dp(8);
        chipRow.addView(chipPerm, c1lp);
        chipRow.addView(chipSelector);
        ui.addWithMargins(connHeroCard, chipRow, 0, 14, 0, 0);

        connGuideBox = new LinearLayout(this);
        connGuideBox.setOrientation(LinearLayout.HORIZONTAL);
        connGuideBox.setGravity(Gravity.CENTER_VERTICAL);
        connGuideBox.setPadding(ui.dp(14), ui.dp(12), ui.dp(14), ui.dp(12));
        connGuideBox.setBackground(ui.rounded(ui.col(R.color.md_surface_container_lowest), 0, 0, 16));

        connGuideIcon = new ImageView(this);
        connGuideIcon.setImageResource(R.drawable.ic_m3_camera);
        LinearLayout.LayoutParams gilp = new LinearLayout.LayoutParams(ui.dp(20), ui.dp(20));
        gilp.rightMargin = ui.dp(10);
        connGuideBox.addView(connGuideIcon, gilp);

        connGuideText = ui.bodyMedium(L.t("正在检测 USB 设备…", "Checking USB devices..."));
        connGuideBox.addView(connGuideText, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        ui.addWithMargins(connHeroCard, connGuideBox, 0, 14, 0, 0);

        btnGrantPerm = ui.filledButton(R.drawable.ic_m3_key, L.t("授予 USB 权限", "Grant USB Permission"), v -> requestAllPerms());
        btnGrantPerm.setVisibility(View.GONE);
        ui.addWithMargins(connHeroCard, btnGrantPerm, 0, 12, 0, 0);

        col.addView(connHeroCard);

        // ---- 串口开关控制卡片 ----
        col.addView(ui.sectionHeader(L.t("串口控制", "Serial Control")));
        LinearLayout serialCard = ui.filledCard();
        serialCard.addView(ui.cardHeader(
                R.drawable.ic_m3_terminal, R.color.md_on_primary_container, R.color.md_primary_container,
                L.t("RAM 串口开关（0x9340）", "RAM Serial Switch (0x9340)"),
                L.t("仅改写 RAM 选择子，不触碰相机 EEPROM", "Volatile RAM selector only — EEPROM untouched")));

        usbFlowView = new StateViews.UsbFlowView(this, ui);
        ui.addWithMargins(serialCard, usbFlowView, 0, 14, 0, 14);

        btnOpenSerial = ui.filledButton(R.drawable.ic_m3_terminal, L.t("打开串口", "Enable Serial"), v -> onClickOpenSerial());
        btnCloseSerial = ui.errorTonalButton(R.drawable.ic_m3_usb_off, L.t("关闭串口", "Disable Serial"), v -> onClickCloseSerial());
        serialCard.addView(ui.buttonPair(btnOpenSerial, btnCloseSerial));

        btnProbeConn = ui.outlinedButton(R.drawable.ic_m3_refresh, L.t("检测连接与 9340 状态", "Probe Connection & 9340"), v -> onClickProbe());
        ui.addWithMargins(serialCard, btnProbeConn, 0, 10, 0, 0);

        TextView serialNote = ui.bodySmall(L.t(
                "打开串口（9340=1）后保持开机拔插 USB 线即切换至 04DA:FFFE；关闭串口（9340=0）后拔插即恢复正常 USB。",
                "Enable Serial (9340=1) and replug USB while powered ON -> 04DA:FFFE. Disable Serial (9340=0) and replug -> Normal USB."));
        serialNote.setPadding(ui.dp(2), ui.dp(12), ui.dp(2), 0);
        serialCard.addView(serialNote);
        col.addView(serialCard);

        // ---- 交互式四步流程引导卡片 ----
        col.addView(ui.sectionHeader(L.t("操作步骤", "Step-by-Step Guide")));
        LinearLayout guideCard = ui.outlinedCard();

        guideCard.addView(buildStepRow(0,
                L.t("相机进入服务模式", "Enter Camera Service Mode"),
                L.t("关机按住以下三键不放并拨至开机，再用数据线连接手机：", "Power OFF, hold these 3 keys while switching ON, then plug USB:"),
                true));
        guideCard.addView(ui.divider());
        guideCard.addView(buildStepRow(1,
                L.t("打开串口（9340 = 1）", "Enable Serial (9340 = 1)"),
                L.t("点击上方「打开串口」，成功后保持开机拔插一次 USB 线。", "Tap Enable Serial above, then unplug and replug USB while powered ON."),
                false));
        guideCard.addView(ui.divider());
        guideCard.addView(buildStepRow(2,
                L.t("探测并刷入底座", "Probe & Flash State 8 Base"),
                L.t("切换到底部「底座」页，先只读探测，再刷入 State 8。", "Open the Base tab below, probe current state, then flash State 8."),
                false));
        guideCard.addView(ui.divider());
        guideCard.addView(buildStepRow(3,
                L.t("关闭串口恢复正常 USB", "Disable Serial & Restore USB"),
                L.t("点「关闭串口」（9340=0）并拔插 USB 线；若刚刷入底座，请先拆电池静置 30 秒再正常开机。",
                        "Tap Disable Serial (9340=0) and replug USB. After flashing State 8, remove battery for 30s before normal boot."),
                false));

        col.addView(guideCard);
        return wrapScroll(col);
    }

    private View buildStepRow(int idx, String title, String desc, boolean withKeycaps) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.TOP);

        TextView badge = ui.text(String.valueOf(idx + 1), 12, R.color.md_on_surface_variant, ui.fontMedium);
        badge.setGravity(Gravity.CENTER);
        badge.setBackground(ui.rounded(ui.col(R.color.md_surface_container_high), 0, 0, 999f));
        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(ui.dp(26), ui.dp(26));
        blp.topMargin = ui.dp(1);
        blp.rightMargin = ui.dp(12);
        row.addView(badge, blp);
        stepBadges[idx] = badge;

        LinearLayout body = new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        body.addView(ui.text(title, 14.5f, R.color.md_on_surface, ui.fontMedium));
        TextView d = ui.bodySmall(desc);
        d.setPadding(0, ui.dp(3), 0, 0);
        body.addView(d);

        if (withKeycaps) {
            LinearLayout keys = new LinearLayout(this);
            keys.setOrientation(LinearLayout.HORIZONTAL);
            keys.setGravity(Gravity.CENTER_VERTICAL);
            keys.addView(ui.keycap(L.t("回放", "Playback")));
            keys.addView(plusText());
            keys.addView(ui.keycap("AF-ON"));
            keys.addView(plusText());
            keys.addView(ui.keycap(L.t("↓ 方向下", "↓ Down")));
            ui.addWithMargins(body, keys, 0, 8, 0, 2);
        }

        row.addView(body, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        return row;
    }

    private TextView plusText() {
        TextView t = ui.text(" + ", 12, R.color.md_on_surface_variant, ui.fontMedium);
        t.setPadding(ui.dp(2), 0, ui.dp(2), 0);
        return t;
    }

    // ------------------------------------------------------------ Tab 1：底座刷写 ---

    private View buildFlashPage() {
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(ui.dp(16), ui.dp(10), ui.dp(16), ui.dp(24));

        flashHeroCard = ui.heroCard();

        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);

        flashHeroBadge = new FrameLayout(this);
        flashHeroBadge.setBackground(ui.rounded(ui.col(R.color.md_surface_container_high), 0, 0, 999f));
        flashHeroIcon = new ImageView(this);
        flashHeroIcon.setImageResource(R.drawable.ic_m3_memory);
        FrameLayout.LayoutParams ilp = new FrameLayout.LayoutParams(ui.dp(24), ui.dp(24));
        ilp.gravity = Gravity.CENTER;
        flashHeroBadge.addView(flashHeroIcon, ilp);
        top.addView(flashHeroBadge, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));

        LinearLayout texts = new LinearLayout(this);
        texts.setOrientation(LinearLayout.VERTICAL);
        flashHeroTitle = ui.headlineSmall(L.t("Flash 状态未探测", "Flash State Unknown"));
        flashHeroSub = ui.bodySmall(L.t("连接串口后读取三块持久区 FNV 指纹", "Connect serial console to read 3-block FNV fingerprints"));
        flashHeroSub.setPadding(0, ui.dp(3), 0, 0);
        texts.addView(flashHeroTitle);
        texts.addView(flashHeroSub);
        LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        tlp.leftMargin = ui.dp(14);
        top.addView(texts, tlp);
        flashHeroCard.addView(top);

        LinearLayout chipWrap = new LinearLayout(this);
        chipWrap.setOrientation(LinearLayout.HORIZONTAL);
        flashPlanChip = ui.statusChip("lv-plan/1", R.color.md_surface_container_lowest, R.color.md_tertiary);
        chipWrap.addView(flashPlanChip);
        ui.addWithMargins(flashHeroCard, chipWrap, 0, 12, 0, 0);

        flashTrackView = new StateViews.FlashTrackView(this, ui);
        ui.addWithMargins(flashHeroCard, flashTrackView, 0, 14, 0, 0);

        flashNeedConsoleBox = new LinearLayout(this);
        flashNeedConsoleBox.setOrientation(LinearLayout.HORIZONTAL);
        flashNeedConsoleBox.setGravity(Gravity.CENTER_VERTICAL);
        flashNeedConsoleBox.setPadding(ui.dp(14), ui.dp(10), ui.dp(10), ui.dp(10));
        flashNeedConsoleBox.setBackground(ui.rounded(ui.col(R.color.md_surface_container_lowest), 0, 0, 16));

        TextView needTv = ui.bodySmall(L.t(
                "需先在「连接」页打开串口（04DA:FFFE）才能执行底座操作。",
                "Enable CDC serial (04DA:FFFE) on the Connect tab first."));
        flashNeedConsoleBox.addView(needTv, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        Ui.PillButton goConn = ui.textPillButton(L.t("去连接", "Connect"), R.color.md_primary, v -> navBar.select(0, true));
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        glp.leftMargin = ui.dp(6);
        flashNeedConsoleBox.addView(goConn, glp);
        ui.addWithMargins(flashHeroCard, flashNeedConsoleBox, 0, 12, 0, 0);

        col.addView(flashHeroCard);

        // ---- 只读检查与备份卡片 ----
        col.addView(ui.sectionHeader(L.t("只读检查", "Read-Only Checks")));
        LinearLayout roCard = ui.filledCard();
        roCard.addView(ui.cardHeader(
                R.drawable.ic_m3_search, R.color.md_on_secondary_container, R.color.md_secondary_container,
                L.t("状态探测与安全备份", "State Probe & Sector Backup"),
                L.t("纯只读操作，不会改写相机 Flash", "Zero-write diagnostics and safety backup")));

        btnFlashProbe = ui.tonalButton(R.drawable.ic_m3_search, L.t("探测状态", "Probe State"), v -> requestFlashAction(PendingAction.FLASH_PROBE));
        btnFlashBackup = ui.tonalButton(R.drawable.ic_m3_backup, L.t("备份七扇区", "Backup 7 Sectors"), v -> requestFlashAction(PendingAction.FLASH_BACKUP));
        ui.addWithMargins(roCard, ui.buttonPair(btnFlashProbe, btnFlashBackup), 0, 16, 0, 0);
        col.addView(roCard);

        // ---- 写入与还原卡片 ----
        col.addView(ui.sectionHeader(L.t("底座写入与还原", "Flash & Restore")));
        LinearLayout writeCard = ui.outlinedCard();
        writeCard.addView(ui.cardHeader(
                R.drawable.ic_m3_bolt, R.color.md_on_primary_container, R.color.md_primary_container,
                L.t("State 0 ⇄ State 8 底座刷写", "State 0 ⇄ State 8 Base Flash"),
                L.t("写前自动备份 · 逐字节回读 · 整块 FNV 校验", "Auto-backup · Byte read-back · Block FNV verify")));

        btnFlashInstall = ui.filledLargeButton(R.drawable.ic_m3_bolt, L.t("刷入底座 → State 8", "Flash Base → State 8"), v -> onClickInstall());
        ui.addWithMargins(writeCard, btnFlashInstall, 0, 16, 0, 0);

        btnFlashUninstall = ui.errorOutlinedButton(R.drawable.ic_m3_restore, L.t("还原原厂 → State 0", "Restore Stock → State 0"), v -> onClickUninstall());
        ui.addWithMargins(writeCard, btnFlashUninstall, 0, 10, 0, 0);

        TextView safeNote = ui.bodySmall(L.t(
                "任何一步指纹不符都会立即中止并保护现场，绝不盲写。刷入完成后请关闭串口并拆电池静置 30 秒。",
                "Aborts immediately on any fingerprint mismatch. After flashing, disable serial and pull battery for 30s."));
        safeNote.setPadding(ui.dp(2), ui.dp(12), ui.dp(2), 0);
        writeCard.addView(safeNote);
        col.addView(writeCard);

        // ---- 白名单与版本信息卡 ----
        col.addView(ui.sectionHeader(L.t("技术规格", "Specifications")));
        LinearLayout specCard = ui.tonalCard();
        ui.infoRow(specCard, L.t("目标机型", "Target Body"), "LUMIX DC-S9 · FW 0210", false);
        specCard.addView(ui.divider());
        ui.infoRow(specCard, L.t("底座计划", "Flash Plan"),
                plan == null ? ("✘ " + loadError)
                        : ("lv-plan/1 · " + plan.install.size() + L.t(" 步 → State 8", " steps → State 8")),
                false);
        specCard.addView(ui.divider());
        ui.infoRow(specCard, L.t("白名单扇区", "Whitelisted Sectors"), "02CC0000 / 0308DC00 / 03ABB200–BA00", true);
        specCard.addView(ui.divider());
        ui.infoRow(specCard, L.t("应用版本", "App Version"), "v" + VERSION, true);
        col.addView(specCard);

        return wrapScroll(col);
    }

    // ------------------------------------------------------------ Tab 2：运行日志 ---

    private View buildLogPage() {
        String path = logFile == null ? "" : logFile.getAbsolutePath();
        logPanel = new LogPanel(this, ui, path,
                v -> clearLog(),
                v -> copyLog(),
                v -> copyText("lvflasher_path", path, L.t("已复制日志文件路径", "Copied log file path")));
        return logPanel.root;
    }

    private ScrollView wrapScroll(View child) {
        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        sv.setOverScrollMode(View.OVER_SCROLL_ALWAYS);
        sv.addView(child, new ScrollView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        return sv;
    }
}
