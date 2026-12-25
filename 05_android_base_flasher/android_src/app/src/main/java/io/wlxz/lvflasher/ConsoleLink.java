package io.wlxz.lvflasher;

import android.hardware.usb.UsbConfiguration;
import android.hardware.usb.UsbConstants;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbEndpoint;
import android.hardware.usb.UsbInterface;
import android.hardware.usb.UsbManager;
import android.hardware.usb.UsbRequest;
import android.os.Build;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 全双工 CDC-ACM 串口链路（04DA:FFFE，HJ Shell）。
 *
 * 与 Windows usbser.sys / Linux cdc_acm 对齐的关键机制：
 *  1. 后台独立 Reader 线程在 open() 阶段（发 SET_CONTROL_LINE_STATE 与写命令之前）就持续挂起
 *     epIn 读请求，实现真全双工，杜绝半双工「先写后读」丢弃即时回包的问题；
 *  2. 同时记录 comm 接口上的 Interrupt IN 端点（如 0x82/I/10）状态、GET_LINE_CODING 回读值、
 *     SET_LINE_CODING / SET_CONTROL_LINE_STATE 返回码与 tx/rx 计数；
 *  3. 仅在 altSetting != 0 时发 SET_INTERFACE；仅在切到非默认配置时发 setConfiguration；
 *  4. 接收缓冲按 epIn.getMaxPacketSize() 对齐，并提供 UsbRequest 异步 URB 探测兜底；
 *  5. 读分帧以「ANSI 剥离后的末尾提示符 `>`」或「idle_gap 250ms」为准，绝不在回显行截断。
 */
public final class ConsoleLink implements Shell {

    private static final int CTRL_TIMEOUT = 1500;
    private static final int BULK_TIMEOUT = 2000;
    private static final int READER_SLICE_MS = 200;
    private static final long IDLE_GAP_MS = 250;
    private static final Pattern SELECTOR_VAL_RE = Pattern.compile("(?m)^\\s*([0-9A-Fa-f]{1,4})\\s*$");

    static final class Candidate {
        final UsbConfiguration config;
        final int configIndex;
        final UsbInterface comm;
        final UsbInterface data;
        final UsbEndpoint epIn;
        final UsbEndpoint epOut;
        final UsbEndpoint epInt;
        final boolean isCdc;

        Candidate(UsbConfiguration config, int configIndex, UsbInterface comm, UsbInterface data,
                  UsbEndpoint epIn, UsbEndpoint epOut, UsbEndpoint epInt, boolean isCdc) {
            this.config = config;
            this.configIndex = configIndex;
            this.comm = comm;
            this.data = data;
            this.epIn = epIn;
            this.epOut = epOut;
            this.epInt = epInt;
            this.isCdc = isCdc;
        }

        String summary() {
            return String.format(Locale.US,
                    "cfg#%d(v=%d,pwr=%dmA) comm=%s data=%d/a%d in=0x%02x/%dB out=0x%02x/%dB%s",
                    configIndex,
                    config != null ? config.getId() : 0,
                    config != null ? config.getMaxPower() : 0,
                    comm == null ? "-" : (comm.getId() + "/a" + comm.getAlternateSetting()),
                    data.getId(), data.getAlternateSetting(),
                    epIn.getAddress(), epIn.getMaxPacketSize(),
                    epOut.getAddress(), epOut.getMaxPacketSize(),
                    epInt == null ? "" : String.format(Locale.US, " int=0x%02x/%dB", epInt.getAddress(), epInt.getMaxPacketSize()));
        }
    }

    private final UsbManager mgr;
    private final UsbDevice dev;
    private UsbDeviceConnection conn;
    private Candidate active;
    private UsbEndpoint epIn;
    private UsbEndpoint epOut;
    private UsbEndpoint epInt;
    private UsbInterface commIface;
    private UsbInterface dataIface;
    private int ctrlWIndex;
    private int rxPacketSize = 512;

    // 诊断计数
    private int lastLineCodingRc = 0;
    private int lastCtrlLineRc = 0;
    private String initialLineCoding = "-";
    private String intStateHex = "-";
    private long txBytes = 0;
    private long rxBytes = 0;
    private int fastInErrors = 0;

