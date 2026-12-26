package org.dsd.monitor;

import static org.dsd.monitor.OpponentBoard.*;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/** JVM-only touch paths and reverse-ordered SQLite observation replay. */
public final class BasketSwipeTest {
    private static void paths() {
        BasketSwipe.TapGuard taps=new BasketSwipe.TapGuard();
        assert !taps.blocks(1,10,3,10);
        taps.released(1,100,100,200);
        assert taps.blocks(2,275,106,210);
        assert !taps.blocks(1,275,106,210);
        assert !taps.blocks(2,380,100,200);
        assert !taps.blocks(2,110,130,200);
        BasketSwipe g=new BasketSwipe(1,600,56,300,28);
        assert g.sample(303,29)==BasketSwipe.TAP;
        assert g.sample(320,30)==BasketSwipe.CANCEL;
        assert g.sample(190,29)==0;
        // Returning the finger to its start never becomes a tap or an entry.
        assert g.sample(300,28)==BasketSwipe.CANCEL;
        assert g.sample(568,28)==2;
        g.cancel();
        assert g.sample(115,28)==BasketSwipe.CANCEL;
        for(int side=0;side<2;side++){
            for(int width:new int[]{220,265,400,600,740,1110}) {
                for(int from=0;from<3;from++) for(int to=0;to<3;to++){
                    double x=width*BasketSwipe.center(from);
                    BasketSwipe lane=new BasketSwipe(from,width,46,x,23);
                    assert BasketSwipe.dock(BasketSwipe.front(to,side),side)==to;
                    int actual=lane.sample(width*BasketSwipe.center(to),22);
                    assert actual==(from==to?BasketSwipe.TAP:to);
                    lane.sample(x,55);
                    assert lane.cancelled();
                    assert lane.sample(width*BasketSwipe.center(to),22)==BasketSwipe.CANCEL;
                }
            }
        }
        for(double y:new double[]{-1,100,56,45}) {
            BasketSwipe s=new BasketSwipe(1,600,56,300,28);
            s.sample(305,y);
            assert s.cancelled();
            assert s.sample(500,28)==BasketSwipe.CANCEL;
        }
        assert BasketSwipe.landing(0,342,0,600)==BasketSwipe.CANCEL;
        assert BasketSwipe.landing(2,-342,0,600)==BasketSwipe.CANCEL;
        assert BasketSwipe.landing(1,28,3,220)==BasketSwipe.CANCEL;
        assert BasketSwipe.landing(1,41,34,200)==BasketSwipe.CANCEL;
    }

    private static void replay(){
        for(int side=0;side<2;side++)for(int dock:new int[]{0,2}) {
            String where=ENDS[dock/2];
            for(boolean latestSetup:new boolean[]{false,true}) {
                OpponentBoard board=new OpponentBoard();
                String self=side+",0,3,59,0";
                if(latestSetup)board.accept(6,1090,SELF,self,false);
                board.accept(5,1080,POSITION+where,AREAS[0],false);
                board.accept(4,1070,SHIFT+"第4側",AREAS[0],false);
                board.accept(3,1060,AIM,AREAS[0],false);
                board.accept(2,1050,"退出",AREAS[0],false);
                if(!latestSetup)board.accept(1,1040,SELF,self,false);
                assert board.front[0]==BasketSwipe.front(dock,side);
                assert board.frontLabel(board.front[0]).equals(where);
                assert board.setup.credits==3 && board.predicted(1099)==1;
                assert board.phase[0].equals("退出") && board.offset[0].equals("第4側");
            }
        }
        for(String phase:new String[]{"搭載","不明"}){
            OpponentBoard b=new OpponentBoard();
            b.accept(3,3,POSITION+ENDS[1],AREAS[0],true);
            b.accept(2,2,phase,AREAS[0],false);
            b.accept(1,1,POSITION+ENDS[0],AREAS[0],false);
            assert b.front[0]==0;
        }
        OpponentBoard b=new OpponentBoard();
        b.accept(3,300,"搭載",AREAS[0],false);
        b.accept(2,200,POSITION+ENDS[0],AREAS[0],false);
        b.accept(1,100,POSITION+"中央",AREAS[0],false);
        assert b.front[0]==0;
        b=new OpponentBoard();
        b.accept(3,300,POSITION+ENDS[1],AREAS[0],true);
        b.accept(2,200,POSITION+"相手得点",AREAS[0],false);
        b.accept(1,100,SELF,"1,0,-1,-1,0",false);
        assert b.front[0]==2;
    }

    public static void main(String[] args) throws Exception {
        paths();
        replay();
        if(args.length==0){System.out.println("Basket gestures, fixed ends, undo and legacy replay OK");return;}
        BufferedReader reader=new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8));
        String line;
        while((line=reader.readLine())!=null){
            String[] fields=line.split(" ");
            int dock=Integer.parseInt(fields[0]);
            double dx=Double.parseDouble(fields[1]),dy=Double.parseDouble(fields[2]);
            double width=Double.parseDouble(fields[3]),height=Double.parseDouble(fields[4]);
            System.out.println(BasketSwipe.landing(dock,dx,dy,width)+" "+
                    BasketSwipe.deviated(dx,dy,height,height/2+dy));
        }
    }
}
