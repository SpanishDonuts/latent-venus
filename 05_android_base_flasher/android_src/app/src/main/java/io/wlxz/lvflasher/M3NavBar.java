package io.wlxz.lvflasher;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.util.TypedValue;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.animation.DecelerateInterpolator;
import android.widget.LinearLayout;

import java.util.ArrayList;
import java.util.List;

/**
 * 标准 Material Design 3 底部导航栏（Navigation Bar）：
 * - 固定 78dp 高，Surface Container 托底 + 1px 顶部细线
 * - 选中项带 64dp × 32dp M3 胶囊指示器（Secondary Container）并带平滑伸缩动画
 * - 图标与标签严格沿垂直中轴居中对齐
 * - 支持在指定标签右上角显示 M3 通知小红点/提示点
 */
final class M3NavBar {

    interface OnTabSelected {
        void onSelect(int index);
    }

    final LinearLayout root;
    private final List<NavItem> items = new ArrayList<>();
    private final OnTabSelected listener;
    private int selected = 0;

    M3NavBar(Context c, Ui ui, int[] icons, String[] labels, OnTabSelected listener) {
        this.listener = listener;
        root = new LinearLayout(c);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(ui.col(R.color.md_surface_container));

        View topHairline = new View(c);
        topHairline.setBackgroundColor(ui.alphaColor(ui.col(R.color.md_outline_variant), 90));
        root.addView(topHairline, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, ui.dp(0.75f))));

        LinearLayout row = new LinearLayout(c);
        row.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < labels.length; i++) {
            final int idx = i;
            NavItem item = new NavItem(c, ui, icons[i], labels[i], () -> select(idx, true));
            items.add(item);
            row.addView(item, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        }
        root.addView(row, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        select(0, false);
    }

    void select(int index, boolean notify) {
        if (index < 0 || index >= items.size()) return;
        selected = index;
        for (int i = 0; i < items.size(); i++) {
            items.get(i).setActive(i == index, notify);
        }
        if (notify && listener != null) listener.onSelect(index);
    }

    int current() {
        return selected;
    }

    void setBadge(int index, boolean show, int colorRes) {
        if (index >= 0 && index < items.size()) {
            items.get(index).setBadge(show, colorRes);
        }
    }

    private static final class NavItem extends View {
        private final Ui ui;
        private final Drawable icon;
        private final String label;
        private final Runnable onClick;
        private final Paint pillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint textPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint badgePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF pillRect = new RectF();

        private boolean active;
        private float pillProgress = 0f;
        private ValueAnimator anim;
        private boolean showBadge;
        private int badgeColor;

        NavItem(Context c, Ui ui, int iconRes, String label, Runnable onClick) {
            super(c);
            this.ui = ui;
            this.label = label;
            this.onClick = onClick;
            this.icon = c.getDrawable(iconRes).mutate();
            this.badgeColor = ui.col(R.color.md_error);

            pillPaint.setColor(ui.col(R.color.md_secondary_container));
            textPaint.setTextAlign(Paint.Align.CENTER);
            textPaint.setTextSize(sp(12));
            setClickable(true);
            setFocusable(true);
            setContentDescription(label);
            setBackground(ui.rippleCircle(ui.col(R.color.md_ripple_dark)));
        }

        void setActive(boolean on, boolean animate) {
            if (active == on && (!animate || pillProgress == (on ? 1f : 0f))) {
                applyStyle();
                invalidate();
                return;
            }
            active = on;
            applyStyle();
            if (anim != null) anim.cancel();
            if (animate) {
                anim = ValueAnimator.ofFloat(pillProgress, on ? 1f : 0f);
                anim.setDuration(200);
                anim.setInterpolator(new DecelerateInterpolator());
                anim.addUpdateListener(a -> {
                    pillProgress = (Float) a.getAnimatedValue();
                    invalidate();
                });
                anim.start();
            } else {
                pillProgress = on ? 1f : 0f;
                invalidate();
            }
        }

        void setBadge(boolean show, int colorRes) {
            this.showBadge = show;
            if (colorRes != 0) this.badgeColor = ui.col(colorRes);
            invalidate();
        }

        private void applyStyle() {
            int iconColor = ui.col(active ? R.color.md_on_secondary_container : R.color.md_on_surface_variant);
            int labelColor = ui.col(active ? R.color.md_on_surface : R.color.md_on_surface_variant);
            icon.setColorFilter(iconColor, PorterDuff.Mode.SRC_IN);
            textPaint.setColor(labelColor);
            textPaint.setTypeface(active ? ui.fontMedium : ui.fontRegular);
        }

        private float dp(float v) {
            return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v,
                    getResources().getDisplayMetrics());
        }

        private float sp(float v) {
            return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, v,
                    getResources().getDisplayMetrics());
        }

        @Override
        protected void onMeasure(int w, int h) {
            setMeasuredDimension(resolveSize(Math.round(dp(96)), w), Math.round(dp(74)));
        }

        @Override
        protected void onDraw(Canvas cv) {
            float cx = getWidth() / 2f;
            float pillTop = dp(10);
            float pillH = dp(32);
            float pillCy = pillTop + pillH / 2f;

            // M3 Active Indicator Pill (64dp x 32dp)
            if (pillProgress > 0.01f) {
                float fullW = dp(64);
                float curW = dp(28) + (fullW - dp(28)) * pillProgress;
                pillPaint.setAlpha(Math.round(255 * pillProgress));
                pillRect.set(cx - curW / 2f, pillTop, cx + curW / 2f, pillTop + pillH);
                cv.drawRoundRect(pillRect, pillH / 2f, pillH / 2f, pillPaint);
            }

            // 24dp Icon centered in pill
            int iconSize = Math.round(dp(22));
            int l = Math.round(cx - iconSize / 2f);
            int t = Math.round(pillCy - iconSize / 2f);
            icon.setBounds(l, t, l + iconSize, t + iconSize);
            icon.draw(cv);

            // Optional M3 Badge dot
            if (showBadge) {
                badgePaint.setColor(badgeColor);
                cv.drawCircle(cx + dp(13), pillTop + dp(6), dp(4), badgePaint);
            }

            // 12sp Label below pill
            float labelTop = pillTop + pillH + dp(5);
            Paint.FontMetrics fm = textPaint.getFontMetrics();
            float baseline = labelTop - fm.ascent;
            cv.drawText(label, cx, baseline, textPaint);
        }

        @Override
        public boolean onTouchEvent(MotionEvent e) {
            if (e.getAction() == MotionEvent.ACTION_UP) {
                performClick();
                if (onClick != null) onClick.run();
            }
            return super.onTouchEvent(e);
        }

        @Override
        public boolean performClick() {
            return super.performClick();
        }
    }
}
