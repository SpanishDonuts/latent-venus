package io.wlxz.lvflasher;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.TypedValue;
import android.view.View;

/**
 * 两个标准 Material 3 硬件状态可视化自绘视图（中英双语）：
 * 1. UsbFlowView：三节点 USB 模式拓扑图（Service 2370 ⇄ CDC Serial FFFE ⇄ Normal USB）
 * 2. FlashTrackView：九节点底座状态轨道（State 0 Stock → State 8 Base Ready）
 */
final class StateViews {

    private StateViews() {}

    static final class UsbFlowView extends View {
        static final int NODE_NONE = -1;
        static final int NODE_SERVICE = 0;
        static final int NODE_CONSOLE = 1;
        static final int NODE_NORMAL = 2;

        private final Ui ui;
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint strokePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint dashPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint linePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint titlePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint subPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF box = new RectF();

        private int activeNode = NODE_NONE;
        private int targetNode = NODE_NONE;

        UsbFlowView(Context c, Ui ui) {
            super(c);
            this.ui = ui;
            strokePaint.setStyle(Paint.Style.STROKE);
            strokePaint.setStrokeWidth(dp(1.5f));

            dashPaint.setStyle(Paint.Style.STROKE);
            dashPaint.setStrokeWidth(dp(1.5f));
            dashPaint.setPathEffect(new DashPathEffect(new float[]{dp(4), dp(3)}, 0));

            linePaint.setStyle(Paint.Style.STROKE);
            linePaint.setStrokeWidth(dp(1.6f));
            linePaint.setStrokeCap(Paint.Cap.ROUND);

            titlePaint.setTextAlign(Paint.Align.CENTER);
            titlePaint.setTextSize(sp(12.2f));
            titlePaint.setTypeface(ui.fontMedium);

            subPaint.setTextAlign(Paint.Align.CENTER);
            subPaint.setTextSize(sp(10.2f));
            subPaint.setTypeface(ui.fontMono);
        }

        void setNodes(int active, int target) {
            if (activeNode != active || targetNode != target) {
                activeNode = active;
                targetNode = target;
                invalidate();
            }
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
            setMeasuredDimension(resolveSize(Math.round(dp(320)), w), Math.round(dp(64)));
        }

        @Override
        protected void onDraw(Canvas cv) {
            int w = getWidth();
            if (w <= 0) return;

            String[] titles = {
                    L.t("服务模式", "Service"),
                    L.t("CDC 串口", "CDC Serial"),
                    L.t("正常 USB", "Normal USB")
            };
            String[] subs = {
                    "04DA:2370",
                    "04DA:FFFE",
                    L.t("正常连接", "Standard")
            };

            float gap = dp(18);
            float padX = dp(2);
            float boxW = (w - padX * 2f - gap * 2f) / 3f;
            float boxH = dp(54);
            float top = (getHeight() - boxH) / 2f;
            float cy = top + boxH / 2f;
            float r = dp(16);

            linePaint.setColor(ui.col(R.color.md_outline_variant));
            for (int i = 0; i < 2; i++) {
                float x1 = padX + boxW * (i + 1) + gap * i + dp(2);
                float x2 = x1 + gap - dp(4);
                boolean highlight = (activeNode == i && targetNode == i + 1)
                        || (activeNode == i + 1 && targetNode == i);
                linePaint.setColor(ui.col(highlight ? R.color.md_primary : R.color.md_outline_variant));
                cv.drawLine(x1, cy, x2, cy, linePaint);
                float mid = (x1 + x2) / 2f;
                float dir = (activeNode == i + 1 && targetNode == i) ? -1f : 1f;
                cv.drawLine(mid - dp(2.5f) * dir, cy - dp(3), mid + dp(2.5f) * dir, cy, linePaint);
                cv.drawLine(mid - dp(2.5f) * dir, cy + dp(3), mid + dp(2.5f) * dir, cy, linePaint);
            }

            for (int i = 0; i < 3; i++) {
                float left = padX + i * (boxW + gap);
                box.set(left, top, left + boxW, top + boxH);
                boolean isActive = (activeNode == i);
                boolean isTarget = (!isActive && targetNode == i);

                int bg, fg, subFg, stroke;
                if (isActive) {
                    if (i == NODE_SERVICE) {
                        bg = ui.col(R.color.md_warning_container);
                        fg = ui.col(R.color.md_on_warning_container);
                        stroke = ui.col(R.color.md_warning);
                    } else if (i == NODE_CONSOLE) {
                        bg = ui.col(R.color.md_tertiary_container);
                        fg = ui.col(R.color.md_on_tertiary_container);
                        stroke = ui.col(R.color.md_tertiary);
                    } else {
                        bg = ui.col(R.color.md_primary_container);
                        fg = ui.col(R.color.md_on_primary_container);
                        stroke = ui.col(R.color.md_primary);
                    }
                    subFg = fg;
                } else {
                    bg = ui.col(R.color.md_surface_container_low);
                    fg = ui.col(isTarget ? R.color.md_primary : R.color.md_on_surface_variant);
                    subFg = ui.col(R.color.md_on_surface_variant);
                    stroke = ui.col(isTarget ? R.color.md_primary : R.color.md_outline_variant);
                }

                fillPaint.setColor(bg);
                cv.drawRoundRect(box, r, r, fillPaint);

                if (isActive) {
                    strokePaint.setColor(stroke);
                    cv.drawRoundRect(box, r, r, strokePaint);
                } else if (isTarget) {
                    dashPaint.setColor(stroke);
                    cv.drawRoundRect(box, r, r, dashPaint);
                } else {
                    strokePaint.setColor(ui.alphaColor(stroke, 110));
                    cv.drawRoundRect(box, r, r, strokePaint);
                }

                float cx = box.centerX();
                titlePaint.setColor(fg);
                subPaint.setColor(ui.alphaColor(subFg, isActive ? 220 : 175));

                Paint.FontMetrics fm1 = titlePaint.getFontMetrics();
                Paint.FontMetrics fm2 = subPaint.getFontMetrics();
                cv.drawText(titles[i], cx, top + dp(22) - (fm1.ascent + fm1.descent) / 2f, titlePaint);
                cv.drawText(subs[i], cx, top + dp(39) - (fm2.ascent + fm2.descent) / 2f, subPaint);
            }
        }
    }

