package org.dsd.monitor;

/** The two most recent facts per lane are independent. Neither grants entry. */
final class OpponentBoard {
    static final String[] AREAS = {"第1トレンチ", "第2トレンチ", "第3トレンチ", "第4トレンチ"};
    static final String[] PHASES = {"進入", "搭載", "接地", "手離れ", "退出中", "退出", "不明"};
    static final String[] OFFSETS = {"第1側", "第4側", "手前", "奥", "方向不明", "定位置"};
    static final String[] TASKS = {"球回収", "球の投入", "フロント搭載", "その他・内容不明"};
    static final String SHIFT = "かごずれ・";
    final String[] phase = new String[4], offset = new String[4];
    final long[] at = new long[4];
    long lastId = -1, lastTime;
    String lastKind, lastSubject;

    // SQLite returns rows newest-first, including observations by older app versions.
    void accept(long id, long time, String kind, String subject, boolean withdrawn) {
        if (withdrawn) return;
        if (lastId == -1) {
            lastId = id;
            lastTime = time;
            lastKind = kind;
            lastSubject = subject;
        }
        for (int i = 0; i < AREAS.length; i++) {
            if (!AREAS[i].equals(subject)) continue;
            if (kind.startsWith(SHIFT)) {
                if (offset[i] == null) offset[i] = kind.substring(SHIFT.length());
            } else if (phase[i] == null) {
                for (String value : PHASES) {
                    if (value.equals(kind)) {
                        phase[i] = kind;
                        at[i] = time;
                        break;
                    }
                }
            }
            return;
        }
    }

    boolean repeated(long time, String kind, String subject) {
        return lastId >= 0 && time >= lastTime && time - lastTime < 350
                && kind.equals(lastKind) && subject.equals(lastSubject);
    }
}
