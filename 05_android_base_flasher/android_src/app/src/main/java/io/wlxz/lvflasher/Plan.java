package io.wlxz.lvflasher;

import android.content.res.AssetManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * 底座载荷包：由 assets/plan.json + 二进制段组成，原样来自 LatentVenus 项目导出的计划。
 */
final class Plan {
    static final class Step {
        String name, kind, sha256;
        int stateBefore, stateAfter;
        long address, length, source;
        byte[] data;
    }

    static final class Blk {
        long load;
        long witness;
        int length;
        String sha256;
        byte[] data;
    }

    AssetManager am;
    JSONObject root;
    Blk handoff, fnv;
    long moduleTarget;
    byte[] module;
    long STAGE_SRC, STAGE_BACK, POINTER, POINTER_STOCK, MODULE_RECEIPT, MODULE_CTX, TRAMP_WITNESS,
            WITNESS, STATE, FNV_BASIS, ST_MAGIC, BLOCK_SIZE, CHUNK;
    int MAGIC, SENTINEL, STAGE_DONE;
    long[] SECTORS, BLOCKS;
    List<Step> install = new ArrayList<>();
    Map<Integer, List<Step>> uninstall = new HashMap<>();
    Map<Integer, long[]> flashStates = new HashMap<>();


    static volatile String stage = "start";
    static Plan load(AssetManager am) throws Exception {
        Plan p = new Plan();
        p.am = am;
        stage="plan.json";
        p.root = new JSONObject(new String(read(am, "plan.json"), "UTF-8"));
        if (!"lv-plan/1".equals(p.root.getString("schema"))) throw new IOException("plan.json schema 不符");
        stage="handoff";
        p.handoff = p.blk(p.root.getJSONObject("handoff"));
        stage="fnv";
        p.fnv = p.blk(p.root.getJSONObject("fnv"));
        p.MAGIC = (int) p.root.getJSONObject("fnv").getLong("magic");
        p.SENTINEL = (int) p.root.getJSONObject("fnv").getLong("sentinel");
        p.STAGE_DONE = p.root.getJSONObject("fnv").getInt("stage_done");
        JSONObject m = p.root.getJSONObject("module");
        p.moduleTarget = m.getLong("target");
        stage="S9PERS.BIN";
        p.module = read(am, m.getString("file"));
        shaCheck(p.module, m.getString("sha256"), "模块镜像");
        JSONObject c = p.root.getJSONObject("constants");
        p.STAGE_SRC = c.getLong("STAGE_SRC");
        p.STAGE_BACK = c.getLong("STAGE_BACK");
        p.POINTER = c.getLong("POINTER");
        p.POINTER_STOCK = c.getLong("POINTER_STOCK");
        p.MODULE_RECEIPT = c.getLong("MODULE_RECEIPT");
        p.MODULE_CTX = c.getLong("MODULE_CTX");
        p.TRAMP_WITNESS = c.getLong("TRAMP_WITNESS");
        p.WITNESS = c.getLong("WITNESS");
        p.STATE = c.getLong("STATE");
        p.FNV_BASIS = c.getLong("FNV_BASIS");
        p.ST_MAGIC = c.getLong("ST_MAGIC");
        p.BLOCK_SIZE = c.getLong("BLOCK_SIZE");
        p.CHUNK = c.getLong("CHUNK");
        p.SECTORS = longs(c.getJSONArray("SECTORS"));
        p.BLOCKS = longs(c.getJSONArray("BLOCKS"));
        stage="fields";
        JSONArray ins = p.root.getJSONArray("install");
        
        for (int i = 0; i < ins.length(); i++) { stage = "install@" + i; p.install.add(p.step(ins.getJSONObject(i))); }
        JSONObject un = p.root.getJSONObject("uninstall");
        for (String k : new String[]{"1", "2", "3", "4", "5", "6", "7", "8"}) {
            JSONArray a = un.getJSONArray(k);
            List<Step> l = new ArrayList<>();
            for (int i = 0; i < a.length(); i++) { stage = "uninstall" + k + "@" + i; l.add(p.step(a.getJSONObject(i))); }
            p.uninstall.put(Integer.parseInt(k), l); stage="uninstall:"+k;
        }
        stage="flash_states";
        JSONObject fs = p.root.getJSONObject("flash_states");
        for (int s = 0; s <= 8; s++) {
            JSONArray a = fs.getJSONArray(String.valueOf(s));
            long[] v = new long[a.length()];
            for (int i = 0; i < v.length; i++) v[i] = parseUint32(a.getString(i));
            p.flashStates.put(s, v);
        }
        // 步表一致性：安装链首尾相接 0→8，卸载每状态链首尾相接 n→0
        int cur = 0;
        for (Step s : p.install) {
            if (s.stateBefore != cur) throw new IOException("安装链断层 @" + s.name);
            cur = s.stateAfter;
        }
        if (cur != 8) throw new IOException("安装链终点不是 8");
        for (int n = 1; n <= 8; n++) {
            int c2 = n;
            for (Step s : p.uninstall.get(n)) {
                if (s.stateBefore != c2) throw new IOException("卸载链断层 " + n + " @" + s.name);
                c2 = s.stateAfter;
            }
            if (c2 != 0) throw new IOException("卸载链 " + n + " 未回到 0");
        }
        return p;
    }

