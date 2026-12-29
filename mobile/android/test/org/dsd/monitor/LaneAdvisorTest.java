package org.dsd.monitor;

import static org.dsd.monitor.OpponentBoard.*;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/** Pure JVM checks. --parity receives synthetic states from test_lane_advisor.cjs. */
public class LaneAdvisorTest {
    private static void tests() {
        OpponentBoard board=new OpponentBoard();
        assert new LaneAdvisor(board,1).mode.equals("T3 確認");
        board.setup.side=1;
        assert new LaneAdvisor(board,1).mode.equals("T2 確認");
        board.accept(5,9000,"退出",AREAS[1],false);
        board.accept(4,8500,POSITION+"相手得点",AREAS[1],false);
        board.accept(3,8200,"搭載",AREAS[1],false);
        board.accept(2,8000,POSITION+"自分得点",AREAS[1],false);
        board.accept(1,7500,SELF,"0,2,1,17,0",false);
        assert board.front[1]==2;
        assert new LaneAdvisor(board,9001).mode.equals("T2 奪還");
        assert new LaneAdvisor(board,25000).mode.equals("T2 確認");
        board.setup.credits=0;
        assert new LaneAdvisor(board,9000).mode.equals("権利なし");
        board.setup.place=7;
        board.phase[2]="搭載";
        assert new LaneAdvisor(board,9001).mode.equals("T3 退出優先");
        board.setup=Setup.decode("0,3,1,33,44000");
        assert new LaneAdvisor(board,44000).mode.equals("時間終了");
        assert Setup.decode(board.setup.encode()).end==44000;
        assert Setup.decode("0,7,1,300,0").seconds==-1;
        board=new OpponentBoard();
        board.accept(7,4500,"退出",AREAS[1],true);
        board.accept(6,4410,"退出中",AREAS[1],false);
        board.accept(5,4400,"搭載",AREAS[1],false);
        board.accept(4,4000,POSITION+"相手得点",AREAS[1],false);
        assert board.front[1]==0;
        assert !new LaneAdvisor(board,4500).mode.startsWith("T2");
        board=new OpponentBoard();
        board.accept(1,1000,AIM,AREAS[2],false);
        assert board.predicted(10999)==3 && board.predicted(11000)==0 && board.predicted(999)==0;
        assert new LaneAdvisor(board,1500).mode.equals("T4 確認");
        assert new LaneAdvisor(board,11000).mode.equals("T3 確認");
        assert board.phase[2]==null && board.front[2]==0;
        board=new OpponentBoard();
        board.accept(3,2400,"搭載",AREAS[1],true);
        board.accept(2,2000,"失敗","球回収",false);
        board.accept(1,1000,AIM,AREAS[2],false);
        assert board.predicted(2500)==3;
        for(String label:new String[]{"進入","搭載",CLEAR_AIM}) {
            board=new OpponentBoard();
            board.accept(2,2000,label,AREAS[1],false);
            board.accept(1,1000,AIM,AREAS[2],false);
            assert board.predicted(2200)==0;
        }
        board=new OpponentBoard();
        board.accept(3,3000,AIM,AREAS[1],false);
        board.accept(2,2000,"進入",AREAS[0],false);
        board.accept(1,1000,AIM,AREAS[2],false);
        assert board.predicted(3500)==2;
        board=new OpponentBoard();
        board.accept(3,3100,"不明",AREAS[2],false);
        board.accept(2,2000,AIM,AREAS[2],false);
        board.accept(1,1000,AIM,AREAS[0],false);
        assert board.predicted(3500)==0;
    }

    public static void main(String[] args) throws Exception {
        tests();
        if(args.length==0){System.out.println("Lane advisor checks passed");return;}
        BufferedReader in=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8));
        String raw;
        while((raw=in.readLine())!=null){
            String[] a=raw.split(" ");
            OpponentBoard b=new OpponentBoard();
            b.setup=Setup.decode(a[0]);
            b.aim=Integer.parseInt(a[17]);
            b.aimedAt=Long.parseLong(a[18]);
            for(int i=0;i<4;i++) {
                int k=1+i*4;
                int value=Integer.parseInt(a[k]);
                if(value>=0)b.phase[i]=PHASES[value];
                b.at[i]=Long.parseLong(a[k+1]);
                b.front[i]=Integer.parseInt(a[k+2]);
                if(a[k+3].equals("1"))b.offset[i]="第1側";
            }
            LaneAdvisor v=new LaneAdvisor(b,200000);
            StringBuilder line=new StringBuilder(v.caption()).append('|').append(v.remaining);
            for(String reason:v.explain)if(reason!=null)line.append('|').append(reason);
            for(LaneAdvisor.Choice c:v.ranked)line.append('|').append(c.id);
            System.out.println(line);
        }
    }
}