    // 全双工后台读线程与接收缓冲
    private volatile boolean open;
    private volatile boolean readerPaused;
    private Thread readerThread;
    private final Object rxLock = new Object();
    private final ByteArrayOutputStream rxQueue = new ByteArrayOutputStream();
    private long lastRxAt = 0;

    public ConsoleLink(UsbManager mgr, UsbDevice dev) {
        this.mgr = mgr;
        this.dev = dev;
    }

    public UsbDevice device() {
        return dev;
    }

    /** 枚举设备上所有可用的 CDC-ACM 数据接口候选。 */
    public static List<Candidate> listCandidates(UsbDevice dev) {
        List<Candidate> cdcList = new ArrayList<>();
        List<Candidate> fallbackList = new ArrayList<>();
        Set<String> seen = new HashSet<>();

        int cfgCount = dev.getConfigurationCount();
        if (cfgCount > 0) {
            for (int ci = 0; ci < cfgCount; ci++) {
                UsbConfiguration cfg = dev.getConfiguration(ci);
                if (cfg == null) continue;
                List<UsbInterface> ifaces = new ArrayList<>();
                for (int i = 0; i < cfg.getInterfaceCount(); i++) {
                    ifaces.add(cfg.getInterface(i));
                }
                collectCandidates(cfg, ci, ifaces, cdcList, fallbackList, seen);
            }
        } else {
            List<UsbInterface> ifaces = new ArrayList<>();
            for (int i = 0; i < dev.getInterfaceCount(); i++) {
                ifaces.add(dev.getInterface(i));
            }
            collectCandidates(null, 0, ifaces, cdcList, fallbackList, seen);
        }

        List<Candidate> out = new ArrayList<>(cdcList.size() + fallbackList.size());
        out.addAll(cdcList);
        out.addAll(fallbackList);
        return out;
    }

    private static void collectCandidates(UsbConfiguration cfg, int cfgIdx, List<UsbInterface> ifaces,
                                          List<Candidate> cdcList, List<Candidate> fallbackList,
                                          Set<String> seen) {
        List<UsbInterface> comms = new ArrayList<>();
        for (UsbInterface itf : ifaces) {
            if (itf.getInterfaceClass() == UsbConstants.USB_CLASS_COMM) {
                comms.add(itf);
            }
        }
        for (UsbInterface itf : ifaces) {
            UsbEndpoint in = null, out = null;
            for (int e = 0; e < itf.getEndpointCount(); e++) {
                UsbEndpoint ep = itf.getEndpoint(e);
                if (ep.getType() != UsbConstants.USB_ENDPOINT_XFER_BULK) continue;
                if (ep.getDirection() == UsbConstants.USB_DIR_IN) {
                    if (in == null) in = ep;
                } else {
                    if (out == null) out = ep;
                }
            }
            if (in == null || out == null) continue;

            int cls = itf.getInterfaceClass();
            String key = (cfg != null ? cfg.getId() : 0) + ":" + itf.getId() + ":"
                    + itf.getAlternateSetting() + ":" + in.getAddress() + ":" + out.getAddress();
            if (!seen.add(key)) continue;

            if (cls == UsbConstants.USB_CLASS_CDC_DATA) {
                UsbInterface matchedComm = findMatchingComm(comms, itf.getId());
                UsbEndpoint intEp = findInterruptIn(matchedComm);
                cdcList.add(new Candidate(cfg, cfgIdx, matchedComm, itf, in, out, intEp, true));
            } else if (cls == UsbConstants.USB_CLASS_VENDOR_SPEC || cls == UsbConstants.USB_CLASS_COMM) {
                UsbInterface matchedComm = (cls == UsbConstants.USB_CLASS_COMM)
                        ? itf : findMatchingComm(comms, itf.getId());
                UsbEndpoint intEp = findInterruptIn(matchedComm);
                fallbackList.add(new Candidate(cfg, cfgIdx, matchedComm, itf, in, out, intEp, false));
            }
        }
    }

    private static UsbInterface findMatchingComm(List<UsbInterface> comms, int dataId) {
        for (UsbInterface c : comms) {
            if (c.getId() == dataId - 1) return c;
        }
        for (UsbInterface c : comms) {
            if (c.getId() == dataId) return c;
        }
        return comms.size() == 1 ? comms.get(0) : null;
    }

