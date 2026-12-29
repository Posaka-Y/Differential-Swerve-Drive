package org.dsd.monitor;

import java.util.ArrayList;
import java.util.List;

/** Operator hints only. The simulator and browser parity test pin these second budgets. */
final class LaneAdvisor {
    private static final int[][][] SECONDS = {
        {{32,28,22,25},{18,21,30,33},{21,18,26,30},{30,26,18,21},{33,30,21,18}},
        {{30,27,20,24},{16,20,28,32},{20,16,25,28},{28,25,16,20},{32,28,20,16}}
    };
    private static final int[] ORDER={3,1,0,2};
    private static final int[][] LIFT={{22,18,12,15},{8,11,20,24},{11,8,16,20},{20,16,8,11},{24,20,11,8}};
    private static final int[][] EARLY={{19,16,9,13},{6,9,17,21},{9,6,14,17},{17,14,6,9},{21,17,9,6}};
    private static final int CHECK=9, FRESH_MS=15000;

    static final class Choice {
        int id, seconds, tier, weight, order;
        boolean check;
        String reason, label;
    }
    final List<Choice> ranked=new ArrayList<>();
    final String[] explain=new String[4];
    final int remaining;
    final String mode, reason;

    LaneAdvisor(OpponentBoard board, long now) {
        OpponentBoard.Setup s=board.setup;
        remaining=s.remaining(now);
        if(remaining==0) {
            mode="時間終了"; reason="次の列の提案を終了"; return;
        }
        if(s.place>4) {
            int id=s.place-4;
            boolean leave="搭載".equals(board.phase[id-1]);
            mode="T"+id+(leave?" 退出優先":" 作業中");
            reason=leave?"同じ列で相手が搭載中":"退出したら自機位置を更新";
            return;
        }
        if(s.credits==0) {
            mode="権利なし"; reason="キャンプへの追加収納を検討"; return;
        }
        int start=s.side==1&&s.place!=0?5-s.place:s.place;
        int ours=0, late=0;
        boolean creditCheck=false;
        for(int i=0;i<4;i++) {
            int target=s.side==0?i:3-i;
            int factor=board.predicted(now)==i+1?3:4;
            String phase=board.phase[i];
            String prefix="T"+(i+1)+"　";
            if(phase!=null&&!"退出".equals(phase)) {
                explain[i]=prefix+("不明".equals(phase)?"相手を再確認":phase+"・退出待ち");
                continue;
            }
            if(board.front[i]==3) {
                ours++; explain[i]=prefix+"自分の得点済み"; continue;
            }
            if(board.front[i]==4) {
                explain[i]=prefix+"途中置き・実位置を再計測"; continue;
            }
            boolean exited="退出".equals(phase)&&now>=board.at[i]&&now-board.at[i]<=FRESH_MS;
            boolean shifted=board.offset[i]!=null && !"定位置".equals(board.offset[i]);
            boolean take=board.front[i]==2, known=take||board.front[i]==1;
            int seconds=SECONDS[take?1:0][start][target]+(shifted?CHECK:0);
            if(remaining>=0&&seconds>remaining) {
                int lift=LIFT[start][target],early=EARLY[start][target];
                if(take&&exited&&!shifted&&remaining>early) {
                    if(s.credits<1){creditCheck=true;explain[i]=prefix+"残り搭載権を確認";continue;}
                    boolean tight=remaining<=lift;
                    Choice finish=new Choice();
                    finish.id=i+1;finish.seconds=tight?early:lift;finish.tier=tight?2:1;finish.weight=factor;finish.order=ORDER[target];
                    finish.label="持上げ";finish.reason=tight?"時間勝負・好条件のみ":"終了時の搭載狙い";
                    ranked.add(finish);
                    explain[i]=prefix+"持上げ"+(tight?"好条件"+early+"秒／":"")+"目安"+lift+"秒・設置"+seconds+"秒";
                } else {
                    late++;
                    explain[i]=prefix+"時間不足・目安"+seconds+"秒";
                }
                continue;
            }
            Choice pick=new Choice();
            pick.id=i+1; pick.seconds=seconds; pick.weight=(take?2:1)*factor; pick.order=ORDER[target];
            pick.check=!exited||!known||shifted;
            pick.tier=!exited?4:pick.check?3:0;
            pick.label=pick.check?"確認":take?"奪還":"設置";
            pick.reason=!exited?(phase==null?"相手の有無を確認":"退出を再確認"):
                shifted?"かごを再計測":!known?"かごの位置を確認":take?"相手得点・点差40点分":"中央のかご・20点";
            explain[i]=prefix+pick.reason+(shifted&&!exited?"・ずれ有":"")+"　約"+seconds+"秒";
            ranked.add(pick);
        }
        int aim=board.predicted(now);
        if(aim>0)explain[aim-1]+="　競合予想";
        ranked.sort((a,b)->{
            if(a.tier!=b.tier)return a.tier-b.tier;
            int cmp=b.weight*(a.seconds+1)-a.weight*(b.seconds+1);
            return cmp!=0?cmp:a.order-b.order;
        });
        if(ranked.isEmpty()) {
            if(ours==4){ mode="4列確保"; reason="自色球と離脱状況を確認"; }
            else if(creditCheck){ mode="権利確認"; reason="残り搭載権を入力"; }
            else if(late>0){ mode="見送り"; reason="空き候補の所要時間が残りを超過"; }
            else { mode="保留"; reason="退出・不明・途中置きを確認"; }
            return;
        }
        Choice c=ranked.get(0);
        mode="T"+c.id+" "+c.label; reason=c.reason;
    }
    String caption() {
        return mode+"　"+reason+(ranked.isEmpty()?"":"　約"+ranked.get(0).seconds+"秒")
            +(ranked.size()>1?"　次点 T"+ranked.get(1).id:"");
    }
}
