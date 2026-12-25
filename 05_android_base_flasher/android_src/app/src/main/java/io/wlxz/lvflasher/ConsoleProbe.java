package io.wlxz.lvflasher;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * 串口就绪握手与全双工自动探测（严格只读）：
 *  1. 枚举 04DA:FFFE 的全部 USB 配置与 CDC 接口候选，优先尝试上次成功握手过的配置；
 *  2. 每个候选以真全双工（后台读线程预挂起 epIn）打开，执行 sync(裸 CR) → version / ver / CRLF；
 *  3. 若 0 字节无应答，依次尝试 CLEAR_FEATURE(ENDPOINT_HALT) + DTR/RTS 脉冲 + UsbRequest 异步 URB 探针；
 *  4. 失败时给出完整硬件诊断与明确排障提示（三键重进服务模式 / 拔插线）。
 *
 * 绝不触碰任何 Flash 地址，也不做任何写操作。
 */
final class ConsoleProbe {

    interface Wait { boolean cancelled(); }

    static final class Handshake {
        final String versionRaw;
        final boolean isS9;
        final boolean isFw0210;

        Handshake(String versionRaw, boolean isS9, boolean isFw0210) {
            this.versionRaw = versionRaw;
            this.isS9 = isS9;
            this.isFw0210 = isFw0210;
        }
    }

    private static volatile String lastGoodKey = null;

    private ConsoleProbe() { }

    static Handshake openAndHandshake(ConsoleLink link, long totalTimeoutMs, Engine.Log log, Wait w) throws IOException {
        List<ConsoleLink.Candidate> rawCands = ConsoleLink.listCandidates(link.device());
        if (log != null) {
            log.log(ConsoleLink.describeTopology(link.device()));
        }
        if (rawCands.isEmpty()) {
            throw new IOException(L.t("未找到可用的 CDC Bulk 接口（", "No usable CDC Bulk interface found (")
                    + ConsoleLink.describeTopology(link.device()) + ")");
        }

        List<ConsoleLink.Candidate> ordered = new ArrayList<>(rawCands.size());
        String preferred = lastGoodKey;
        if (preferred != null) {
            for (ConsoleLink.Candidate c : rawCands) {
                if (preferred.equals(c.summary())) ordered.add(c);
            }
        }
        for (ConsoleLink.Candidate c : rawCands) {
            if (!ordered.contains(c)) ordered.add(c);
        }

        long perCandBudget = ordered.size() > 1
                ? Math.max(4500L, totalTimeoutMs / ordered.size())
                : Math.max(6500L, totalTimeoutMs);

        StringBuilder diag = new StringBuilder();

        for (int idx = 0; idx < ordered.size(); idx++) {
            if (w.cancelled()) throw new IOException(L.t("已取消", "Cancelled"));
            ConsoleLink.Candidate cand = ordered.get(idx);
            if (log != null) {
                log.log(String.format(Locale.US, L.t("尝试接口 [%d/%d]：%s", "Trying interface [%d/%d]: %s"),
                        idx + 1, ordered.size(), cand.summary()));
            }
            try {
                openCandidateWithRetry(link, cand, 2500, log, w);
                if (log != null) {
                    log.log(L.t("已打开：", "Opened: ") + link.describe());
                }
                Handshake hs = handshakeOnOpenLink(link, perCandBudget, log, w);
                lastGoodKey = cand.summary();
                return hs;
            } catch (IOException e) {
                if (diag.length() > 0) diag.append(" | ");
                diag.append("#").append(idx + 1).append("→").append(link.ioStats());
                if (w.cancelled()) {
                    link.close();
                    throw new IOException("已取消");
                }
                link.close();
            }
        }

        throw new IOException(L.t(
                "USB 写通道已通但相机串口未回传数据（" + diag
                        + "）。请确认相机是通过【关机按住 回放+AF-ON+↓ 开机】进入的服务模式，或尝试拔插 USB / 重启相机后再试。",
                "USB OUT succeeded but camera serial returned 0 bytes (" + diag
                        + "). Verify camera entered Service Mode via [Playback+AF-ON+Down] on power-on, or replug USB / reboot camera."));
    }