    private static UsbEndpoint findInterruptIn(UsbInterface comm) {
        if (comm == null) return null;
        for (int i = 0; i < comm.getEndpointCount(); i++) {
            UsbEndpoint ep = comm.getEndpoint(i);
            if (ep.getType() == UsbConstants.USB_ENDPOINT_XFER_INT
                    && ep.getDirection() == UsbConstants.USB_DIR_IN) {
                return ep;
            }
        }
        return null;
    }

    /** 输出设备完整 USB 配置与接口拓扑。 */
    public static String describeTopology(UsbDevice dev) {
        StringBuilder sb = new StringBuilder();
        int cfgCount = dev.getConfigurationCount();
        sb.append(String.format(Locale.US, "USB拓扑 %04X:%04X cfg=%d rawIf=%d",
                dev.getVendorId(), dev.getProductId(), cfgCount, dev.getInterfaceCount()));
        for (int ci = 0; ci < cfgCount; ci++) {
            UsbConfiguration cfg = dev.getConfiguration(ci);
            if (cfg == null) continue;
            sb.append(" [c").append(ci).append("(v=").append(cfg.getId())
                    .append(",pwr=").append(cfg.getMaxPower()).append("mA):");
            for (int i = 0; i < cfg.getInterfaceCount(); i++) {
                UsbInterface itf = cfg.getInterface(i);
                sb.append(" if").append(itf.getId()).append("/a").append(itf.getAlternateSetting())
                        .append("(cls=").append(itf.getInterfaceClass())
                        .append('/').append(itf.getInterfaceSubclass())
                        .append('/').append(itf.getInterfaceProtocol());
                if (itf.getEndpointCount() > 0) {
                    sb.append(" ep=");
                    for (int e = 0; e < itf.getEndpointCount(); e++) {
                        UsbEndpoint ep = itf.getEndpoint(e);
                        if (e > 0) sb.append(',');
                        sb.append(String.format(Locale.US, "0x%02x/%s/%d",
                                ep.getAddress(), epTypeName(ep.getType()), ep.getMaxPacketSize()));
                    }
                }
                sb.append(')');
            }
            sb.append(']');
        }
        return sb.toString();
    }

    private static String epTypeName(int t) {
        switch (t) {
            case UsbConstants.USB_ENDPOINT_XFER_BULK: return "B";
            case UsbConstants.USB_ENDPOINT_XFER_INT: return "I";
            case UsbConstants.USB_ENDPOINT_XFER_ISOC: return "S";
            default: return "C";
        }
    }

    public synchronized void open() throws IOException {
        List<Candidate> cands = listCandidates(dev);
        if (cands.isEmpty()) {
            throw new IOException("未找到 CDC 数据接口（" + describeTopology(dev) + "）");
        }
        openCandidate(cands.get(0));
    }

