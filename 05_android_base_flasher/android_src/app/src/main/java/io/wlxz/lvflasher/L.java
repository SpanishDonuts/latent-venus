package io.wlxz.lvflasher;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.Locale;

/**
 * 零依赖中英双语支持：
 * - 默认自动跟随系统语言（zh* 显示中文，其余显示英文）；
 * - 支持应用内一键切换中文 / English 并持久化至 SharedPreferences。
 */
public final class L {

    private static final String PREF = "lv_prefs";
    private static final String KEY_LANG = "lang"; // "auto" | "zh" | "en"

    private static volatile boolean zh = detectSystemZh();

    private L() {}

    private static boolean detectSystemZh() {
        String lang = Locale.getDefault().getLanguage();
        return lang != null && lang.toLowerCase(Locale.US).startsWith("zh");
    }

    public static void init(Context ctx) {
        if (ctx == null) {
            zh = detectSystemZh();
            return;
        }
        SharedPreferences sp = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE);
        String saved = sp.getString(KEY_LANG, "auto");
        if ("zh".equals(saved)) {
            zh = true;
        } else if ("en".equals(saved)) {
            zh = false;
        } else {
            zh = detectSystemZh();
        }
    }

    public static boolean isZh() {
        return zh;
    }

    public static void toggle(Context ctx) {
        zh = !zh;
        if (ctx != null) {
            ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE)
                    .edit()
                    .putString(KEY_LANG, zh ? "zh" : "en")
                    .apply();
        }
    }

    /** 显式测试/覆写接口（供离线单测使用）。 */
    static void setZhForTest(boolean useZh) {
        zh = useZh;
    }

    /** 按当前语言返回中文或英文文案。 */
    public static String t(String zhText, String enText) {
        return zh ? zhText : enText;
    }
}
