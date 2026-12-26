package io.wlxz.lvflasher;

import android.content.Context;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Arrays;
import java.util.Date;
import java.util.Locale;

/**
 * 底座刷写引擎：把 LatentVenus 项目的「state8 持久底座」安装/卸载流程整体搬到手机上。
 *
 * 全部通过控制台串口 CDC（04DA:FFFE）完成，不外挂主机、不需要 adb：
 *   - 经服务模式写 9340=1 打开 RAM 串口（ServiceLink）
 *   - 串口上用 HJ Shell 指令：dq / eq / 模块触发
 *   - 三块持久化区的 FNV 指纹识别当前 Flash 状态 0..8
 *   - 八步安装链 0→8、卸载链 n→0（state8 先 revert-1）
 *
 * 每次改动都是对七个白名单扇区（512 字节）的整页写，写前先备份到应用私有目录，
 * 写后整页读回逐字节比对；每一步都用整块 FNV 复核进度。
 */
final class Engine {
    interface Log { void log(String s); }

    static final long RAM_LO = 0x10F926000L, RAM_HI = 0x120000000L;
    static final long HOLE_LO = 0x11F502240L, HOLE_HI = 0x11F503000L, FNV_LO = 0x11F503000L, FNV_HI = 0x11F503200L;
    static final int PAGE = 512;
    static final int OP_WRITE = 1, OP_READ = 2, OP_PROBE = 3;
    static final int ST_OK = 0x53394E50;

    final Context ctx;
    final Plan plan;
    final ConsoleLink link;
    final Log log;
    File backupDir;

    Engine(Context ctx, Plan plan, ConsoleLink link, Log log) {
        this.ctx = ctx;
        this.plan = plan;
        this.link = link;
        this.log = log;
        File base = ctx.getExternalFilesDir(null);
        backupDir = new File(base != null ? base : ctx.getFilesDir(), "backup");
    }

    // ============================================================ 串口基础 ===

    String cmd(String s, int waitMs) throws IOException {
        String r = link.cmd(s, waitMs);
        return r == null ? "" : r;
    }

    static String stripAnsi(String s) {
        return s.replace("\u001b[0m", "").replaceAll("\u001b\\[[0-9;]*[A-Za-z]", "");
    }

    static String brief(String s) {
        s = stripAnsi(s).replace("\r", " ").replace("\n", " ").trim();
        return s.length() > 160 ? s.substring(0, 160) + "…" : s;
    }

    /**
     * 执行一条可能耗时较长的指令：
     * 先发送命令并等待首段应答，随后被动读取串口数据（不再发送多余的空 CR 打断模块），
     * 直到命中 stop 正则、收到结尾提示符 `>`、或达到 timeoutMs 超时。
     */
    private String longCmd(String command, int timeoutMs, java.util.regex.Pattern stop) throws IOException {
        String r = link.cmd(command, Math.min(800, timeoutMs));
        StringBuilder sb = new StringBuilder(r == null ? "" : r);
        long t0 = System.currentTimeMillis();
        while (true) {
            String s = stripAnsi(sb.toString()).replace("\r", "");
            boolean prompt = ConsoleLink.endsWithPrompt(sb.toString());
            if (stop != null) {
                if (stop.matcher(s).find()) break;
                if (prompt && s.indexOf('\n') >= 0) break;
            } else if (prompt) {
                break;
            }
            if (System.currentTimeMillis() - t0 > timeoutMs) {
                throw new IOException("指令超时：" + command + "（" + brief(sb.toString()) + "）");
            }
            if (Thread.currentThread().isInterrupted()) throw new IOException("已取消");
            String more = link.readChunk(400);
            if (more != null && !more.isEmpty()) {
                sb.append(more);
            }
        }
        return sb.toString();
    }

