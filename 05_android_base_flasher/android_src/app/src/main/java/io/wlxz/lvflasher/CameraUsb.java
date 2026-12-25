package io.wlxz.lvflasher;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.hardware.usb.UsbConstants;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbInterface;
import android.hardware.usb.UsbManager;
import android.os.Build;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * 松下 LUMIX USB 设备分类与权限辅助。
 *
 * 三种状态：
 *  - SERVICE (04DA:2370)：服务模式 vendor 接口（FF/A0/B0），用于读写 RAM 0x9340
 *  - CONSOLE (04DA:FFFE)：CDC ACM 串口控制台（class 2/10），用于 read_ow/write_ow 0x9340 及底座刷写
 *  - NORMAL  (04DA:其它)：正常 USB 连接（MTP/PTP/大容量存储等）
 */
final class CameraUsb {
    static final int VID = 0x04DA;
    static final int PID_SERVICE = 0x2370;
    static final int PID_CONSOLE = 0xFFFE;
    static final int SELECTOR_ADDR = 0x9340;
    static final String ACTION_PERMISSION = "io.wlxz.lvflasher.USB_PERMISSION";

    enum Mode {
        NONE,
        SERVICE,
        CONSOLE,
        NORMAL
    }

    static final class Snapshot {
        final Mode mode;
        final UsbDevice service;
        final UsbDevice console;
        final UsbDevice normal;
        final List<UsbDevice> allDevices;

        Snapshot(UsbDevice service, UsbDevice console, UsbDevice normal, List<UsbDevice> allDevices) {
            this.service = service;
            this.console = console;
            this.normal = normal;
            this.allDevices = allDevices;
            if (console != null) {
                this.mode = Mode.CONSOLE;
            } else if (service != null) {
                this.mode = Mode.SERVICE;
            } else if (normal != null) {
                this.mode = Mode.NORMAL;
            } else {
                this.mode = Mode.NONE;
            }
        }

        UsbDevice primary() {
            switch (mode) {
                case CONSOLE: return console;
                case SERVICE: return service;
                case NORMAL: return normal;
                default: return null;
            }
        }
    }

    private CameraUsb() { }

    static Snapshot inspect(UsbManager mgr) {
        List<UsbDevice> all = new ArrayList<>();
        UsbDevice service = null;
        UsbDevice console = null;
        UsbDevice normal = null;
        if (mgr != null) {
            for (UsbDevice d : mgr.getDeviceList().values()) {
                all.add(d);
                if (d.getVendorId() != VID) continue;
                int pid = d.getProductId();
                if (pid == PID_CONSOLE) {
                    console = d;
                } else if (pid == PID_SERVICE) {
                    service = d;
                } else if (isCdcDevice(d)) {
                    // 某些固件/转接情况下若出现非 FFFE 的 CDC 控制台，仍保守按 normal 记录，不盲目当控制台
                    if (normal == null) normal = d;
                } else {
                    if (normal == null) normal = d;
                }
            }
        }
        return new Snapshot(service, console, normal, all);
    }

    static boolean isCdcDevice(UsbDevice d) {
        boolean hasData = false;
        for (int i = 0; i < d.getInterfaceCount(); i++) {
            UsbInterface itf = d.getInterface(i);
            if (itf.getInterfaceClass() == UsbConstants.USB_CLASS_CDC_DATA) {
                hasData = true;
                break;
            }
        }
        return hasData;
    }

    static String formatId(UsbDevice d) {
        if (d == null) return "无";
        return String.format(Locale.US, "%04X:%04X", d.getVendorId(), d.getProductId());
    }

    static String describeDevice(UsbDevice d) {
        if (d == null) return "无";
        String prod = "";
        try {
            if (d.getProductName() != null) prod = " " + d.getProductName();
        } catch (Throwable ignored) { }
        return formatId(d) + prod + " (iface=" + d.getInterfaceCount() + ")";
    }

    /**
     * 申请 USB 权限。
     * Android 12+ (API 31+) 必须使用 FLAG_MUTABLE + 显式包名，
     * 否则系统广播里无法回填 EXTRA_DEVICE 与 EXTRA_PERMISSION_GRANTED。
     */
    static void requestPermission(Context ctx, UsbManager mgr, UsbDevice dev) {
        if (mgr == null || dev == null) return;
        Intent intent = new Intent(ACTION_PERMISSION);
        intent.setPackage(ctx.getPackageName());
        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= 31) {
            flags |= PendingIntent.FLAG_MUTABLE;
        } else if (Build.VERSION.SDK_INT >= 23) {
            flags |= PendingIntent.FLAG_IMMUTABLE;
        }
        PendingIntent pi = PendingIntent.getBroadcast(ctx, dev.getDeviceId(), intent, flags);
        mgr.requestPermission(dev, pi);
    }
}