    private Blk blk(JSONObject o) throws Exception {
        Blk b = new Blk();
        b.load = o.getLong("load");
        b.witness = o.optLong("witness", 0);
        b.length = o.getInt("length");
        int padded = o.optInt("padded", b.length);
        b.sha256 = o.getString("sha256");
        byte[] raw = read(am, o.getString("file"));
        // handoff.bin 在导出时按 8 字节对齐补零（492 → 496），计划记录的 length/sha256 只覆盖有效部分
        if (raw.length == padded && padded >= b.length) {
            if (padded > b.length) {
                for (int i = b.length; i < padded; i++) {
                    if (raw[i] != 0) throw new IOException(o.getString("file") + " 对齐补位不是 0 @+" + i);
                }
            }
            b.data = Arrays.copyOf(raw, b.length);
        } else if (raw.length == b.length) {
            b.data = raw;
        } else {
            throw new IOException(o.getString("file") + " 长度不符（文件 " + raw.length + "，计划 " + b.length + "，对齐 " + padded + "）");
        }
        shaCheck(b.data, b.sha256, o.getString("file"));
        return b;
    }

    private Step step(JSONObject o) throws Exception {
        Step s = new Step();
        s.name = o.getString("name");
        s.kind = o.getString("kind");
        s.stateBefore = o.getInt("state_before");
        s.stateAfter = o.getInt("state_after");
        s.address = o.getLong("address");
        s.length = o.getLong("length");
        s.source = o.getLong("source");
        s.sha256 = o.getString("sha256");
        String fn = "sec_" + s.name + "_" + String.format(Locale.US, "%08X", s.address) + ".bin";
        stage="read:"+fn+" (step "+s.name+")";
        s.data = read(am, fn);
        if (s.data.length != s.length) throw new IOException(fn + " 长度不符");
        shaCheck(s.data, s.sha256, fn);
        return s;
    }

    private static long parseUint32(String raw) {
        String s = raw == null ? "" : raw.trim();
        if (s.startsWith("0x") || s.startsWith("0X")) {
            return Long.parseLong(s.substring(2), 16) & 0xFFFFFFFFL;
        }
        return Long.decode(s) & 0xFFFFFFFFL;
    }

    private static long[] longs(JSONArray a) throws Exception {
        long[] v = new long[a.length()];
        for (int i = 0; i < a.length(); i++) v[i] = a.getLong(i);
        return v;
    }

    static byte[] read(AssetManager am, String name) throws IOException {
        try (InputStream in = am.open(name)) {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) bo.write(buf, 0, n);
            return bo.toByteArray();
        }
    }

    static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder(b.length * 2);
        for (byte x : b) sb.append(String.format("%02x", x & 0xFF));
        return sb.toString();
    }

    static String sha256(byte[] b) throws IOException {
        try {
            return hex(MessageDigest.getInstance("SHA-256").digest(b));
        } catch (Exception e) {
            throw new IOException(e);
        }
    }

    static void shaCheck(byte[] data, String want, String label) throws IOException {
        if (!sha256(data).equalsIgnoreCase(want)) throw new IOException(label + " SHA-256 不符");
    }
}
