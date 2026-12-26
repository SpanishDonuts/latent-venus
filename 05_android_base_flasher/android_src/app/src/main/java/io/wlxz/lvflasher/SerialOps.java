package io.wlxz.lvflasher;

import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbManager;

import java.io.IOException;
import java.util.Locale;

/**
 * 独立的串口开关与探测控制器（完全不依赖 plan.json / Engine，中英双语）。
 */
final class SerialOps {

    enum ActionStatus {
        CONSOLE_READY,
        NEED_REPLUG_TO_CONSOLE,
        NEED_REPLUG_TO_NORMAL,
        NORMAL_USB
    }

    static final class Report {
        final ActionStatus status;
        final int selector9340;
        final String modelInfo;
        final String message;

        Report(ActionStatus status, int selector9340, String modelInfo, String message) {
            this.status = status;
            this.selector9340 = selector9340;
            this.modelInfo = modelInfo;
            this.message = message;
        }
    }

    interface HandleHook {
        void onServiceOpen(ServiceLink link);
        void onConsoleOpen(ConsoleLink link);
        void onClosed();
    }

    private SerialOps() { }

    static Report probe(UsbManager mgr, CameraUsb.Snapshot snap, Engine.Log log,
                        ConsoleProbe.Wait wait, HandleHook hook) throws IOException {
        if (snap.mode == CameraUsb.Mode.NORMAL) {
            String id = CameraUsb.formatId(snap.normal);
            return new Report(ActionStatus.NORMAL_USB, -1, id,
                    L.t("当前已是正常 USB 连接（" + id + "）", "Already in Normal USB mode (" + id + ")"));
        }
        if (snap.mode == CameraUsb.Mode.SERVICE) {
            ServiceLink sl = new ServiceLink(mgr, snap.service);
            hook.onServiceOpen(sl);
            try {
                sl.openWithRetry(4000, log::log);
                log.log(L.t("服务口：", "Service USB: ") + sl.describe());
                ServiceLink.Probe p = sl.probe(log::log);
                if (p.liveWord == 1) {
                    return new Report(ActionStatus.NEED_REPLUG_TO_CONSOLE, 1, p.modelId,
                            L.t("9340 已是 0x0001：保持开机，拔插 USB 线即可进入 CDC 串口",
                                    "9340 is already 0x0001: keep camera ON and replug USB for CDC serial"));
                }
                return new Report(ActionStatus.NEED_REPLUG_TO_NORMAL, p.liveWord, p.modelId,
                        String.format(Locale.US, L.t("服务模式就绪（%s，9340=0x%04X）", "Service Mode ready (%s, 9340=0x%04X)"),
                                p.modelId, p.liveWord));
            } finally {
                sl.close();
                hook.onClosed();
            }
        }
        if (snap.mode == CameraUsb.Mode.CONSOLE) {
            ConsoleLink cl = new ConsoleLink(mgr, snap.console);
            hook.onConsoleOpen(cl);
            try {
                ConsoleProbe.Handshake hs = ConsoleProbe.openAndHandshake(cl, 12000, log, wait);
                int sel = cl.readSelector9340();
                String model = hs.isS9
                        ? (hs.isFw0210 ? "DC-S9 FW 0210" : L.t("DC-S9 (非 0210)", "DC-S9 (non-0210)"))
                        : L.t("未知机型", "Unknown model");
                log.log(String.format(Locale.US, L.t("串口握手 OK：%s，read_ow 9340 = 0x%04X",
                        "Serial handshake OK: %s, read_ow 9340 = 0x%04X"), model, sel));
                if (sel == 0) {
                    return new Report(ActionStatus.NEED_REPLUG_TO_NORMAL, 0, model,
                            L.t("9340 已是 0x0000：拔插 USB 线即可恢复正常 USB 连接",
                                    "9340 is already 0x0000: replug USB to restore normal USB"));
                }
                return new Report(ActionStatus.CONSOLE_READY, sel, model,
                        String.format(Locale.US, L.t("串口控制台就绪（%s，9340=0x%04X）",
                                "Serial console ready (%s, 9340=0x%04X)"), model, sel));
            } finally {
                cl.close();
                hook.onClosed();
            }
        }
        throw new IOException(L.t("未检测到松下相机（04DA）", "No Panasonic camera (VID 04DA) detected"));
    }

