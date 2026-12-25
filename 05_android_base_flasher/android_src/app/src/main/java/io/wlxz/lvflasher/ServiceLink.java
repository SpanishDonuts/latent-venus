package io.wlxz.lvflasher;

import android.hardware.usb.UsbConstants;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbEndpoint;
import android.hardware.usb.UsbInterface;
import android.hardware.usb.UsbManager;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Locale;

/**
 * 服务模式 vendor USB（04DA:2370，接口 FF/A0/B0）。
 * 报文格式逐字节对照 tools/mlservice.py。
 */
public final class ServiceLink {

    public static final int VID = CameraUsb.VID;
    public static final int PID = CameraUsb.PID_SERVICE;

    private static final int CTRL_TIMEOUT = 1500;
    private static final int BULK_TIMEOUT = 2000;
    private static final int BANK_SIZE = 0x2000;
    private static final int WORD_9340 = 0x680;

    public interface Logger {
        void log(String line);
    }

    public enum SelectorOutcome {
        CHANGED,
        ALREADY_SET
    }

    public static final class Probe {
        public String modelId = "";
        public byte[] fwBlock = new byte[0];
        public byte[] live = new byte[0];
        public byte[] saved10 = new byte[0];
        public byte[] saved11 = new byte[0];
        public int liveWord;
        public int saved10Word;
        public int saved11Word;
    }

    private final UsbManager mgr;
    private final UsbDevice dev;
    private UsbDeviceConnection conn;
    private UsbEndpoint epIn;
    private UsbEndpoint epOut;
    private UsbInterface iface;

    public ServiceLink(UsbManager mgr, UsbDevice dev) {
        this.mgr = mgr;
        this.dev = dev;
    }

    public synchronized void open() throws IOException {
        UsbInterface found = null;
        for (int i = 0; i < dev.getInterfaceCount(); i++) {
            UsbInterface itf = dev.getInterface(i);
            if (itf.getInterfaceClass() == 0xFF
                    && itf.getInterfaceSubclass() == 0xA0
                    && itf.getInterfaceProtocol() == 0xB0) {
                found = itf;
                break;
            }
        }
        if (found == null) {
            throw new IOException("未找到 FF/A0/B0 厂商接口，相机不在服务模式");
        }
        UsbDeviceConnection c = mgr.openDevice(dev);
        if (c == null) {
            throw new IOException("openDevice 返回 null（USB 权限未授予或设备被占用）");
        }
        conn = c;
        if (!conn.claimInterface(found, true)) {
            close();
            throw new IOException("claimInterface(FF/A0/B0) 失败");
        }
        iface = found;
        epIn = null;
        epOut = null;
        for (int i = 0; i < found.getEndpointCount(); i++) {
            UsbEndpoint ep = found.getEndpoint(i);
            if (ep.getType() != UsbConstants.USB_ENDPOINT_XFER_BULK) continue;
            if (ep.getDirection() == UsbConstants.USB_DIR_OUT) {
                if (epOut == null || ep.getAddress() == 0x01) epOut = ep;
            } else {
                if (epIn == null || ep.getAddress() == 0x81) epIn = ep;
            }
        }
        if (epIn == null || epOut == null) {
            close();
            throw new IOException("厂商接口上没有成对的 bulk 端点");
        }
    }

    public synchronized void openWithRetry(long timeoutMs, Logger lg) throws IOException {
        long t0 = System.currentTimeMillis();
        IOException last = null;
        int attempt = 0;
        while (System.currentTimeMillis() - t0 < timeoutMs) {
            attempt++;
            try {
                open();
                return;
            } catch (IOException e) {
                last = e;
                if (lg != null && attempt <= 3) {
                    lg.log("打开服务口未成功（第 " + attempt + " 次）：" + e.getMessage() + "，重试中…");
                }
                close();
                sleep(350);
            }
        }
        throw last != null ? last : new IOException("打开服务口超时");
    }

    public synchronized void close() {
        try {
            if (conn != null && iface != null) conn.releaseInterface(iface);
        } catch (Throwable ignored) { }
        try {
            if (conn != null) conn.close();
        } catch (Throwable ignored) { }
        conn = null;
        iface = null;
        epIn = null;
        epOut = null;
    }