    private static void openCandidateWithRetry(ConsoleLink link, ConsoleLink.Candidate cand,
                                               long timeoutMs, Engine.Log log, Wait w) throws IOException {
        long t0 = System.currentTimeMillis();
        IOException err = null;
        int n = 0;
        while (System.currentTimeMillis() - t0 < timeoutMs) {
            if (w.cancelled()) throw new IOException("已取消");
            n++;
            try {
                link.openCandidate(cand);
                return;
            } catch (IOException e) {
                err = e;
                if (log != null && n <= 2) {
                    log.log("打开接口重试（第 " + n + " 次）：" + e.getMessage());
                }
                link.close();
                try {
                    Thread.sleep(300);
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                    throw new IOException("已取消");
                }
            }
        }
        throw err != null ? err : new IOException("无法打开接口（超时）");
    }

    static Handshake handshakeOnOpenLink(ConsoleLink link, long timeoutMs, Engine.Log log, Wait w) throws IOException {
        long t0 = System.currentTimeMillis();
        String syncOut = link.sync(2, 160);
        if (log != null && !syncOut.isEmpty()) {
            log.log("sync 收到 " + syncOut.length() + " 字节：" + Engine.brief(syncOut));
            Handshake fromSync = tryParseVersion(syncOut);
            if (fromSync != null) return fromSync;
        }

        String last = syncOut;
        int attempt = 0;
        boolean didDtrPulse = false;
        boolean didClearHalt = false;
        boolean didAsyncProbe = false;

        while (System.currentTimeMillis() - t0 < timeoutMs) {
            if (w.cancelled()) throw new IOException("已取消");
            attempt++;

            String cmd = (attempt == 1) ? "version"
                    : (attempt == 2) ? "ver"
                    : "version\n";
            String raw;
            try {
                raw = link.cmd(cmd, 1100);
            } catch (IOException e) {
                if (w.cancelled()) throw new IOException("已取消");
                raw = "";
            }
            if (raw == null) raw = "";
            if (!raw.isEmpty()) last = raw;

            if (raw.indexOf('\u0015') >= 0) {
                if (log != null) log.log(L.t("检测到相机串口 NAK（0x15），发送 LF 自动恢复…",
                        "Camera NAK (0x15) detected; sending LF rescue..."));
                link.rescue(4, 220);
                continue;
            }

            Handshake parsed = tryParseVersion(raw);
            if (parsed != null) {
                if (log != null) {
                    log.log(L.t("串口握手成功（第 " + attempt + " 次，" + (System.currentTimeMillis() - t0) + " ms）",
                            "Serial handshake OK (attempt " + attempt + ", " + (System.currentTimeMillis() - t0) + " ms)"));
                }
                link.discard(80);
                return parsed;
            }

            if (ConsoleLink.endsWithPrompt(raw)) {
                link.discard(60);
                continue;
            }

            if (!didClearHalt && link.getRxBytes() == 0) {
                didClearHalt = true;
                link.clearEndpointHalts();
            }

            if (!didDtrPulse && link.getRxBytes() == 0) {
                didDtrPulse = true;
                if (log != null) log.log(L.t("0 字节应答，尝试清除 HALT + DTR/RTS 脉冲 + LF 唤醒…",
                        "0 bytes received; clearing HALT + pulsing DTR/RTS + LF wake..."));
                link.pulseDtrRts();
                String r = link.rescue(2, 160);
                if (!r.isEmpty()) last = r;
            } else if (!didAsyncProbe && link.getRxBytes() == 0) {
                didAsyncProbe = true;
                String asyncOut = link.probeWithAsyncUsbRequest(900);
                if (!asyncOut.isEmpty()) {
                    if (log != null) log.log("UsbRequest 异步读收到 " + asyncOut.length() + " 字节：" + Engine.brief(asyncOut));
                    last = asyncOut;
                    Handshake hs = tryParseVersion(asyncOut);
                    if (hs != null) return hs;
                }
            } else {
                String r = link.rescue(1, 160);
                if (!r.isEmpty()) last = r;
            }
        }

        throw new IOException("在 " + timeoutMs + " ms 内未收到有效 version 应答（"
                + (last.isEmpty() ? "0 字节" : ("最近收到：" + Engine.brief(last))) + "）");
    }

    static Handshake tryParseVersion(String raw) {
        if (raw == null || raw.isEmpty()) return null;
        String upper = Engine.stripAnsi(raw).toUpperCase(Locale.US);
        boolean hasVersionField = upper.contains("MODELNAME") || upper.contains("VERSION")
                || upper.contains("DC-S9") || upper.contains("DCS9");
        if (!hasVersionField) return null;
        boolean isS9 = upper.contains("DC-S9") || upper.contains("DCS9");
        boolean isFw0210 = upper.contains("0210");
        return new Handshake(raw, isS9, isFw0210);
    }
}