    static Report openSerial(UsbManager mgr, CameraUsb.Snapshot snap, Engine.Log log,
                             ConsoleProbe.Wait wait, HandleHook hook) throws IOException {
        if (snap.mode == CameraUsb.Mode.SERVICE) {
            UsbDevice dev = snap.service;
            ServiceLink sl = new ServiceLink(mgr, dev);
            hook.onServiceOpen(sl);
            try {
                sl.openWithRetry(4000, log::log);
                log.log(L.t("服务口：", "Service USB: ") + sl.describe());
                ServiceLink.SelectorOutcome out = sl.setSelector(1, log::log);
                String msg = (out == ServiceLink.SelectorOutcome.ALREADY_SET)
                        ? L.t("9340 已是 0x0001：保持开机，拔插 USB 线即可进入串口（04DA:FFFE）",
                                "9340 already 0x0001: keep camera ON and replug USB for serial (04DA:FFFE)")
                        : L.t("已打开串口开关（9340=1）：保持开机，拔插 USB 线以枚举 04DA:FFFE",
                                "Serial enabled (9340=1): keep camera ON and replug USB to enumerate 04DA:FFFE");
                return new Report(ActionStatus.NEED_REPLUG_TO_CONSOLE, 1, "DSCD641", msg);
            } finally {
                sl.close();
                hook.onClosed();
            }
        }
        if (snap.mode == CameraUsb.Mode.CONSOLE) {
            ConsoleLink cl = new ConsoleLink(mgr, snap.console);
            hook.onConsoleOpen(cl);
            try {
                ConsoleProbe.Handshake hs = ConsoleProbe.openAndHandshake(cl, 12000, log, wait);
                int before = cl.readSelector9340();
                log.log(String.format(Locale.US, L.t("当前 read_ow 9340 = 0x%04X", "Current read_ow 9340 = 0x%04X"), before));
                String mdl = hs.isS9 ? "DC-S9" : L.t("未知机型", "Unknown");
                if (before == 1) {
                    return new Report(ActionStatus.CONSOLE_READY, 1, mdl,
                            L.t("串口已处于打开状态（04DA:FFFE，9340=0x0001）",
                                    "Serial is already enabled (04DA:FFFE, 9340=0x0001)"));
                }
                int after = cl.writeSelector9340(1);
                log.log(String.format(Locale.US, L.t("✔ 已写入并回读确认：9340 = 0x%04X",
                        "✔ Written & verified: 9340 = 0x%04X"), after));
                return new Report(ActionStatus.CONSOLE_READY, after, mdl,
                        L.t("已将 9340 设回 0x0001，串口保持打开", "Set 9340 back to 0x0001; serial remains enabled"));
            } finally {
                cl.close();
                hook.onClosed();
            }
        }
        if (snap.mode == CameraUsb.Mode.NORMAL) {
            throw new IOException(L.t(
                    "当前是正常 USB 连接（" + CameraUsb.formatId(snap.normal) + "）。请先关机，按住【回放 + AF-ON + ↓】开机进入服务模式再插线",
                    "Camera is in Normal USB (" + CameraUsb.formatId(snap.normal) + "). Power off, hold [Playback + AF-ON + Down], switch ON into Service Mode, then plug USB."));
        }
        throw new IOException(L.t("未检测到相机，请先进入服务模式并连接 USB 数据线",
                "No camera detected. Enter Service Mode and connect a data-capable USB cable."));
    }

    static Report closeSerial(UsbManager mgr, CameraUsb.Snapshot snap, Engine.Log log,
                              ConsoleProbe.Wait wait, HandleHook hook) throws IOException {
        if (snap.mode == CameraUsb.Mode.CONSOLE) {
            ConsoleLink cl = new ConsoleLink(mgr, snap.console);
            hook.onConsoleOpen(cl);
            try {
                ConsoleProbe.Handshake hs = ConsoleProbe.openAndHandshake(cl, 12000, log, wait);
                int before = cl.readSelector9340();
                log.log(String.format(Locale.US, L.t("关闭前 read_ow 9340 = 0x%04X", "Before close: read_ow 9340 = 0x%04X"), before));
                if (before != 0 && before != 1) {
                    throw new IOException(String.format(Locale.US,
                            L.t("当前 9340 值异常：0x%04X（期望 0x0000 或 0x0001），已中止",
                                    "Unexpected 9340 value: 0x%04X (expected 0x0000 or 0x0001); aborted"), before));
                }
                String mdl = hs.isS9 ? "DC-S9" : L.t("未知机型", "Unknown");
                if (before == 0) {
                    return new Report(ActionStatus.NEED_REPLUG_TO_NORMAL, 0, mdl,
                            L.t("9340 已是 0x0000：拔插 USB 线即可恢复正常 USB 连接",
                                    "9340 already 0x0000: replug USB to restore normal USB"));
                }
                int after = cl.writeSelector9340(0);
                log.log(String.format(Locale.US, L.t("✔ 已关闭串口开关：9340 = 0x%04X（回读确认）",
                        "✔ Serial disabled: 9340 = 0x%04X (verified)"), after));
                log.log(L.t("下一步：拔插 USB 线即可恢复正常 USB 连接（若刚刷入底座，请拆电池静置 30 秒再正常开机）。",
                        "Next: replug USB to restore normal USB (if you just flashed State 8, pull battery for 30s before normal boot)."));
                return new Report(ActionStatus.NEED_REPLUG_TO_NORMAL, 0, mdl,
                        L.t("已关闭串口（9340=0），请拔插 USB 线恢复正常 USB 连接",
                                "Serial disabled (9340=0). Replug USB to restore normal connection."));
            } finally {
                cl.close();
                hook.onClosed();
            }
        }
        if (snap.mode == CameraUsb.Mode.SERVICE) {
            ServiceLink sl = new ServiceLink(mgr, snap.service);
            hook.onServiceOpen(sl);
            try {
                sl.openWithRetry(4000, log::log);
                log.log(L.t("服务口：", "Service USB: ") + sl.describe());
                ServiceLink.SelectorOutcome out = sl.setSelector(0, log::log);
                String msg = (out == ServiceLink.SelectorOutcome.ALREADY_SET)
                        ? L.t("9340 已是 0x0000：直接拔插 USB 线即可恢复正常 USB 连接",
                                "9340 already 0x0000: replug USB to restore normal USB")
                        : L.t("已关闭串口开关（9340=0）：拔插 USB 线即可恢复正常 USB 连接",
                                "Serial disabled (9340=0): replug USB to restore normal USB");
                return new Report(ActionStatus.NEED_REPLUG_TO_NORMAL, 0, "DSCD641", msg);
            } finally {
                sl.close();
                hook.onClosed();
            }
        }
        if (snap.mode == CameraUsb.Mode.NORMAL) {
            String id = CameraUsb.formatId(snap.normal);
            return new Report(ActionStatus.NORMAL_USB, 0, id,
                    L.t("当前已是正常 USB 连接（" + id + "），无需关闭串口",
                            "Already in Normal USB (" + id + "); no need to close serial."));
        }
        throw new IOException(L.t("未检测到相机", "No camera detected"));
    }
}
