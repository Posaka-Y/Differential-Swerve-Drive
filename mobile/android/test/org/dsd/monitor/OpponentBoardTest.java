package org.dsd.monitor;

import static org.dsd.monitor.OpponentBoard.*;

/** Run with java -ea. Existing 0.5 SQLite rows must still reconstruct a match. */
public class OpponentBoardTest {
    public static void main(String[] args) {
        OpponentBoard b=new OpponentBoard();
        assert b.lastId==-1;
        assert b.phase[0]==null && b.phase[3]==null;
        b.accept(7,1060,"退出",AREAS[1],true);
        b.accept(6,1050,"失敗","フロント搭載",false);
        b.accept(5,1040,SHIFT+"第4側",AREAS[1],false);
        b.accept(4,1030,"搭載",AREAS[1],false);
        b.accept(3,1020,"進入",AREAS[1],false);
        b.accept(2,1010,"退出",AREAS[0],false);
        b.accept(1,1000,"進入",AREAS[0],false);
        assert b.lastId==6 && b.lastKind.equals("失敗");
        assert b.phase[0].equals("退出") && b.at[0]==1010;
        assert b.phase[1].equals("搭載") && b.at[1]==1030;
        assert b.offset[1].equals("第4側");
        assert b.phase[2]==null && b.phase[3]==null;
        assert b.repeated(1060,"失敗","フロント搭載");
        assert !b.repeated(1400,"失敗","フロント搭載");
        assert !b.repeated(1060,"失敗","球の投入");
        for(String s:PHASES) {
            b=new OpponentBoard();
            b.accept(3,3,SHIFT+"定位置",AREAS[3],false);
            b.accept(2,2,s,AREAS[3],false);
            b.accept(1,1,SHIFT+"手前",AREAS[3],false);
            assert b.offset[3].equals("定位置") && b.phase[3].equals(s);
            assert b.phase[2]==null;
        }
        System.out.println("OpponentBoard: previous rows, all phases, correction, debounce, shifts OK");
    }
}