    static final java.util.regex.Pattern DQ_RE = java.util.regex.Pattern.compile(
            "(?i)(?:0x)?[0-9a-fA-F]{6,16}:\\s*([0-9a-fA-F]{16})\\s+([0-9a-fA-F]{16})");
    static final java.util.regex.Pattern HEX16 = java.util.regex.Pattern.compile("(?i)\\b[0-9a-fA-F]{16}\\b");
    static final java.util.regex.Pattern NATIVE_RE = java.util.regex.Pattern.compile("S9_NATIVE_RESULT_(-?[0-9]+)");

    static long[] parseDq(String raw) {
        String s = stripAnsi(raw);
        java.util.regex.Matcher m = DQ_RE.matcher(s);
        long[] last = null;
        while (m.find()) {
            try { last = new long[]{Long.parseUnsignedLong(m.group(1), 16), Long.parseUnsignedLong(m.group(2), 16)}; } catch (Exception ignored) { }
        }
        if (last != null) return last;
        java.util.ArrayList<Long> all = new java.util.ArrayList<>();
        m = HEX16.matcher(s);
        while (m.find()) {
            try { all.add(Long.parseUnsignedLong(m.group(), 16)); } catch (Exception ignored) { }
        }
        if (all.size() < 2) return null;
        return new long[]{all.get(all.size() - 2), all.get(all.size() - 1)};
    }

    /** dq <addr>：应答形如 "dq 11e5aa800\r\n11E5AA800: 0000000031445246 0000000200000000\r\n>"，并校验返回地址。 */
    long[] dq(long addr) throws IOException {
        String raw = cmd("dq " + Long.toHexString(addr), 2000);
        long[] v = parseDqChecked(raw, addr);
        if (v == null) {
            // 终端的首字节丢失 / 半行残包：读尽残留后补发一次
            String junk = link.readAll(60);
            raw = raw + junk + cmd("dq " + Long.toHexString(addr), 2500);
            v = parseDqChecked(raw, addr);
        }
        if (v == null) throw new IOException("dq 0x" + Long.toHexString(addr) + " 解析失败：" + brief(raw));
        return v;
    }

    static long[] parseDqChecked(String raw, long expectedAddr) {
        String s = stripAnsi(raw);
        java.util.regex.Matcher m = java.util.regex.Pattern.compile(
                "(?i)(?:0x)?([0-9a-fA-F]{6,16}):\\s*([0-9a-fA-F]{16})\\s+([0-9a-fA-F]{16})").matcher(s);
        long[] matched = null;
        while (m.find()) {
            try {
                long a = Long.parseUnsignedLong(m.group(1), 16);
                if (a == expectedAddr) {
                    matched = new long[]{Long.parseUnsignedLong(m.group(2), 16), Long.parseUnsignedLong(m.group(3), 16)};
                }
            } catch (Exception ignored) { }
        }
        if (matched != null) return matched;
        return parseDq(raw);
    }

    static void putLe(byte[] b, int off, long v) {
        for (int i = 0; i < 8; i++) b[off + i] = (byte) (v >>> (8 * i));
    }

    static long getLe(byte[] b, int off) {
        long v = 0;
        for (int i = 7; i >= 0; i--) v = (v << 8) | (b[off + i] & 0xFFL);
        return v;
    }

    static int getLe32(byte[] b, int off) {
        return b[off] & 0xFF | (b[off + 1] & 0xFF) << 8 | (b[off + 2] & 0xFF) << 16 | (b[off + 3] & 0xFF) << 24;
    }

    static void putLe32(byte[] b, int off, int v) {
        b[off] = (byte) v;
        b[off + 1] = (byte) (v >>> 8);
        b[off + 2] = (byte) (v >>> 16);
        b[off + 3] = (byte) (v >>> 24);
    }

    /** 读一整段（一次 dq 固定回 16 字节，按 16 字节步进，效率翻倍）。 */
    byte[] dqBytes(long addr, int len) throws IOException {
        if (len <= 0 || len % 8 != 0 || addr % 8 != 0) throw new IOException("dqBytes 参数非法");
        byte[] out = new byte[len];
        for (int off = 0; off < len; off += 16) {
            long[] v = dq(addr + off);
            putLe(out, off, v[0]);
            if (off + 8 < len) {
                putLe(out, off + 8, v[1]);
            }
        }
        return out;
    }