    public String describe() {
        return String.format(Locale.US, "vendor %04X:%04X iface=%d ep(in=%s,out=%s)",
                dev.getVendorId(), dev.getProductId(),
                iface == null ? -1 : iface.getId(),
                epIn == null ? "-" : String.format(Locale.US, "0x%02x", epIn.getAddress()),
                epOut == null ? "-" : String.format(Locale.US, "0x%02x", epOut.getAddress()));
    }

    // ------------------------------------------------------------ 报文 ---

    private static void checksum(byte[] b) {
        int s = 0;
        for (int i = 1; i < 14; i++) s += b[i] & 0xFF;
        b[14] = (byte) (s & 0xFF);
        b[15] = 0x00;
    }

    public static byte[] pktShort(int cmd) {
        byte[] b = new byte[16];
        b[0] = 0x08;
        b[1] = 0x00;
        b[2] = (byte) 0xFF;
        b[3] = (byte) cmd;
        checksum(b);
        return b;
    }

    /** 写 selector：<H @4 = 0x9340，<H @6 = value，buf[8] = 0x10。 */
    public static byte[] pktSelector(int value) {
        byte[] b = pktShort(0x34);
        b[4] = (byte) 0x40;
        b[5] = (byte) 0x93;
        b[6] = (byte) (value & 0xFF);
        b[7] = 0x00;
        b[8] = 0x10;
        checksum(b);
        return b;
    }

    public static byte[] pktCbw(int length) {
        byte[] b = new byte[31];
        byte[] magic = {'U', 'S', 'B', 'C', 0x00, 0x01, 0x02, 0x03};
        System.arraycopy(magic, 0, b, 0, 8);
        b[8] = (byte) (length & 0xFF);
        b[9] = (byte) ((length >> 8) & 0xFF);
        b[10] = (byte) ((length >> 16) & 0xFF);
        b[11] = (byte) ((length >> 24) & 0xFF);
        b[12] = (byte) 0x80;
        b[14] = 0x0C;
        b[15] = (byte) 0xE5;
        return b;
    }

    public static byte[] pktConfig(int bank, boolean live) {
        byte[] b = pktCbw(BANK_SIZE);
        b[17] = 0x3E;
        b[18] = (byte) bank;
        b[19] = (byte) 0x00;
        b[20] = (byte) 0x90;
        b[21] = (byte) 0x00;
        b[22] = (byte) 0x20;
        b[23] = (byte) (live ? 0x02 : 0x00);
        return b;
    }

    public static byte[] pktFwBlock() {
        byte[] b = pktCbw(0x18);
        b[17] = (byte) 0xA3;
        return b;
    }

    // ------------------------------------------------------------ 传输 ---

    private void control(int wIndex) throws IOException {
        UsbDeviceConnection c = conn;
        if (c == null) throw new IOException("服务口已关闭");
        int r = c.controlTransfer(0x40, 0x00, 0, wIndex, null, 0, CTRL_TIMEOUT);
        if (r < 0) throw new IOException("control(wIndex=" + wIndex + ") 失败 r=" + r);
    }

    private void bulkOut(byte[] pkt) throws IOException {
        UsbDeviceConnection c = conn;
        UsbEndpoint ep = epOut;
        if (c == null || ep == null) throw new IOException("服务口已关闭");
        int off = 0;
        while (off < pkt.length) {
            int n = c.bulkTransfer(ep, pkt, off, pkt.length - off, BULK_TIMEOUT);
            if (n <= 0) throw new IOException("bulkOut 失败 n=" + n);
            off += n;
        }
    }

    private byte[] bulkIn(int max) {
        UsbDeviceConnection c = conn;
        UsbEndpoint ep = epIn;
        if (c == null || ep == null) return new byte[0];
        byte[] buf = new byte[max];
        int n = c.bulkTransfer(ep, buf, max, BULK_TIMEOUT);
        if (n <= 0) return new byte[0];
        return Arrays.copyOf(buf, n);
    }

    private static void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    /** control(0) → bulkOut → 100ms → control(1) → bulkIn；单字节 0x08 则再取一次。 */
    public synchronized byte[] exchangeRaw(byte[] pkt) throws IOException {
        control(0);
        bulkOut(pkt);
        sleep(100);
        control(1);
        byte[] r = bulkIn(0x400);
        if (r.length == 1 && r[0] == 0x08) {
            control(1);
            r = bulkIn(0x400);
        }
        return r;
    }