    static final class FlashTrackView extends View {
        private final Ui ui;
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint nodePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint haloPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint numPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint capPaint = new Paint(Paint.ANTI_ALIAS_FLAG);

        private int currentState = -1;

        FlashTrackView(Context c, Ui ui) {
            super(c);
            this.ui = ui;
            trackPaint.setStrokeCap(Paint.Cap.ROUND);
            trackPaint.setStrokeWidth(dp(4));

            numPaint.setTextAlign(Paint.Align.CENTER);
            numPaint.setTextSize(sp(11));
            numPaint.setTypeface(ui.fontMedium);

            capPaint.setTextSize(sp(11));
            capPaint.setTypeface(ui.fontRegular);
        }

        void setState(int st) {
            if (currentState != st) {
                currentState = st;
                invalidate();
            }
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
            setMeasuredDimension(resolveSize(Math.round(dp(320)), w), Math.round(dp(58)));
        }

        @Override
        protected void onDraw(Canvas cv) {
            int w = getWidth();
            if (w <= 0) return;

            float pad = dp(16);
            float cy = dp(20);
            float step = (w - pad * 2f) / 8f;

            trackPaint.setColor(ui.col(R.color.md_surface_container_high));
            cv.drawLine(pad, cy, w - pad, cy, trackPaint);

            if (currentState > 0) {
                int clamped = Math.min(8, currentState);
                trackPaint.setColor(ui.col(clamped == 8 ? R.color.md_tertiary : R.color.md_primary));
                cv.drawLine(pad, cy, pad + step * clamped, cy, trackPaint);
            }

            Paint.FontMetrics fm = numPaint.getFontMetrics();
            float textOffset = -(fm.ascent + fm.descent) / 2f;

            for (int i = 0; i <= 8; i++) {
                float cx = pad + step * i;
                boolean isCur = (currentState == i);
                boolean isPassed = (currentState >= 0 && i < currentState);
                boolean isDoneAll = (currentState == 8);

                if (isCur) {
                    int accent = ui.col(isDoneAll ? R.color.md_tertiary : R.color.md_primary);
                    haloPaint.setColor(ui.alphaColor(accent, 45));
                    cv.drawCircle(cx, cy, dp(15), haloPaint);
                    nodePaint.setColor(accent);
                    cv.drawCircle(cx, cy, dp(11), nodePaint);
                    numPaint.setColor(ui.col(isDoneAll ? R.color.md_on_tertiary : R.color.md_on_primary));
                } else if (isPassed) {
                    nodePaint.setColor(ui.col(isDoneAll ? R.color.md_tertiary_container : R.color.md_primary_container));
                    cv.drawCircle(cx, cy, dp(9.5f), nodePaint);
                    numPaint.setColor(ui.col(isDoneAll ? R.color.md_on_tertiary_container : R.color.md_on_primary_container));
                } else {
                    nodePaint.setColor(ui.col(R.color.md_surface_container_high));
                    cv.drawCircle(cx, cy, dp(9.5f), nodePaint);
                    numPaint.setColor(ui.col(R.color.md_on_surface_variant));
                }

                cv.drawText(String.valueOf(i), cx, cy + textOffset, numPaint);
            }

            capPaint.setColor(ui.col(R.color.md_on_surface_variant));
            capPaint.setTextAlign(Paint.Align.LEFT);
            cv.drawText(L.t("State 0 原厂", "State 0 Stock"), pad - dp(4), dp(50), capPaint);
            capPaint.setTextAlign(Paint.Align.RIGHT);
            cv.drawText(L.t("State 8 底座就绪", "State 8 Ready"), w - pad + dp(4), dp(50), capPaint);
        }
    }
}
