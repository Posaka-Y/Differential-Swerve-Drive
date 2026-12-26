package org.dsd.monitor;

/** One basket, one lane, one possible write on release. Coordinates are dp. */
final class BasketSwipe {
    static final int CANCEL = -1;
    static final int TAP = -2;
    final int start;
    final double width, height, x, y;
    private boolean cancelled, moved;

    BasketSwipe(int start, double width, double height, double x, double y) {
        this.start = start;
        this.width = width;
        this.height = height;
        this.x = x;
        this.y = y;
    }

    // Red on the left, blue on the right. The scoring side is the other side.
    static int dock(int front, int side) {
        if (front == 2) return side == 0 ? 0 : 2;
        if (front == 3) return side == 0 ? 2 : 0;
        return 1;
    }

    static int front(int dock, int side) {
        if (dock == 1) return 1;
        if (dock != 0 && dock != 2) throw new IllegalArgumentException("Not a landing");
        return (dock == 0) == (side == 0) ? 2 : 3;
    }

    static double center(int dock) { return .12 + .38 * dock; }

    static int landing(int start, double dx, double dy, double width) {
        double pitch = .38 * width;
        double d = Math.abs(dx);
        double threshold = Math.min(88, Math.max(38, pitch * .52));
        if (width <= 0 || d < threshold || d < 1.7 * Math.abs(dy)) return CANCEL;
        if (start == 1) return dx > 0 ? 2 : 0;
        if ((start == 0 && dx < 0) || (start == 2 && dx > 0)) return CANCEL;
        if (d <= pitch * 1.38) return 1;
        return d >= pitch * 1.64 ? 2 - start : CANCEL;
    }

    static boolean deviated(double dx, double dy, double height, double localY) {
        return localY < 0 || localY >= height || Math.abs(dy) > Math.min(46, height * .55)
                || (Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx));
    }

    void cancel() { cancelled = true; }
    boolean cancelled() { return cancelled; }
    boolean dragged() { return moved && !cancelled; }

    /** Ignore a rebound on a different surface at the same screen location. */
    static final class TapGuard {
        private int layer = -1;
        private long time;
        private double x,y;

        void released(int id, long t, double px, double py) {
            layer=id;
            time=t;
            x=px;
            y=py;
        }

        boolean blocks(int id, long t, double px, double py) {
            return layer>=0 && layer!=id && t>=time && t-time<280 && Math.hypot(px-x,py-y)<=14;
        }
    }

    int sample(double px, double py) {
        double dx = px - x, dy = py - y;
        if (deviated(dx, dy, height, py)) cancel();
        if (cancelled) return CANCEL;
        if (Math.hypot(dx, dy) > 7) moved = true;
        if (px < 0 || px >= width) return CANCEL;
        return moved ? landing(start, dx, dy, width) : TAP;
    }
}