    /** decode_short：16 字节短包，返回 resp[4:14]。 */
    public synchronized byte[] exchange(byte[] pkt, int expectedCmd) throws IOException {
        byte[] r = exchangeRaw(pkt);
        if (r.length != 16) throw new IOException("短包长度异常 " + r.length + "：" + hex(r));
        if ((r[0] & 0xFF) != 0x08 || (r[1] & 0xFF) != 0x00 || (r[2] & 0xFF) != 0xFF) {
            throw new IOException("短包头不符：" + hex(r));
        }
        if ((r[3] & 0xFF) != expectedCmd) {
            throw new IOException("命令号不符，期望 0x" + Integer.toHexString(expectedCmd)
                    + " 实得 0x" + Integer.toHexString(r[3] & 0xFF));
        }
        if (r[15] != 0x00) throw new IOException("短包尾字节非 0：" + hex(r));
        int sum = 0;
        for (int i = 1; i < 14; i++) sum += r[i] & 0xFF;
        if ((r[14] & 0xFF) != (sum & 0xFF)) throw new IOException("短包校验和不符：" + hex(r));
        return Arrays.copyOfRange(r, 4, 14);
    }

    public synchronized byte[] readCbw(byte[] cbw, int expectedLen) throws IOException {
        bulkOut(cbw);
        sleep(100);
        byte[] data = bulkIn(Math.max(expectedLen, 0x400));
        if (data.length != expectedLen) {
            throw new IOException("数据长度不符，期望 " + expectedLen + " 实得 " + data.length);
        }
        byte[] csw = bulkIn(0x400);
        if (csw.length == 0) csw = bulkIn(0x400);
        validateCsw(csw, expectedLen);
        return data;
    }

    private static void validateCsw(byte[] csw, int expectedLen) throws IOException {
        if (csw.length != 13) throw new IOException("CSW 长度异常 " + csw.length);
        byte[] magic = {'U', 'S', 'B', 'S', 0x00, 0x01, 0x02, 0x03};
        for (int i = 0; i < 8; i++) {
            if (csw[i] != magic[i]) throw new IOException("CSW 签名不符：" + hex(csw));
        }
        if (csw[12] != 0) throw new IOException("CSW 状态非 0：" + hex(csw));
        long residue = (csw[8] & 0xFFL) | ((csw[9] & 0xFFL) << 8)
                | ((csw[10] & 0xFFL) << 16) | ((csw[11] & 0xFFL) << 24);
        if (residue != 0 && residue != expectedLen) {
            throw new IOException("CSW residue 异常 " + residue);
        }
    }

    private static int u16le(byte[] b, int off) {
        return (b[off] & 0xFF) | ((b[off + 1] & 0xFF) << 8);
    }