    /** eq <addr> <qword>：真机控制台单行单命令。 */
    void eq(long addr, long val) throws IOException {
        String raw = cmd(String.format(Locale.US, "eq %x %016x", addr, val), 2000);
        String s = stripAnsi(raw).toLowerCase(Locale.US);
        if (s.contains("error") || s.contains("fail") || s.contains("invalid")) {
            throw new IOException("eq 0x" + Long.toHexString(addr) + " 失败：" + brief(raw));
        }
        // 首条指令被吞掉首字符（"eq" → "q"）时，补发一次
        if (!s.contains("ok") && !s.contains("done") && s.trim().length() < 40 && s.contains("q ")) {
            raw = cmd(String.format(Locale.US, "eq %x %016x", addr, val), 2500);
            s = stripAnsi(raw).toLowerCase(Locale.US);
            if (s.contains("error") || s.contains("fail") || s.contains("invalid")) {
                throw new IOException("eq 0x" + Long.toHexString(addr) + " 失败：" + brief(raw));
            }
        }
    }

    void eqBytes(long addr, byte[] data) throws IOException {
        if (addr % 8 != 0) throw new IOException("eqBytes 地址未对齐");
        for (int off = 0; off < data.length; off += 8) {
            long v = 0;
            for (int i = 7; i >= 0; i--) {
                v <<= 8;
                if (off + i < data.length) v |= (data[off + i] & 0xFFL);
            }
            eq(addr + off, v);
        }
    }

    /** 一次原生调用 + 一条 echo ${_STAT}（STAT 一次性，取过即 0）。 */
    static int parseNative(String raw) {
        String s = stripAnsi(raw);
        java.util.regex.Matcher m = NATIVE_RE.matcher(s);
        if (m.find()) return Integer.parseInt(m.group(1));
        for (String line : s.split("\n")) {
            String t = line.trim();
            if (t.isEmpty() || t.contains("echo") || t.contains("_STAT") || t.equals(">")) continue;
            t = t.replace("\u001b[0m", "").trim();
            while (t.startsWith(">")) t = t.substring(1).trim();
            if (t.matches("[0-9A-Fa-f]{1,8}")) {
                long v = Long.parseLong(t, 16);
                if (v >= 0x80000000L) v -= 0x100000000L;
                return (int) v;
            }
            if (t.matches("-?[0-9]+")) {
                long v = Long.parseLong(t);
                if (v >= 0x80000000L) v -= 0x100000000L;
                return (int) v;
            }
        }
        return Integer.MIN_VALUE;
    }

    // ============================================================ 识别身份 / 指针 ============================================================

    String identify() throws IOException {
        String raw = cmd("version", 3000);
        String s = stripAnsi(raw).toUpperCase(Locale.US);
        if (!(s.contains("DC-S9") || s.contains("DCS9")) || !s.contains("0210")) {
            throw new IOException("机型/固件闸门不通过：未识别到 DC-S9 FW 0210（" + brief(raw) + "）");
        }
        return "DC-S9 FW 0210";
    }

    long readPointer() throws IOException {
        return getLe(dqBytes(plan.POINTER, 8), 0);
    }

    void restorePointer() throws IOException {
        eqBytes(plan.POINTER, le(plan.POINTER_STOCK, 8));
        for (int i = 0; i < 4; i++) {
            if (readPointer() == plan.POINTER_STOCK) return;
            sleep(50);
        }
        throw new IOException("分派指针还原失败：读到 0x" + Long.toHexString(readPointer())
                + "，应为 0x" + Long.toHexString(plan.POINTER_STOCK));
    }