    /** 打开指定候选接口并立即启动全双工后台接收线程。 */
    public synchronized void openCandidate(Candidate cand) throws IOException {
        close();
        UsbDeviceConnection c = mgr.openDevice(dev);
        if (c == null) {
            throw new IOException("openDevice 返回 null（USB 权限未授予，或句柄被占用）");
        }
        conn = c;
        active = cand;
        txBytes = 0;
        rxBytes = 0;
        fastInErrors = 0;
        initialLineCoding = "-";
        intStateHex = "-";
        synchronized (rxLock) {
            rxQueue.reset();
            lastRxAt = 0;
        }

        if (dev.getConfigurationCount() > 1 && cand.config != null && cand.configIndex > 0) {
            try {
                conn.setConfiguration(cand.config);
            } catch (Throwable ignored) { }
        }

        if (cand.comm != null && cand.comm != cand.data) {
            try {
                conn.claimInterface(cand.comm, true);
            } catch (Throwable ignored) { }
        }
        if (!conn.claimInterface(cand.data, true)) {
            close();
            throw new IOException("claimInterface(数据接口 id=" + cand.data.getId() + ") 失败");
        }
        if (cand.data.getAlternateSetting() != 0) {
            try {
                conn.setInterface(cand.data);
            } catch (Throwable ignored) { }
        }

        commIface = cand.comm;
        dataIface = cand.data;
        epIn = cand.epIn;
        epOut = cand.epOut;
        epInt = cand.epInt;
        rxPacketSize = Math.max(64, epIn.getMaxPacketSize());
        ctrlWIndex = (commIface != null) ? commIface.getId() : dataIface.getId();

        // 先回读一次相机当前 Line Coding（对齐 usbser.sys 启动序列）
        initialLineCoding = readLineCoding(ctrlWIndex);

        // 先拉起后台全双工读线程，再置 Line Coding 与 DTR/RTS（保证任何瞬时回包或欢迎横幅不错过）
        open = true;
        readerPaused = false;
        startReaderThread();

        lastLineCodingRc = setLineCoding(ctrlWIndex, 115200);
        lastCtrlLineRc = setControlLineState(ctrlWIndex, 0x03);   // DTR | RTS
        if (lastCtrlLineRc < 0 && ctrlWIndex != 0) {
            int fb = setControlLineState(0, 0x03);
            if (fb >= 0) {
                ctrlWIndex = 0;
                lastCtrlLineRc = fb;
                lastLineCodingRc = setLineCoding(0, 115200);
            }
        }

        // 轻探一次 Interrupt IN 端点（0x82/I/10），读取可能挂起的 SERIAL_STATE 通知
        if (epInt != null) {
            try {
                byte[] ib = new byte[Math.max(16, epInt.getMaxPacketSize())];
                int in = c.bulkTransfer(epInt, ib, ib.length, 60);
                if (in > 0) {
                    intStateHex = toHex(ib, in);
                } else {
                    intStateHex = "rc=" + in;
                }
            } catch (Throwable ignored) { }
        }

        sleep(120);
    }

    private void startReaderThread() {
        final UsbDeviceConnection c = conn;
        final UsbEndpoint ep = epIn;
        final int bufLen = rxPacketSize;
        readerThread = new Thread(() -> {
            byte[] buf = new byte[bufLen];
            while (open && conn == c) {
                if (readerPaused) {
                    sleep(25);
                    continue;
                }
                long t0 = System.currentTimeMillis();
                int n;
                try {
                    n = c.bulkTransfer(ep, buf, buf.length, READER_SLICE_MS);
                } catch (Throwable t) {
                    break;
                }
                long dt = System.currentTimeMillis() - t0;
                if (n > 0) {
                    synchronized (rxLock) {
                        rxQueue.write(buf, 0, n);
                        rxBytes += n;
                        lastRxAt = System.currentTimeMillis();
                        rxLock.notifyAll();
                    }
                } else if (n < 0 && dt < 25) {
                    fastInErrors++;
                    sleep(20);
                }
            }
        }, "lv-cdc-rx");
        readerThread.setDaemon(true);
        readerThread.start();
    }

    private String readLineCoding(int wIndex) {
        UsbDeviceConnection c = conn;
        if (c == null) return "-";
        byte[] b = new byte[7];
        int rc = c.controlTransfer(0xA1, 0x21, 0, wIndex, b, b.length, CTRL_TIMEOUT);
        if (rc == 7) {
            int baud = (b[0] & 0xFF) | ((b[1] & 0xFF) << 8) | ((b[2] & 0xFF) << 16) | ((b[3] & 0xFF) << 24);
            return baud + "/" + (b[6] & 0xFF) + "N" + (b[4] == 0 ? "1" : "?");
        }
        return "rc=" + rc;
    }

    private int setLineCoding(int wIndex, int baud) {
        UsbDeviceConnection c = conn;
        if (c == null) return -1;
        byte[] b = new byte[7];
        b[0] = (byte) (baud & 0xFF);
        b[1] = (byte) ((baud >> 8) & 0xFF);
        b[2] = (byte) ((baud >> 16) & 0xFF);
        b[3] = (byte) ((baud >> 24) & 0xFF);
        b[4] = 0;   // 1 stop bit
        b[5] = 0;   // no parity
        b[6] = 8;   // 8 data bits
        return c.controlTransfer(0x21, 0x20, 0, wIndex, b, b.length, CTRL_TIMEOUT);
    }

