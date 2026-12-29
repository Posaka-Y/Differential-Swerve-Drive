package org.dsd.monitor;

/** Match observations are separate from telemetry. They never grant entry. */
final class OpponentBoard {
    static final String[] AREAS = {"第1トレンチ", "第2トレンチ", "第3トレンチ", "第4トレンチ"};
    static final String[] PHASES = {"進入", "搭載", "接地", "手離れ", "退出中", "退出", "不明"};
    static final String[] OFFSETS = {"第1側", "第4側", "手前", "奥", "方向不明", "定位置"};
    static final String[] TASKS = {"球回収", "球の投入", "フロント搭載", "その他・内容不明"};
    static final String SHIFT = "かごずれ・";
    static final String POSITION = "かご位置・", SELF = "自機設定";
    static final String AIM = "狙ってる", CLEAR_AIM = "狙い解除";
    static final String[] BASKETS = {"未確認","中央","相手得点","自分得点","途中"};
    static final String[] ENDS = {"赤陣","青陣"};
    static final String[] PLACES = {"開幕後","T1前","T2前","T3前","T4前","T1内","T2内","T3内","T4内"};
    final String[] phase = new String[4], offset = new String[4];
    final int[] front = new int[4];
    private final int[] fixedEnd = {-1,-1,-1,-1};
    private final boolean[] known = new boolean[4];
    Setup setup = new Setup();
    private boolean foundSetup;
    private boolean foundIntent;
    int aim;
    long aimedAt;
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
        if (SELF.equals(kind)) {
            if (!foundSetup) {
                setup = Setup.decode(subject);
                for(int i=0;i<4;i++)if(fixedEnd[i]>=0)front[i]=fixedEnd[i]==setup.side?2:3;
                foundSetup = true;
            }
            return;
        }
        if (CLEAR_AIM.equals(kind)) { foundIntent=true; return; }
        for (int i = 0; i < AREAS.length; i++) {
            if (!AREAS[i].equals(subject)) continue;
            if (AIM.equals(kind)) {
                // Rows arrive newest first. A later report on this lane or
                // a confirmed entry elsewhere supersedes an earlier forecast.
                if (!foundIntent && phase[i]==null) { aim=i+1; aimedAt=time; }
                foundIntent=true;
                return;
            }
            if ("進入".equals(kind)||"搭載".equals(kind)) foundIntent=true;
            if (!known[i] && (kind.startsWith(POSITION) || "搭載".equals(kind) || "不明".equals(kind))) {
                known[i] = true;
                for(int j=0;j<ENDS.length;j++)if(kind.equals(POSITION+ENDS[j])){
                    fixedEnd[i]=j;
                    front[i]=j==setup.side?2:3;
                }
                for (int k=1; k<BASKETS.length; k++) if (kind.equals(POSITION+BASKETS[k])) front[i]=k;
            }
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

    String frontLabel(int value){
        return value==2?ENDS[setup.side]:value==3?ENDS[1-setup.side]:BASKETS[value];
    }

    int predicted(long now) {
        return now>=aimedAt&&now-aimedAt<10000?aim:0;
    }

    static class Setup {
        int side, place, credits=-1, seconds=-1;
        long end;
        int remaining(long now) {
            return end>0 ? (int)Math.max(0,Math.min(seconds,(end-now+999)/1000)) : seconds;
        }
        String name() { return (side==0?"赤":"青")+"・"+PLACES[place]; }
        String rights() { return "権"+(credits<0?"?":Integer.toString(credits)); }
        String clock(int s) {
            return s<0?"時間未設定":(s/60)+":"+(s%60<10?"0":"")+(s%60);
        }
        String encode() { return side+","+place+","+credits+","+seconds+","+end; }
        static Setup decode(String text) {
            String[] v=text.split(",",-1);
            Setup s=new Setup();
            if(v.length!=5)return s;
            try {
                s.side=Integer.parseInt(v[0]);
                s.place=Integer.parseInt(v[1]);
                s.credits=Integer.parseInt(v[2]);
                s.seconds=Integer.parseInt(v[3]);
                s.end=Long.parseLong(v[4]);
            } catch(NumberFormatException ex) { return new Setup(); }
            if(s.side<0||s.side>1||s.place<0||s.place>8||s.credits< -1||s.credits>15||
                s.seconds< -1||s.seconds>180||s.end<0||(s.end>0&&s.seconds<=0))return new Setup();
            return s;
        }
    }

    static String describe(String kind, String subject) {
        if (CLEAR_AIM.equals(kind)) return CLEAR_AIM;
        if (!SELF.equals(kind)) return subject+"・"+kind;
        Setup s=Setup.decode(subject);
        return s.name()+" "+s.rights()+" "+s.clock(s.seconds);
    }

    boolean repeated(long time, String kind, String subject) {
        return lastId >= 0 && time >= lastTime && time - lastTime < 350
                && kind.equals(lastKind) && subject.equals(lastSubject);
    }
}