    void point(long target) throws IOException {
        if (!(RAM_LO <= target && target <= RAM_HI)) throw new IOException("目标不在 RAM 窗口");
        if (target % 4 != 0) throw new IOException("目标未 4 字节对齐");
        eqBytes(plan.POINTER, le(target, 8));
        for (int i = 0; i < 4; i++) {
            if (readPointer() == target) { sleep(50); return; }
            sleep(50);
        }
        throw new IOException("指针槽回读不符：写 0x" + Long.toHexString(target) + " 读 0x" + Long.toHexString(readPointer()));
    }

    static byte[] le(long v, int n) {
        byte[] b = new byte[n];
        for (int i = 0; i < n; i++) b[i] = (byte) (v >>> (8 * i));
        return b;
    }

    static void sleep(long ms) {
        try { Thread.sleep(ms); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
    }

    // ============================================================ 蹦床 / 触发 ============================================================

    /** 写蹦床代码体（补零到 8 的倍数）并整段回读比对。 */
    void writeTramp(Plan.Blk blk) throws IOException {
        int padded = (blk.length + 7) / 8 * 8;
        byte[] blob = Arrays.copyOf(blk.data, padded);
        eqBytes(blk.load, blob);
        byte[] back = dqBytes(blk.load, padded);
        if (!Arrays.equals(back, blob)) throw new IOException("蹦床回读不符 @0x" + Long.toHexString(blk.load));
    }

    /** 发布参数块到 STATE（先清见证区，再整块写入参数）。 */
    void publish(long witnessAddr, int clearBytes, long addr, byte[] payload) throws IOException {
        if (clearBytes > 0) eqBytes(witnessAddr, new byte[clearBytes]);
        eqBytes(addr, payload);
    }

    /** 一次模块调用：清见证 → 指针指向 load → 原生调用 → 还原指针。 */
    int invoke(long load, long witnessAddr, int clearBytes, int nativeWaitMs) throws IOException {
        eqBytes(witnessAddr, new byte[clearBytes]);
        point(load);
        int nativeVal = Integer.MIN_VALUE;
        try {
            longCmd("avio_lut_read_test", nativeWaitMs, NATIVE_RE);
            String echo = longCmd("echo ${_STAT}", 6000, NATIVE_RE);
            nativeVal = parseNative(echo);
        } finally {
            restorePointer();
        }
        return nativeVal;
    }

    // ============================================================ 页请求（模块交接） ============================================================

    static byte[] pageRequest(int op, long sector, int length, long ptr) {
        byte[] b = new byte[24];
        putLe32(b, 0, op);
        putLe32(b, 4, (int) sector);
        putLe32(b, 8, length);
        putLe32(b, 12, 0);
        putLe(b, 16, ptr);
        return b;
    }

    /** 发布 24 字节页请求并触发，校验回执 [op,status,length,sector]。 */
    int[] requestPage(byte[] raw, int expectOp, long sector, int length) throws IOException {
        eqBytes(plan.MODULE_RECEIPT, new byte[16]);
        eqBytes(plan.MODULE_CTX, raw);
        byte[] echo = dqBytes(plan.MODULE_CTX, raw.length);
        if (!Arrays.equals(echo, raw)) throw new IOException("请求块回读不符");
        eqBytes(plan.TRAMP_WITNESS, new byte[32]);
        point(plan.handoff.load);
        try {
            longCmd("avio_lut_read_test", 8000, null);
            longCmd("echo ${_STAT}", 6000, null);
        } finally {
            restorePointer();
        }
        byte[] receipt = dqBytes(plan.MODULE_RECEIPT, 16);
        int op = getLe32(receipt, 0), status = getLe32(receipt, 4), len = getLe32(receipt, 8), sec = getLe32(receipt, 12);
        if (op != expectOp || status != ST_OK || len != length || ((long) sec & 0xFFFFFFFFL) != (sector & 0xFFFFFFFFL)) {
            throw new IOException(String.format(Locale.US,
                    "页回执不符：op=%d status=0x%08X len=%d sector=0x%08X（期望 op=%d status=0x%08X len=%d sector=0x%08X）",
                    op, status, len, sec, expectOp, ST_OK, length, sector));
        }
        return new int[]{op, status, len, sec};
    }

    /** 写一页 512 字节到扇区地址，然后经模块读回逐字节比对。 */
    void writePage(long address, byte[] data) throws IOException {
        if (data.length != PAGE) throw new IOException("页长度必须 512");
        eqBytes(plan.STAGE_SRC, data);
        requestPage(pageRequest(OP_WRITE, address, PAGE, plan.STAGE_SRC), OP_WRITE, address, PAGE);
        byte[] back = readPage(address, plan.STAGE_BACK);
        if (!Arrays.equals(back, data)) {
            int first = 0;
            while (first < PAGE && back[first] == data[first]) first++;
            throw new IOException(String.format(Locale.US, "页 0x%08X 读回不符 @+0x%X got=%02x want=%02x", address, first, back[first] & 0xFF, data[first] & 0xFF));
        }
    }

    /** 经模块读一页到 RAM 暂存（dest），再从 RAM 读出来。 */
    byte[] readPage(long address, long dest) throws IOException {
        requestPage(pageRequest(OP_READ, address, PAGE, dest), OP_READ, address, PAGE);
        return dqBytes(dest, PAGE);
    }

    // ============================================================ RAM 读写与临时区 ============================================================

    void writeRam(long base, byte[] data) throws IOException {
        if (base % 8 != 0) throw new IOException("RAM 地址未对齐");
        int off = 0;
        while (off < data.length) {
            int step = Math.min(0x400, data.length - off);
            step -= step % 8;
            if (step <= 0) step = data.length - off;
            eqBytes(base + off, Arrays.copyOfRange(data, off, off + step));
            off += step;
        }
    }

    byte[] readRam(long base, int len) throws IOException {
        return dqBytes(base, len);
    }

    void clearScratch() throws IOException {
        for (long[] r : new long[][]{{HOLE_LO, HOLE_HI}, {FNV_LO, FNV_HI}}) {
            byte[] zeros = new byte[(int) (r[1] - r[0])];
            writeRam(r[0], zeros);
            byte[] back = readRam(r[0], zeros.length);
            if (!Arrays.equals(back, zeros)) throw new IOException("暂存区清零后仍有非零 @0x" + Long.toHexString(r[0]));
        }
        log.log("暂存区已清零并复验全零（0x" + Long.toHexString(HOLE_LO) + "…0x" + Long.toHexString(FNV_HI) + "）");
    }

    /** 装载 S9PERS 模块镜像到 TARGET，回读比对，然后用 probe 请求自检。 */
    void loadModule() throws IOException {
        clearScratch();
        writeRam(plan.moduleTarget, plan.module);
        byte[] back = readRam(plan.moduleTarget, plan.module.length);
        if (!Arrays.equals(back, plan.module)) throw new IOException("模块镜像回读不符");
        log.log("模块镜像已装载并回读一致（" + plan.module.length + " 字节 @0x" + Long.toHexString(plan.moduleTarget) + "）");
        long probeSector = plan.SECTORS[0];
        requestPage(pageRequest(OP_PROBE, probeSector, PAGE, 0), OP_PROBE, probeSector, PAGE);
        log.log("模块自检 probe 通过 @0x" + Long.toHexString(probeSector));
    }

    // ============================================================ 状态指纹（整块 FNV） ============================================================

    static final class FnvChunk {
        int observed, nativeValue, done;
    }

    /** 调一次 S9FREAD 算一段 flash 的 FNV（进位状态由调用方给）。 */
    FnvChunk runChunk(long src, long length, int fnvState) throws IOException {
        writeTramp(plan.fnv);
        byte[] param = new byte[40];
        putLe(param, 0, src);
        putLe(param, 8, length);
        putLe32(param, 16, fnvState);
        putLe(param, 24, 0);
        putLe(param, 32, 0);
        // 见证区与本机不同段（fnv.witness=0x11E5AA700，参数块在 STATE），32 字节即使与时代模块共用也无害
        eqBytes(plan.STATE, param);
        Plan.Blk fb = plan.fnv;
        int nativeVal = invoke(fb.load, fb.witness, 32, 12000);
        byte[] witness = dqBytes(fb.witness, 16);
        byte[] out = dqBytes(plan.STATE, 40);
        FnvChunk r = new FnvChunk();
        r.observed = getLe32(out, 16);
        r.done = (int) getLe(out, 32);
        r.nativeValue = nativeVal;
        int magic = getLe32(witness, 0), stage = getLe32(witness, 4);
        if (magic != plan.MAGIC) {
            throw new IOException("分片未执行 @0x" + Long.toHexString(src) + "（见证魔数未写入）");
        }
        if (stage != plan.STAGE_DONE || nativeVal != plan.SENTINEL) {
            throw new IOException(String.format(Locale.US, "分片执行异常 @0x%X：stage=0x%X native=0x%X lastret=0x%X",
                    src, stage, nativeVal, getLe32(witness, 8)));
        }
        if (r.done != length) throw new IOException("分片字节数不符 " + r.done + " != " + length);
        return r;
    }

    /** 读三块持久化区的 FNV，返回三元组（任一失败抛错）。 */
    long[] triplet() throws IOException {
        long[] out = new long[plan.BLOCKS.length];
        for (int b = 0; b < plan.BLOCKS.length; b++) {
            long base = plan.BLOCKS[b];
            long size = plan.BLOCK_SIZE;
            int state = (int) plan.FNV_BASIS;
            long off = 0;
            while (off < size) {
                long n = Math.min(plan.CHUNK, size - off);
                FnvChunk c = runChunk(base + off, n, state);
                state = c.observed;
                off += n;
            }
            out[b] = state & 0xFFFFFFFFL;
            log.log("块 " + b + " 整块 FNV " + String.format("%08X", out[b]));
        }
        return out;
    }

    int identifyState(long[] t) {
        for (java.util.Map.Entry<Integer, long[]> e : plan.flashStates.entrySet()) {
            if (Arrays.equals(e.getValue(), t)) return e.getKey();
        }
        return -1;
    }

    String fmt(long[] t) {
        StringBuilder sb = new StringBuilder();
        for (long v : t) sb.append(sb.length() > 0 ? " / " : "").append(String.format("%08X", v));
        return sb.toString();
    }

    // ============================================================ 备份 ============================================================

    /** 首次读写前备份七个白名单扇区到应用私有目录；已有且长度正确的跳过。 */
    int backupSectors() throws IOException {
        if (!backupDir.exists() && !backupDir.mkdirs()) throw new IOException("无法创建备份目录");
        int done = 0;
        for (long sec : plan.SECTORS) {
            File f = new File(backupDir, String.format(Locale.US, "sector_%08X.bin", sec));
            if (f.exists() && f.length() == PAGE) continue;
            byte[] data = readPage(sec, plan.STAGE_BACK);
            try (FileOutputStream fo = new FileOutputStream(f)) {
                fo.write(data);
            }
            done++;
            log.log(String.format(Locale.US, "备份 0x%08X → %s", sec, f.getName()));
        }
        log.log("备份目录：" + backupDir.getAbsolutePath() + "（本次新备份 " + done + " 个扇区）");
        return done;
    }

    byte[] backupOf(long sec) throws IOException {
        File f = new File(backupDir, String.format(Locale.US, "sector_%08X.bin", sec));
        if (!f.exists()) return null;
        byte[] b = new byte[(int) f.length()];
        try (java.io.FileInputStream fi = new java.io.FileInputStream(f)) {
            int off = 0, n;
            while (off < b.length && (n = fi.read(b, off, b.length - off)) > 0) off += n;
            if (off != b.length) return null;
        }
        return b;
    }

    // ============================================================ 主流程 ============================================================

    static final class Result {
        int stateBefore = -1, stateAfter = -1;
        int stepsDone = 0;
        boolean pointerOk;
    }

    /** 完整刷入：识别 → 装载模块 → 自检 → 备份 → 探测 → 逐步写入 → 复核。 */
    Result install() throws IOException {
        Result r = new Result();
        identify();
        loadModule();
        backupSectors();
        long[] t = triplet();
        int cur = identifyState(t);
        r.stateBefore = cur;
        log.log("整块 FNV：" + fmt(t) + " → State " + cur);
        if (cur == 8) {
            r.stateAfter = 8;
            log.log("已处于 State 8（底座已刷入），无需重复写入");
            return r;
        }
        if (cur < 0 || cur > 7) throw new IOException("当前 Flash 状态不可识别（" + cur + "），拒绝写入");
        try {
            for (Plan.Step s : plan.install) {
                if (s.stateBefore < cur) continue;
                log.log("[" + s.name + "] state " + s.stateBefore + "→" + s.stateAfter + " 扇区 0x" + String.format(Locale.US, "%08X", s.address));
                writeRam(plan.STAGE_SRC, s.data);
                writePage(s.address, s.data);
                r.stepsDone++;
                long[] now = triplet();
                int st = identifyState(now);
                if (st != s.stateAfter) {
                    throw new IOException("步骤后状态不符：" + s.name + " 期望 " + s.stateAfter + " 实测 " + st + "（" + fmt(now) + "）");
                }
                log.log("   " + s.name + " 写入并读回一致，整块复核 State " + st);
            }
        } finally {
            try { restorePointer(); } catch (Exception ignored) { }
            try { clearScratch(); } catch (Exception ignored) { }
        }
        r.stateAfter = 8;
        return r;
    }

    /** 卸载/还原：从当前状态步进回到 State 0。 */
    Result uninstall() throws IOException {
        Result r = new Result();
        identify();
        loadModule();
        backupSectors();
        long[] t = triplet();
        int cur = identifyState(t);
        r.stateBefore = cur;
        log.log("整块 FNV：" + fmt(t) + " → State " + cur);
        if (cur == 0) {
            r.stateAfter = 0;
            log.log("已处于原厂 State 0，无需还原");
            return r;
        }
        if (cur < 1 || cur > 8) throw new IOException("当前 Flash 状态不可识别（" + cur + "），拒绝写入");
        java.util.List<Plan.Step> steps = plan.uninstall.get(cur);
        try {
            for (Plan.Step s : steps) {
                log.log("[" + s.name + "] state " + s.stateBefore + "→" + s.stateAfter + " 扇区 0x" + String.format(Locale.US, "%08X", s.address));
                writeRam(plan.STAGE_SRC, s.data);
                writePage(s.address, s.data);
                r.stepsDone++;
                long[] now = triplet();
                int st = identifyState(now);
                if (st != s.stateAfter) {
                    throw new IOException("步骤后状态不符：" + s.name + " 期望 " + s.stateAfter + " 实测 " + st + "（" + fmt(now) + "）");
                }
                log.log("   " + s.name + " 写入并读回一致，整块复核 State " + st);
            }
        } finally {
            try { restorePointer(); } catch (Exception ignored) { }
            try { clearScratch(); } catch (Exception ignored) { }
        }
        r.stateAfter = 0;
        return r;
    }

    /** 只看状态：识别 → 装载模块 → 探测三块 FNV → 还原指针与临时区。 */
    int probeState() throws IOException {
        identify();
        loadModule();
        try {
            long[] t = triplet();
            int st = identifyState(t);
            log.log("整块 FNV：" + fmt(t) + " → State " + st);
            return st;
        } finally {
            try { restorePointer(); } catch (Exception ignored) { }
            try { clearScratch(); } catch (Exception ignored) { }
        }
    }

    /** 只读备份当前七扇区。 */
    int backupOnly() throws IOException {
        identify();
        loadModule();
        try {
            return backupSectors();
        } finally {
            try { restorePointer(); } catch (Exception ignored) { }
            try { clearScratch(); } catch (Exception ignored) { }
        }
    }
}
