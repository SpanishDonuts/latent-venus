package io.wlxz.lvflasher;

import android.content.Context;
import android.graphics.Typeface;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.TextUtils;
import android.text.style.ForegroundColorSpan;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/**
 * 标准 Material 3 独立运行日志页（中英双语）。
 */
final class LogPanel {

    private static final int MAX_LINES = 4000;

    final LinearLayout root;
    private final Ui ui;
    private final TextView statusChip;
    private final TextView countTv;
    private final TextView autoScrollLabel;
    private final TextView logTv;
    private final ScrollView scroll;
    private boolean autoScroll = true;
    private int lines;

    LogPanel(Context c, Ui ui, String logPath,
             View.OnClickListener onClear, View.OnClickListener onCopy, View.OnClickListener onCopyPath) {
        this.ui = ui;
        root = new LinearLayout(c);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(ui.dp(16), ui.dp(12), ui.dp(16), ui.dp(14));

        LinearLayout topInfo = new LinearLayout(c);
        topInfo.setOrientation(LinearLayout.HORIZONTAL);
        topInfo.setGravity(Gravity.CENTER_VERTICAL);

        statusChip = ui.statusChip(L.t("空闲", "Idle"), R.color.md_surface_container_high, R.color.md_on_surface_variant);
        topInfo.addView(statusChip);

        countTv = ui.bodySmall(formatLines(0));
        countTv.setPadding(ui.dp(10), 0, 0, 0);
        topInfo.addView(countTv);

        topInfo.addView(new View(c), new LinearLayout.LayoutParams(0, 1, 1f));
        root.addView(topInfo);

        LinearLayout chips = new LinearLayout(c);
        chips.setOrientation(LinearLayout.HORIZONTAL);
        chips.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        clp.topMargin = ui.dp(10);
        clp.bottomMargin = ui.dp(12);

        LinearLayout copyChip = ui.actionChip(R.drawable.ic_m3_copy, L.t("复制日志", "Copy"), onCopy);
        LinearLayout clearChip = ui.actionChip(R.drawable.ic_m3_delete, L.t("清空", "Clear"), onClear);
        LinearLayout autoChip = ui.actionChip(0, L.t("自动滚动：开", "Auto-scroll: ON"), null);
        autoScrollLabel = (TextView) autoChip.getChildAt(0);
        autoChip.setOnClickListener(v -> {
            autoScroll = !autoScroll;
            autoScrollLabel.setText(autoScroll
                    ? L.t("自动滚动：开", "Auto-scroll: ON")
                    : L.t("自动滚动：关", "Auto-scroll: OFF"));
            autoScrollLabel.setTextColor(ui.col(autoScroll ? R.color.md_primary : R.color.md_on_surface_variant));
        });
        autoScrollLabel.setTextColor(ui.col(R.color.md_primary));

        LinearLayout.LayoutParams itemLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        itemLp.rightMargin = ui.dp(8);
        chips.addView(copyChip, itemLp);
        chips.addView(clearChip, itemLp);
        chips.addView(autoChip);
        root.addView(chips, clp);

        LinearLayout termBox = new LinearLayout(c);
        termBox.setOrientation(LinearLayout.VERTICAL);
        termBox.setBackground(ui.rounded(ui.col(R.color.md_log_bg),
                ui.alphaColor(ui.col(R.color.md_outline_variant), 130), 1f, 20));

        logTv = new TextView(c);
        logTv.setTypeface(Typeface.MONOSPACE);
        logTv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f);
        logTv.setTextColor(ui.col(R.color.md_log_text));
        logTv.setLineSpacing(ui.dp(3.5f), 1f);
        logTv.setTextIsSelectable(true);
        logTv.setIncludeFontPadding(false);
        logTv.setPadding(ui.dp(14), ui.dp(14), ui.dp(14), ui.dp(14));

        scroll = new ScrollView(c);
        scroll.setFillViewport(true);
        scroll.addView(logTv, new ScrollView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        termBox.addView(scroll, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        root.addView(termBox, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        if (logPath != null && !logPath.isEmpty()) {
            LinearLayout pathBar = new LinearLayout(c);
            pathBar.setOrientation(LinearLayout.HORIZONTAL);
            pathBar.setGravity(Gravity.CENTER_VERTICAL);
            pathBar.setPadding(ui.dp(14), ui.dp(10), ui.dp(14), ui.dp(10));
            pathBar.setClickable(true);
            pathBar.setFocusable(true);
            pathBar.setBackground(ui.rippleRounded(ui.col(R.color.md_surface_container_low),
                    ui.col(R.color.md_surface_container_low), 0, 0, 14f, ui.col(R.color.md_ripple_dark)));
            if (onCopyPath != null) pathBar.setOnClickListener(onCopyPath);

            TextView pathLabel = ui.text(L.t("日志路径  ", "Log file  "), 11.5f, R.color.md_on_surface_variant, ui.fontMedium);
            TextView pathVal = ui.text(logPath, 11.5f, R.color.md_on_surface_variant, ui.fontMono);
            pathVal.setSingleLine(true);
            pathVal.setEllipsize(TextUtils.TruncateAt.START);
            pathBar.addView(pathLabel);
            pathBar.addView(pathVal, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

            LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            plp.topMargin = ui.dp(10);
            root.addView(pathBar, plp);
        }
    }

    private static String formatLines(int n) {
        return L.isZh() ? (n + " 行") : (n + (n == 1 ? " line" : " lines"));
    }

    void append(String line) {
        if (++lines > MAX_LINES) {
            lines = 1;
            logTv.setText(L.t("…（显示区已截断，完整内容见日志文件）\n",
                    "... (view truncated; see log file for full history)\n"));
        }
        logTv.append(colorize(line));
        countTv.setText(formatLines(lines));
        if (autoScroll) {
            scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
        }
    }

    void replayAll(String fullText) {
        if (fullText == null || fullText.isEmpty()) return;
        clear();
        String[] arr = fullText.split("\n");
        for (String line : arr) {
            if (!line.isEmpty()) append(line + "\n");
        }
    }

    private CharSequence colorize(String line) {
        SpannableString ss = new SpannableString(line);
        int tsEnd = Math.min(8, line.length());
        if (tsEnd == 8 && line.charAt(2) == ':' && line.charAt(5) == ':') {
            ss.setSpan(new ForegroundColorSpan(ui.col(R.color.md_log_muted)),
                    0, tsEnd, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        int bodyColor = 0;
        if (line.contains("✔")) bodyColor = ui.col(R.color.md_tertiary);
        else if (line.contains("✘")) bodyColor = ui.col(R.color.md_error);
        else if (line.contains("⚠")) bodyColor = ui.col(R.color.md_warning);
        else if (line.contains("▶")) bodyColor = ui.col(R.color.md_primary);

        if (bodyColor != 0 && line.length() > tsEnd) {
            ss.setSpan(new ForegroundColorSpan(bodyColor),
                    tsEnd, line.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        return ss;
    }

    void clear() {
        lines = 0;
        logTv.setText("");
        countTv.setText(formatLines(0));
    }

    void setState(String text, boolean busy) {
        String label = (text == null || text.isEmpty())
                ? (busy ? L.t("运行中…", "Running...") : L.t("空闲", "Idle"))
                : text;
        if (label.length() > 24) label = label.substring(0, 24) + "…";
        if (busy) {
            ui.styleChip(statusChip, label, R.color.md_primary_container, R.color.md_on_primary_container);
        } else {
            ui.styleChip(statusChip, label, R.color.md_surface_container_high, R.color.md_on_surface_variant);
        }
    }
}