    private int setControlLineState(int wIndex, int value) {
        UsbDeviceConnection c = conn;
        if (c == null) return -1;
        return c.controlTransfer(0x21, 0x22, value, wIndex, null, 0, CTRL_TIMEOUT);
    }

    /** 触发一次 DTR/RTS 上升沿（0 -> 1）。 */
    public synchronized void pulseDtrRts() {
        if (!open || conn == null) return;
        setControlLineState(ctrlWIndex, 0x00);
        sleep(80);
        lastLineCodingRc = setLineCoding(ctrlWIndex, 115200);
        lastCtrlLineRc = setControlLineState(ctrlWIndex, 0x03);
        sleep(80);
    }

    /** 清除 Bulk IN / OUT 端点的 STALL / HALT 并重同步 DATA0 切换位。 */
    public synchronized void clearEndpointHalts() {
        UsbDeviceConnection c = conn;
        if (!open || c == null) return;
        if (epIn != null) {
            c.controlTransfer(0x02, 0x01, 0, epIn.getAddress() & 0xFF, null, 0, CTRL_TIMEOUT);
        }
        if (epOut != null) {
            c.controlTransfer(0x02, 0x01, 0, epOut.getAddress() & 0xFF, null, 0, CTRL_TIMEOUT);
        }
    }

    /**
     * 诊断兜底：暂停同步 bulkTransfer 读线程，改用 Android UsbRequest 异步 URB
     * 在 epIn 上预挂读请求再发 version\r，检测是否为部分手机内核 bulkTransfer 兼容性问题。
     */
    public synchronized String probeWithAsyncUsbRequest(int timeoutMs) {
        if (!open || conn == null || epIn == null || Build.VERSION.SDK_INT < 26) {
            return "";
        }
        readerPaused = true;
        sleep(READER_SLICE_MS + 40);
        UsbRequest req = new UsbRequest();
        try {
            if (!req.initialize(conn, epIn)) return "";
            ByteBuffer bb = ByteBuffer.allocate(rxPacketSize);
            @SuppressWarnings("deprecation")
            boolean queued = req.queue(bb, rxPacketSize);
            if (!queued) return "";
            try {
                writeRaw("\rversion\r\n");
            } catch (IOException ignored) { }
            UsbRequest done = null;
            try {
                done = conn.requestWait(timeoutMs);
            } catch (Throwable ignored) { }
            if (done == req) {
                int len = bb.position();
                if (len > 0) {
                    byte[] out = new byte[len];
                    bb.flip();
                    bb.get(out);
                    rxBytes += len;
                    return new String(out, StandardCharsets.ISO_8859_1);
                }
            }
            return "";
        } finally {
            try { req.cancel(); } catch (Throwable ignored) { }
            try { req.close(); } catch (Throwable ignored) { }
            readerPaused = false;
        }
    }

    private String takeRxNow() {
        synchronized (rxLock) {
            if (rxQueue.size() == 0) return "";
            byte[] b = rxQueue.toByteArray();
            rxQueue.reset();
            return new String(b, StandardCharsets.ISO_8859_1);
        }
    }

    /** 丢弃接收缓冲里残留的字节，返回丢弃字节数。 */
    public synchronized int discard(int budgetMs) {
        if (budgetMs > 0) sleep(Math.min(budgetMs, 120));
        return takeRxNow().length();
    }

    /** 读尽当前缓冲中的字节。 */
    public synchronized String readAll(int budgetMs) {
        if (!open) return "";
        if (budgetMs > 0) sleep(Math.min(budgetMs, 120));
        return takeRxNow();
    }

    /** 被动等待接收一段数据（不发送任何字节），供长指令轮询使用。 */
    public synchronized String readChunk(int timeoutMs) {
        if (!open) return "";
        return waitForResponse(timeoutMs, IDLE_GAP_MS);
    }