    public static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder(b.length * 2);
        for (byte x : b) sb.append(String.format(Locale.US, "%02x", x & 0xFF));
        return sb.toString();
    }

    // ------------------------------------------------------------ 流程 ---

    public Probe probe(Logger lg) throws IOException {
        Probe p = new Probe();
        byte[] p02 = exchange(pktShort(0x02), 0x03);
        byte[] id = Arrays.copyOfRange(p02, 0, 7);
        p.modelId = new String(id, StandardCharsets.US_ASCII);
        if (lg != null) lg.log("model_id = " + p.modelId);
        exchange(pktShort(0x73), 0x74);
        p.fwBlock = readCbw(pktFwBlock(), 0x18);
        if (lg != null) lg.log("fw block = " + hex(p.fwBlock));
        p.live = readCbw(pktConfig(0x10, true), BANK_SIZE);
        p.saved10 = readCbw(pktConfig(0x10, false), BANK_SIZE);
        p.saved11 = readCbw(pktConfig(0x11, false), BANK_SIZE);
        p.liveWord = u16le(p.live, WORD_9340);
        p.saved10Word = u16le(p.saved10, WORD_9340);
        p.saved11Word = u16le(p.saved11, WORD_9340);
        if (lg != null) {
            lg.log(String.format(Locale.US, "9340：live=0x%04X  saved_0x10=0x%04X  saved_0x11=0x%04X",
                    p.liveWord, p.saved10Word, p.saved11Word));
        }
        return p;
    }

    /**
     * 写 RAM selector（0x9340）为 0 或 1，并全程校验：
     *  - 机型必须是 DSCD641
     *  - EEPROM saved_0x10 / saved_0x11 必须是原厂 0
     *  - 写后 live bank 仅允许 0x680/0x681 变化
     *  - 写后 EEPROM saved_0x10 / saved_0x11 逐字节未变
     */
    public SelectorOutcome setSelector(int value, Logger lg) throws IOException {
        if (value != 0 && value != 1) {
            throw new IOException("selector 值只允许 0 或 1，实得 " + value);
        }
        Probe p = probe(lg);
        if (!"DSCD641".equals(p.modelId)) {
            throw new IOException("机型闸门不通过：model_id=" + p.modelId + "（需要 DSCD641）");
        }
        if (p.saved10Word != 0 || p.saved11Word != 0) {
            throw new IOException(String.format(Locale.US,
                    "EEPROM 存档不是原厂值（saved10=0x%04X saved11=0x%04X），拒绝写入",
                    p.saved10Word, p.saved11Word));
        }
        if (p.liveWord == value) {
            if (lg != null) {
                lg.log(String.format(Locale.US, "RAM 9340 当前已经是 0x%04X，无需重复写入。", value));
            }
            return SelectorOutcome.ALREADY_SET;
        }
        if (value == 1 && p.liveWord != 0) {
            throw new IOException(String.format(Locale.US,
                    "live 9340 值异常：0x%04X（期望 0x0000），拒绝写入", p.liveWord));
        }
        if (value == 0 && p.liveWord != 1) {
            throw new IOException(String.format(Locale.US,
                    "live 9340 值异常：0x%04X（期望 0x0001），拒绝写入", p.liveWord));
        }

        byte[] before = p.live;
        byte[] ack = exchangeRaw(pktSelector(value));
        boolean okA = ack.length == 16 && (ack[3] & 0xFF) == 0x01 && allZero(ack, 4, 14);
        boolean okB = ack.length == 16 && (ack[3] & 0xFF) == 0x34 && allZero(ack, 0, 16);
        if (!okA && !okB) {
            throw new IOException("selector ACK 不符：" + hex(ack));
        }
        if (lg != null) {
            lg.log("selector ACK 确认：" + (okA ? "0x01" : "0x34"));
        }

        byte[] after = readCbw(pktConfig(0x10, true), BANK_SIZE);
        for (int i = 0; i < BANK_SIZE; i++) {
            if (i == WORD_9340 || i == WORD_9340 + 1) continue;
            if (after[i] != before[i]) {
                throw new IOException("live bank 出现计划外改动 @0x" + Integer.toHexString(i));
            }
        }
        int afterWord = u16le(after, WORD_9340);
        if (afterWord != value) {
            throw new IOException(String.format(Locale.US, "9340 回读不符：实得 0x%04X 期望 0x%04X", afterWord, value));
        }

        byte[] s10 = readCbw(pktConfig(0x10, false), BANK_SIZE);
        byte[] s11 = readCbw(pktConfig(0x11, false), BANK_SIZE);
        if (!Arrays.equals(s10, p.saved10) || !Arrays.equals(s11, p.saved11)) {
            throw new IOException("EEPROM 存档被意外改动 —— 请立即断电");
        }
        if (lg != null) {
            if (value == 1) {
                lg.log("✔ 已写入 RAM 9340 = 0x0001 并回读确认，EEPROM 未变。");
                lg.log("下一步：保持相机开机，拔插 USB 线，相机会枚举成 CDC 串口（04DA:FFFE）。");
            } else {
                lg.log("✔ 已写入 RAM 9340 = 0x0000 并回读确认，EEPROM 未变。");
                lg.log("下一步：拔插 USB 线，相机将恢复正常 USB 连接。");
            }
        }
        return SelectorOutcome.CHANGED;
    }

    private static boolean allZero(byte[] b, int from, int to) {
        for (int i = from; i < to; i++) if (b[i] != 0) return false;
        return true;
    }
}
