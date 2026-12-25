package io.wlxz.lvflasher;

import android.app.AlertDialog;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.PorterDuff;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * 标准 Google Material Design 3（Material You）零依赖 UI 工厂。
 *
 * 严格遵循 M3 规范：
 * - 色板：Surface / Surface Container / Primary / Secondary Container / Tertiary / Warning / Error
 * - 形状：Full Pill (按钮/芯片)、28dp (Hero/Dialog)、20dp (卡片)、16dp (内部提示块)、12dp (键帽)
 * - 字体：Roboto Medium / Regular（sans-serif-medium / sans-serif），统一 includeFontPadding=false
 * - 交互：所有可点击控件均提供标准 RippleDrawable 水波纹反馈与完整 disabled 视觉状态
 */
final class Ui {

    final Context c;
    final Typeface fontRegular;
    final Typeface fontMedium;
    final Typeface fontMono;

    Ui(Context c) {
        this.c = c;
        this.fontRegular = Typeface.create("sans-serif", Typeface.NORMAL);
        this.fontMedium = Typeface.create("sans-serif-medium", Typeface.NORMAL);
        this.fontMono = Typeface.MONOSPACE;
    }

    int col(int resId) {
        return c.getColor(resId);
    }

    int dp(float v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, c.getResources().getDisplayMetrics()));
    }

    int alphaColor(int color, int alpha) {
        return Color.argb(alpha, Color.red(color), Color.green(color), Color.blue(color));
    }

    // ------------------------------------------------------------ Drawable 形状与波纹 ---

    GradientDrawable rounded(int fillColor, int strokeColor, float strokeDp, float radiusDp) {
        GradientDrawable d = new GradientDrawable();
        d.setShape(GradientDrawable.RECTANGLE);
        d.setColor(fillColor);
        d.setCornerRadius(dp(radiusDp));
        if (strokeDp > 0 && strokeColor != 0) {
            d.setStroke(Math.max(1, dp(strokeDp)), strokeColor);
        }
        return d;
    }

    Drawable rippleRounded(int normalFill, int disabledFill, int strokeColor, float strokeDp,
                           float radiusDp, int rippleColor) {
        StateListDrawable states = new StateListDrawable();
        states.addState(new int[]{-android.R.attr.state_enabled},
                rounded(disabledFill, strokeDp > 0 ? alphaColor(strokeColor, 70) : 0, strokeDp, radiusDp));
        states.addState(new int[]{},
                rounded(normalFill, strokeColor, strokeDp, radiusDp));
        GradientDrawable mask = rounded(Color.WHITE, 0, 0, radiusDp);
        return new RippleDrawable(ColorStateList.valueOf(rippleColor), states, mask);
    }

    Drawable rippleCircle(int rippleColor) {
        GradientDrawable mask = new GradientDrawable();
        mask.setShape(GradientDrawable.OVAL);
        mask.setColor(Color.WHITE);
        return new RippleDrawable(ColorStateList.valueOf(rippleColor), null, mask);
    }

    // ------------------------------------------------------------ M3 字体排版 ---

    TextView text(String s, float sp, int colorRes, Typeface tf) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(col(colorRes));
        t.setTypeface(tf);
        t.setIncludeFontPadding(false);
        return t;
    }

    TextView headlineSmall(String s) {
        TextView t = text(s, 22, R.color.md_on_surface, fontMedium);
        t.setLineSpacing(dp(3), 1f);
        return t;
    }

    TextView titleLarge(String s) {
        return text(s, 20, R.color.md_on_surface, fontMedium);
    }

    TextView titleMedium(String s) {
        return text(s, 16, R.color.md_on_surface, fontMedium);
    }

    TextView titleSmall(String s) {
        return text(s, 13, R.color.md_on_surface_variant, fontMedium);
    }

    TextView bodyLarge(String s) {
        TextView t = text(s, 15, R.color.md_on_surface, fontRegular);
        t.setLineSpacing(dp(3), 1f);
        return t;
    }

    TextView bodyMedium(String s) {
        TextView t = text(s, 13.5f, R.color.md_on_surface_variant, fontRegular);
        t.setLineSpacing(dp(3), 1f);
        return t;
    }

    TextView bodySmall(String s) {
        TextView t = text(s, 12, R.color.md_on_surface_variant, fontRegular);
        t.setLineSpacing(dp(2.5f), 1f);
        return t;
    }

    TextView sectionHeader(String s) {
        TextView t = text(s, 13, R.color.md_primary, fontMedium);
        t.setLetterSpacing(0.03f);
        t.setPadding(dp(4), dp(18), dp(4), dp(8));
        return t;
    }

    // ------------------------------------------------------------ M3 卡片与容器 ---

    LinearLayout heroCard() {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(dp(20), dp(20), dp(20), dp(20));
        l.setBackground(rounded(col(R.color.md_surface_container_low), 0, 0, 28));
        return l;
    }

    LinearLayout filledCard() {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(dp(18), dp(18), dp(18), dp(18));
        l.setBackground(rounded(col(R.color.md_surface_container_lowest),
                alphaColor(col(R.color.md_outline_variant), 120), 1f, 22));
        return l;
    }

    LinearLayout tonalCard() {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(dp(18), dp(18), dp(18), dp(18));
        l.setBackground(rounded(col(R.color.md_surface_container_low), 0, 0, 22));
        return l;
    }

    LinearLayout outlinedCard() {
        LinearLayout l = new LinearLayout(c);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setPadding(dp(18), dp(18), dp(18), dp(18));
        l.setBackground(rounded(col(R.color.md_surface_container_lowest),
                col(R.color.md_outline_variant), 1f, 22));
        return l;
    }

    /** 卡片标题头（图标徽章 + 标题 + 副标题）。 */
    LinearLayout cardHeader(int iconRes, int iconTintRes, int iconBgRes, String title, String subtitle) {
        LinearLayout row = new LinearLayout(c);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);

        FrameLayout badge = new FrameLayout(c);
        badge.setBackground(rounded(col(iconBgRes), 0, 0, 14));
        ImageView iv = new ImageView(c);
        iv.setImageResource(iconRes);
        iv.setColorFilter(col(iconTintRes), PorterDuff.Mode.SRC_IN);
        FrameLayout.LayoutParams ilp = new FrameLayout.LayoutParams(dp(20), dp(20));
        ilp.gravity = Gravity.CENTER;
        badge.addView(iv, ilp);
        row.addView(badge, new LinearLayout.LayoutParams(dp(40), dp(40)));

        LinearLayout texts = new LinearLayout(c);
        texts.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        tlp.leftMargin = dp(14);
        texts.addView(titleMedium(title));
        if (subtitle != null && !subtitle.isEmpty()) {
            TextView sub = bodySmall(subtitle);
            sub.setPadding(0, dp(3), 0, 0);
            texts.addView(sub);
        }
        row.addView(texts, tlp);
        return row;
    }

    View divider() {
        View v = new View(c);
        v.setBackgroundColor(alphaColor(col(R.color.md_outline_variant), 140));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(0.75f)));
        lp.topMargin = dp(12);
        lp.bottomMargin = dp(12);
        v.setLayoutParams(lp);
        return v;
    }

    /** M3 列表信息行：左侧标签，右侧值（支持等宽字体或普通字体）。 */
    TextView infoRow(LinearLayout parent, String label, String value, boolean mono) {
        LinearLayout row = new LinearLayout(c);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setMinimumHeight(dp(36));
        row.setPadding(0, dp(4), 0, dp(4));

        TextView l = text(label, 13.5f, R.color.md_on_surface_variant, fontRegular);
        TextView v = text(value, mono ? 12.5f : 13.5f, R.color.md_on_surface, mono ? fontMono : fontMedium);
        v.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        v.setMaxLines(2);
        v.setEllipsize(TextUtils.TruncateAt.MIDDLE);
        v.setPadding(dp(12), 0, 0, 0);

        row.addView(l);
        row.addView(v, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        parent.addView(row);
        return v;
    }

    // ------------------------------------------------------------ M3 胶囊按钮 ---

    /**
     * 标准 M3 Full-Pill 按钮（图标 + 居中文字 + 真实水波纹 + 禁用态同步变灰）。
     */
    final class PillButton extends LinearLayout {
        private final ImageView iconView;
        private final TextView labelView;
        private final int normalFgColor;
        private final int disabledFgColor;

        PillButton(int iconRes, String label, int heightDp,
                   int normalBg, int disabledBg, int strokeColor, float strokeDp,
                   int normalFg, int rippleColor, View.OnClickListener listener) {
            super(c);
            this.normalFgColor = normalFg;
            this.disabledFgColor = col(R.color.md_disabled_content);

            setOrientation(HORIZONTAL);
            setGravity(Gravity.CENTER);
            setClickable(true);
            setFocusable(true);
            setMinimumHeight(dp(heightDp));
            setPadding(dp(18), 0, dp(18), 0);
            setBackground(rippleRounded(normalBg, disabledBg, strokeColor, strokeDp, 999f, rippleColor));

            if (iconRes != 0) {
                iconView = new ImageView(c);
                iconView.setImageResource(iconRes);
                LayoutParams ilp = new LayoutParams(dp(18), dp(18));
                ilp.rightMargin = dp(8);
                addView(iconView, ilp);
            } else {
                iconView = null;
            }

            labelView = new TextView(c);
            labelView.setText(label);
            labelView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
            labelView.setTypeface(fontMedium);
            labelView.setIncludeFontPadding(false);
            labelView.setSingleLine(true);
            labelView.setEllipsize(TextUtils.TruncateAt.END);
            addView(labelView);

            applyContentTint(true);
            if (listener != null) setOnClickListener(listener);
        }

        void setLabel(String text) {
            labelView.setText(text);
        }

        @Override
        public void setEnabled(boolean enabled) {
            super.setEnabled(enabled);
            applyContentTint(enabled);
        }

        private void applyContentTint(boolean enabled) {
            int fg = enabled ? normalFgColor : disabledFgColor;
            labelView.setTextColor(fg);
            if (iconView != null) {
                iconView.setColorFilter(fg, PorterDuff.Mode.SRC_IN);
            }
        }
    }

    PillButton filledButton(int iconRes, String label, View.OnClickListener l) {
        return new PillButton(iconRes, label, 46,
                col(R.color.md_primary), col(R.color.md_disabled_container), 0, 0,
                col(R.color.md_on_primary), col(R.color.md_ripple_light), l);
    }

    PillButton filledLargeButton(int iconRes, String label, View.OnClickListener l) {
        return new PillButton(iconRes, label, 52,
                col(R.color.md_primary), col(R.color.md_disabled_container), 0, 0,
                col(R.color.md_on_primary), col(R.color.md_ripple_light), l);
    }

    PillButton tonalButton(int iconRes, String label, View.OnClickListener l) {
        return new PillButton(iconRes, label, 46,
                col(R.color.md_secondary_container), col(R.color.md_disabled_container), 0, 0,
                col(R.color.md_on_secondary_container), col(R.color.md_ripple_dark), l);
    }

    PillButton outlinedButton(int iconRes, String label, View.OnClickListener l) {
        return new PillButton(iconRes, label, 44,
                Color.TRANSPARENT, Color.TRANSPARENT, col(R.color.md_outline), 1f,
                col(R.color.md_primary), col(R.color.md_ripple_dark), l);
    }

    PillButton errorTonalButton(int iconRes, String label, View.OnClickListener l) {
        return new PillButton(iconRes, label, 46,
                col(R.color.md_error_container), col(R.color.md_disabled_container), 0, 0,
                col(R.color.md_on_error_container), col(R.color.md_ripple_error), l);
    }

    PillButton errorOutlinedButton(int iconRes, String label, View.OnClickListener l) {
        return new PillButton(iconRes, label, 46,
                Color.TRANSPARENT, Color.TRANSPARENT, col(R.color.md_error), 1f,
                col(R.color.md_error), col(R.color.md_ripple_error), l);
    }

    PillButton errorFilledButton(int iconRes, String label, View.OnClickListener l) {
        return new PillButton(iconRes, label, 44,
                col(R.color.md_error), col(R.color.md_disabled_container), 0, 0,
                col(R.color.md_on_error), col(R.color.md_ripple_light), l);
    }

    PillButton textPillButton(String label, int fgRes, View.OnClickListener l) {
        return new PillButton(0, label, 40,
                Color.TRANSPARENT, Color.TRANSPARENT, 0, 0,
                col(fgRes), col(R.color.md_ripple_dark), l);
    }

    /** 两个等宽按钮横排（M3 10dp 间距）。 */
    LinearLayout buttonPair(View left, View right) {
        LinearLayout row = new LinearLayout(c);
        row.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams lp1 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        lp1.rightMargin = dp(5);
        LinearLayout.LayoutParams lp2 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        lp2.leftMargin = dp(5);
        row.addView(left, lp1);
        row.addView(right, lp2);
        return row;
    }

    /** Top App Bar / 工具栏圆形水波纹图标按钮（40dp 触控热区）。 */
    ImageView iconButton(int iconRes, String desc, int tintRes, View.OnClickListener l) {
        ImageView iv = new ImageView(c);
        iv.setImageResource(iconRes);
        iv.setColorFilter(col(tintRes), PorterDuff.Mode.SRC_IN);
        iv.setScaleType(ImageView.ScaleType.CENTER);
        iv.setContentDescription(desc);
        iv.setClickable(true);
        iv.setFocusable(true);
        iv.setBackground(rippleCircle(col(R.color.md_ripple_dark)));
        iv.setLayoutParams(new LinearLayout.LayoutParams(dp(40), dp(40)));
        if (l != null) iv.setOnClickListener(l);
        return iv;
    }

    // ------------------------------------------------------------ M3 芯片与徽章 ---

    /** 状态胶囊芯片（可动态切换颜色与文字）。 */
    TextView statusChip(String label, int bgRes, int fgRes) {
        TextView t = text(label, 12, fgRes, fontMedium);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(11), dp(5), dp(11), dp(5));
        t.setSingleLine(true);
        t.setBackground(rounded(col(bgRes), 0, 0, 999f));
        return t;
    }

    void styleChip(TextView chip, String label, int bgRes, int fgRes) {
        chip.setText(label);
        chip.setTextColor(col(fgRes));
        chip.setBackground(rounded(col(bgRes), 0, 0, 999f));
    }

    /** M3 Assist / Filter Chip（带 16dp 图标与边框波纹）。 */
    LinearLayout actionChip(int iconRes, String label, View.OnClickListener l) {
        LinearLayout chip = new LinearLayout(c);
        chip.setOrientation(LinearLayout.HORIZONTAL);
        chip.setGravity(Gravity.CENTER_VERTICAL);
        chip.setMinimumHeight(dp(34));
        chip.setPadding(dp(12), dp(5), dp(14), dp(5));
        chip.setClickable(true);
        chip.setFocusable(true);
        chip.setBackground(rippleRounded(col(R.color.md_surface_container_lowest),
                col(R.color.md_disabled_container), col(R.color.md_outline_variant), 1f, 10f,
                col(R.color.md_ripple_dark)));

        if (iconRes != 0) {
            ImageView iv = new ImageView(c);
            iv.setImageResource(iconRes);
            iv.setColorFilter(col(R.color.md_primary), PorterDuff.Mode.SRC_IN);
            LinearLayout.LayoutParams ilp = new LinearLayout.LayoutParams(dp(16), dp(16));
            ilp.rightMargin = dp(6);
            chip.addView(iv, ilp);
        }
        TextView tv = text(label, 12.5f, R.color.md_on_surface, fontMedium);
        chip.addView(tv);
        if (l != null) chip.setOnClickListener(l);
        return chip;
    }

    /** 相机按键键帽徽章（例如 [回放] + [AF-ON] + [↓]）。 */
    TextView keycap(String label) {
        TextView t = text(label, 12, R.color.md_on_primary_container, fontMedium);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(9), dp(4), dp(9), dp(4));
        t.setBackground(rounded(col(R.color.md_primary_container),
                alphaColor(col(R.color.md_primary), 60), 1f, 8f));
        return t;
    }

    // ------------------------------------------------------------ M3 对话框 ---

    void showDialog(int iconRes, int iconTintRes, int iconBgRes,
                    String title, String message,
                    String negativeLabel, String positiveLabel, boolean destructive,
                    Runnable onConfirm) {
        LinearLayout root = new LinearLayout(c);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(24), dp(24), dp(24), dp(20));
        root.setBackground(rounded(col(R.color.md_surface_container_lowest), 0, 0, 28));

        if (iconRes != 0) {
            FrameLayout badge = new FrameLayout(c);
            badge.setBackground(rounded(col(iconBgRes), 0, 0, 999f));
            ImageView iv = new ImageView(c);
            iv.setImageResource(iconRes);
            iv.setColorFilter(col(iconTintRes), PorterDuff.Mode.SRC_IN);
            FrameLayout.LayoutParams ilp = new FrameLayout.LayoutParams(dp(22), dp(22));
            ilp.gravity = Gravity.CENTER;
            badge.addView(iv, ilp);
            LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(dp(44), dp(44));
            blp.gravity = Gravity.CENTER_HORIZONTAL;
            blp.bottomMargin = dp(14);
            root.addView(badge, blp);
        }

        TextView titleTv = headlineSmall(title);
        titleTv.setGravity(iconRes != 0 ? Gravity.CENTER_HORIZONTAL : Gravity.START);
        root.addView(titleTv);

        TextView msgTv = bodyMedium(message);
        msgTv.setPadding(0, dp(12), 0, dp(22));
        root.addView(msgTv);

        LinearLayout actions = new LinearLayout(c);
        actions.setOrientation(LinearLayout.HORIZONTAL);
        actions.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);

        final AlertDialog dlg = new AlertDialog.Builder(c)
                .setView(root)
                .setCancelable(true)
                .create();

        if (negativeLabel != null && !negativeLabel.isEmpty()) {
            PillButton neg = textPillButton(negativeLabel, R.color.md_primary, v -> dlg.dismiss());
            LinearLayout.LayoutParams nlp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            nlp.rightMargin = dp(8);
            actions.addView(neg, nlp);
        }

        if (positiveLabel != null && !positiveLabel.isEmpty()) {
            PillButton pos = destructive
                    ? errorFilledButton(0, positiveLabel, v -> {
                        dlg.dismiss();
                        if (onConfirm != null) onConfirm.run();
                    })
                    : filledButton(0, positiveLabel, v -> {
                        dlg.dismiss();
                        if (onConfirm != null) onConfirm.run();
                    });
            actions.addView(pos);
        }

        root.addView(actions);
        dlg.show();
        Window w = dlg.getWindow();
        if (w != null) {
            w.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            int width = Math.min(c.getResources().getDisplayMetrics().widthPixels - dp(40), dp(380));
            w.setLayout(width, ViewGroup.LayoutParams.WRAP_CONTENT);
        }
    }

    // ------------------------------------------------------------ 布局辅助 ---

    void addWithMargins(LinearLayout parent, View v, int leftDp, int topDp, int rightDp, int bottomDp) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(dp(leftDp), dp(topDp), dp(rightDp), dp(bottomDp));
        parent.addView(v, lp);
    }

    void addSpacer(LinearLayout parent, int heightDp) {
        parent.addView(new View(c), new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(heightDp)));
    }
}