    private String waitForResponse(int timeoutMs, long idleGapMs) {
        StringBuilder sb = new StringBuilder();
        long t0 = System.currentTimeMillis();
        long lastData = t0;
        boolean any = false;
        while (open) {
            String chunk = takeRxNow();
            long now = System.currentTimeMillis();
            if (!chunk.isEmpty()) {
                sb.append(chunk);
                any = true;
                lastData = now;
                if (endsWithPrompt(sb.toString())) break;
            }
            if (now - t0 >= timeoutMs) break;
            if (any && (now - lastData) >= idleGapMs) break;
            long waitStep = any
                    ? Math.min(40, Math.max(10, idleGapMs - (now - lastData)))
                    : Math.min(80, Math.max(10, timeoutMs - (now - t0)));
            synchronized (rxLock) {
                if (rxQueue.size() == 0 && open) {
                    try {
                        rxLock.wait(waitStep);
                    } catch (InterruptedException ie) {
                        Thread.currentThread().interrupt();
                        break;
                    }
                }
            }
        }
        return sb.toString();
    }

    private void writeRaw(String s) throws IOException {
        UsbDeviceConnection c = conn;
        UsbEndpoint ep = epOut;
        if (c == null || ep == null) throw new IOException("串口未打开");
        byte[] b = s.getBytes(StandardCharsets.ISO_8859_1);
        int maxChunk = Math.max(64, ep.getMaxPacketSize());
        int off = 0;
        while (off < b.length) {
            int chunk = Math.min(b.length - off, maxChunk);
            int n = c.bulkTransfer(ep, b, off, chunk, BULK_TIMEOUT);
            if (n <= 0) throw new IOException("bulk 写失败（n=" + n + "）");
            off += n;
            txBytes += n;
        }
    }

    public synchronized void sendRaw(String s) throws IOException {
        if (!open || conn == null) throw new IOException("串口未打开");
        writeRaw(s);
    }

    /** 发裸 CR 吃掉欢迎横幅与首字节丢失状态，返回收到的原始文本。 */
    public synchronized String sync(int rounds, int pauseMs) {
        if (!open || conn == null) return "";
        StringBuilder seen = new StringBuilder();
        seen.append(takeRxNow());
        for (int i = 0; i < Math.max(1, rounds); i++) {
            try {
                writeRaw("\r");
            } catch (IOException ignored) { }
            String chunk = waitForResponse(Math.max(140, pauseMs), 100);
            if (!chunk.isEmpty()) seen.append(chunk);
        }
        seen.append(takeRxNow());
        return seen.toString();
    }

    /** 当相机卡在上一条命令只回 NAK (0x15) 时，发 LF 退出。 */
    public synchronized String rescue(int rounds, int pauseMs) {
        if (!open || conn == null) return "";
        StringBuilder seen = new StringBuilder();
        for (int i = 0; i < Math.max(1, rounds); i++) {
            try {
                writeRaw("\n");
            } catch (IOException e) {
                break;
            }
            String chunk = waitForResponse(Math.max(150, pauseMs), 100);
            seen.append(chunk);
            if (chunk.indexOf('\u0015') < 0 && endsWithPrompt(seen.toString())) break;
        }
        takeRxNow();
        return seen.toString();
    }

    static boolean endsWithPrompt(String raw) {
        String s = Engine.stripAnsi(raw);
        int end = s.length();
        while (end > 0) {
            char ch = s.charAt(end - 1);
            if (ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n') end--;
            else break;
        }
        return end > 0 && s.charAt(end - 1) == '>';
    }

    static boolean echoMatches(String sent, String raw) {
        if (sent == null || sent.isEmpty()) return true;
        String head = Engine.stripAnsi(raw);
        int i = 0;
        while (i < head.length()) {
            char ch = head.charAt(i);
            if (ch == '\r' || ch == '\n' || ch == ' ' || ch == '\t' || ch == '>') i++;
            else break;
        }
        String trimmed = head.substring(i);
        if (trimmed.startsWith(sent)) return true;
        return sent.length() > 1 && trimmed.startsWith(sent.substring(1));
    }

    @Override
    public synchronized String cmd(String text, int waitMs) throws IOException {
        if (!open || conn == null) throw new IOException("串口未打开");
        takeRxNow(); // 清掉发命令前的残留噪音
        writeRaw(text + "\r");
        return waitForResponse(Math.max(300, waitMs), IDLE_GAP_MS);
    }

    /** 读 16 位 USB 选择子（默认 0x9340）。只认独占一行的纯十六进制，绝不误抓回显里的 9340。 */
    public synchronized int readOw(int address, int timeoutMs) throws IOException {
        String cmdStr = String.format(Locale.US, "read_ow %x", address & 0xFFFF);
        String raw = cmd(cmdStr, timeoutMs);
        int val = parseOwValue(raw);
        if (val < 0) {
            discard(80);
            raw = cmd(cmdStr, timeoutMs);
            val = parseOwValue(raw);
        }
        if (val < 0) {
            throw new IOException(String.format(Locale.US,
                    "read_ow %x 解析失败：%s", address & 0xFFFF, Engine.brief(raw)));
        }
        return val;
    }

    static int parseOwValue(String raw) {
        String cleaned = Engine.stripAnsi(raw == null ? "" : raw).replace("\r", "\n");
        String[] lines = cleaned.split("\n");
        for (String line : lines) {
            String t = line.trim();
            while (t.startsWith(">")) t = t.substring(1).trim();
            while (t.endsWith(">")) t = t.substring(0, t.length() - 1).trim();
            Matcher m = SELECTOR_VAL_RE.matcher(t);
            if (m.matches()) {
                return Integer.parseInt(m.group(1), 16);
            }
        }
        return -1;
    }

    public synchronized String writeOw(int address, int value, int timeoutMs) throws IOException {
        String cmdStr = String.format(Locale.US, "write_ow %x %04x", address & 0xFFFF, value & 0xFFFF);
        return cmd(cmdStr, timeoutMs);
    }

    public int readSelector9340() throws IOException {
        return readOw(CameraUsb.SELECTOR_ADDR, 2500);
    }

    public int writeSelector9340(int value) throws IOException {
        if (value != 0 && value != 1) {
            throw new IOException("0x9340 只允许写入 0 或 1，实得 " + value);
        }
        writeOw(CameraUsb.SELECTOR_ADDR, value, 2500);
        sleep(300);
        int after = readOw(CameraUsb.SELECTOR_ADDR, 2500);
        if (after != value) {
            throw new IOException(String.format(Locale.US,
                    "0x9340 写入后回读不符：期望 0x%04X，实得 0x%04X", value, after));
        }
        return after;
    }

    public String ioStats() {
        return String.format(Locale.US, "tx=%dB rx=%dB getLC=%s lc=%d cls=%d int=%s fastErr=%d",
                txBytes, rxBytes, initialLineCoding, lastLineCodingRc, lastCtrlLineRc, intStateHex, fastInErrors);
    }

    public long getRxBytes() {
        return rxBytes;
    }

    public int getFastInErrors() {
        return fastInErrors;
    }

    @Override
    public synchronized void close() {
        boolean wasOpen = open;
        open = false;
        synchronized (rxLock) {
            rxLock.notifyAll();
        }
        if (wasOpen && conn != null) {
            try {
                setControlLineState(ctrlWIndex, 0x00);
            } catch (Throwable ignored) { }
        }
        try {
            if (conn != null && dataIface != null) conn.releaseInterface(dataIface);
        } catch (Throwable ignored) { }
        try {
            if (conn != null && commIface != null && commIface != dataIface) conn.releaseInterface(commIface);
        } catch (Throwable ignored) { }
        try {
            if (conn != null) conn.close();
        } catch (Throwable ignored) { }
        Thread rt = readerThread;
        readerThread = null;
        if (rt != null && rt != Thread.currentThread()) {
            try { rt.join(300); } catch (InterruptedException ignored) { Thread.currentThread().interrupt(); }
        }
        conn = null;
        active = null;
        commIface = null;
        dataIface = null;
        epIn = null;
        epOut = null;
        epInt = null;
    }

    @Override
    public boolean isOpen() {
        return open && conn != null;
    }

    @Override
    public String describe() {
        return String.format(Locale.US, "CDC %04X:%04X %s (%s)",
                dev.getVendorId(), dev.getProductId(),
                active != null ? active.summary() : "unopened",
                ioStats());
    }

    private static String toHex(byte[] b, int len) {
        StringBuilder sb = new StringBuilder(len * 2);
        for (int i = 0; i < len; i++) sb.append(String.format(Locale.US, "%02x", b[i] & 0xFF));
        return sb.toString();
    }

    private static void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
